"""🗂 Collections: your own topics, each with an emoji icon. React with that emoji on any song of the
group and the bot copies the song into that topic (remove the reaction and the copy goes away).

The icon of a Telegram topic is a custom emoji picked from Telegram's fixed list; a reaction is one of the
standard reaction emoji. A collection can therefore use the emojis that exist in both lists (that is a short list, roughly 🔥 🏆 ⚡ 💯 🎉
and a few more; groups with boosts that allow custom-emoji reactions can use every topic icon)."""
from __future__ import annotations

import time

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import Message, MessageReactionUpdated

import favorites
from core import FAV_EMOJIS, db, log, tg_call, ws_ids

router = Router()

db.executescript("""
CREATE TABLE IF NOT EXISTS colls (chat_id INTEGER, emoji TEXT, topic_id INTEGER, name TEXT, icon_id TEXT,
                                  PRIMARY KEY (chat_id, emoji));
CREATE TABLE IF NOT EXISTS coll_items (chat_id INTEGER, emoji TEXT, src_msg INTEGER, copy_msg INTEGER, uid INTEGER,
                                       PRIMARY KEY (chat_id, emoji, src_msg));
""")

# Telegram's standard reaction emoji (without the variation selector); used when a group allows "all reactions"
STANDARD = set("👍👎❤🔥🥰👏😁🤔🤯😱🤬😢🎉🤩🤮💩🙏👌🕊🤡🥱🥴😍🐳🌚🌭💯🤣⚡🍌🏆💔🤨😐🍓🍾💋🖕😈😴😭🤓👻👀🎃🙈😇😨🤝✍🤗🫡🎅🎄☃💅🤪🗿🆒💘🙉🦄😘💊🙊😎👾🤷😡".replace("️", ""))
_FAV = {e.replace("️", "") for e in FAV_EMOJIS}
_icons_cache: dict[int, tuple[float, list[tuple[str, str]]]] = {}


def norm(e: str) -> str:
    return (e or "").replace("️", "")


async def icons(bot: Bot, chat_id: int) -> list[tuple[str, str]]:
    """[(emoji, custom_emoji_id)] usable both as a topic icon and as a reaction in that group."""
    hit = _icons_cache.get(chat_id)
    if hit and time.time() - hit[0] < 3600:
        return hit[1]
    stickers = await tg_call(lambda: bot.get_forum_topic_icon_stickers())
    allowed, allowed_custom = None, set()
    try:
        ar = (await tg_call(lambda: bot.get_chat(chat_id))).available_reactions
        if ar is not None:
            allowed = {norm(r.emoji) for r in ar if getattr(r, "emoji", None)}
            allowed_custom = {r.custom_emoji_id for r in ar if getattr(r, "custom_emoji_id", None)}
    except Exception as e:
        log.debug("available_reactions: %s", e)
    out, seen = [], set()
    for s in stickers:
        e = norm(s.emoji or "")
        if not e or e in seen or e in _FAV:
            continue
        seen.add(e)
        usable = (e in allowed) if allowed is not None else (e in STANDARD)
        if not usable and s.custom_emoji_id not in allowed_custom:  # boosted groups may allow custom-emoji reactions
            continue
        out.append((e, s.custom_emoji_id))
    _icons_cache[chat_id] = (time.time(), out)
    return out


def listing(chat_id: int) -> list[dict]:
    rows = db.execute("SELECT emoji, topic_id, name, icon_id FROM colls WHERE chat_id=? ORDER BY rowid", (chat_id,)).fetchall()
    return [dict(emoji=r[0], topic_id=r[1], name=r[2], icon_id=r[3],
                 n=db.execute("SELECT COUNT(*) FROM coll_items WHERE chat_id=? AND emoji=?", (chat_id, r[0])).fetchone()[0])
            for r in rows]


def bound(chat_id: int, emoji: str) -> dict | None:
    r = db.execute("SELECT emoji, topic_id, name, icon_id FROM colls WHERE chat_id=? AND emoji=?", (chat_id, norm(emoji))).fetchone()
    return dict(emoji=r[0], topic_id=r[1], name=r[2], icon_id=r[3]) if r else None


def save(chat_id: int, emoji: str, topic_id: int, name: str, icon_id: str = "") -> None:
    db.execute("INSERT OR REPLACE INTO colls VALUES (?,?,?,?,?)", (chat_id, norm(emoji), topic_id, name, icon_id))
    db.commit()


def remove(chat_id: int, emoji: str) -> None:
    db.execute("DELETE FROM colls WHERE chat_id=? AND emoji=?", (chat_id, norm(emoji)))
    db.execute("DELETE FROM coll_items WHERE chat_id=? AND emoji=?", (chat_id, norm(emoji)))
    db.commit()


async def create(bot: Bot, chat_id: int, emoji: str, icon_id: str, name: str) -> dict:
    """New topic with that icon, bound to its emoji."""
    topic = await tg_call(lambda: bot.create_forum_topic(chat_id, name[:100], icon_custom_emoji_id=icon_id))
    save(chat_id, emoji, topic.message_thread_id, name, icon_id)
    return bound(chat_id, emoji)  # type: ignore[return-value]


def _lookup(chat_id: int, reaction) -> dict | None:
    e = getattr(reaction, "emoji", None)
    if e:
        return bound(chat_id, e)
    cid = getattr(reaction, "custom_emoji_id", None)  # a premium reaction that is the very icon of a topic
    if cid:
        r = db.execute("SELECT emoji FROM colls WHERE chat_id=? AND icon_id=?", (chat_id, cid)).fetchone()
        return bound(chat_id, r[0]) if r else None
    return None


async def add_item(bot: Bot, chat_id: int, coll: dict, msg_id: int, uid: int) -> bool:
    key = favorites.song_key(chat_id, msg_id, loose=True)
    if not key or db.execute("SELECT 1 FROM coll_items WHERE chat_id=? AND emoji=? AND src_msg=?",
                             (chat_id, coll["emoji"], msg_id)).fetchone():
        return False
    new_id = None
    why = ""
    try:
        copy = await tg_call(lambda: bot.copy_message(chat_id, chat_id, msg_id, message_thread_id=coll["topic_id"],
                                                      disable_notification=True, caption=""))
        new_id = copy.message_id
        if not await favorites.strip_caption(bot, chat_id, new_id) and key.startswith("msg:"):
            await tg_call(lambda: bot.delete_message(chat_id, new_id))  # reacted to ordinary text: not a song
            return False
    except TelegramBadRequest as e:
        if "thread" in str(e).lower():
            remove(chat_id, coll["emoji"])
            await _say(bot, chat_id, f"⚠️ The topic “{coll['name']}” was deleted, so {coll['emoji']} is free again.")
            return False
        why = str(e).replace("Bad Request: ", "")[:80]
        log.warning("collection: cannot copy %s (%s), sending the song again", msg_id, e)
        try:
            new_id = await favorites._rebuild(bot, chat_id, key, topic=coll["topic_id"])
        except Exception as e2:
            log.warning("collection rebuild failed: %s", e2)
    if new_id is None:
        if "not found" in why.lower():  # Telegram will not let the bot read that old message at all
            await _say(bot, chat_id, "❌ I cannot read that old message (it is too old or was posted by an older version of the bot). "
                                     "Search the song again and add it to the group, then react to the new one.")
        else:
            await _say(bot, chat_id, "❌ Could not add that song to the collection." + (f"\nReason: {why}" if why else ""))
        return False
    db.execute("INSERT OR REPLACE INTO coll_items VALUES (?,?,?,?,?)", (chat_id, coll["emoji"], msg_id, new_id, uid))
    db.commit()
    return True


async def remove_item(bot: Bot, chat_id: int, coll: dict, msg_id: int) -> None:
    r = db.execute("SELECT copy_msg FROM coll_items WHERE chat_id=? AND emoji=? AND src_msg=?",
                   (chat_id, coll["emoji"], msg_id)).fetchone()
    if not r:
        return
    db.execute("DELETE FROM coll_items WHERE chat_id=? AND emoji=? AND src_msg=?", (chat_id, coll["emoji"], msg_id))
    db.commit()
    try:
        await tg_call(lambda: bot.delete_message(chat_id, r[0]))
    except Exception as e:
        log.warning("could not delete collection copy: %s", e)


async def on_reaction(bot: Bot, ev: MessageReactionUpdated) -> None:
    """Called for every reaction change in a connected group by someone who manages it."""
    cid = ev.chat.id
    new, old = list(ev.new_reaction or []), list(ev.old_reaction or [])
    key = lambda r: getattr(r, "emoji", None) or getattr(r, "custom_emoji_id", None)
    new_keys, old_keys = {key(r) for r in new}, {key(r) for r in old}
    for r in new:
        if key(r) not in old_keys and (coll := _lookup(cid, r)):
            await add_item(bot, cid, coll, ev.message_id, ev.user.id)
    for r in old:
        if key(r) not in new_keys and (coll := _lookup(cid, r)):
            await remove_item(bot, cid, coll, ev.message_id)


async def _say(bot: Bot, chat_id: int, text: str, thread: int | None = None) -> None:
    try:
        await tg_call(lambda: bot.send_message(chat_id, text, message_thread_id=thread))
    except Exception as e:
        log.debug("collections say: %s", e)


# --- topics created / edited by hand in the group are bound automatically by their icon
async def _in_ws(m: Message) -> bool:
    return m.chat.id in ws_ids()


@router.message(_in_ws, F.forum_topic_created)
async def on_topic_created(m: Message, bot: Bot) -> None:
    icon = m.forum_topic_created.icon_custom_emoji_id
    if not icon or not m.from_user or not m.message_thread_id:
        return
    from core import can_manage
    if not await can_manage(bot, m.chat.id, m.from_user.id):
        return
    await _bind_by_icon(bot, m.chat.id, m.message_thread_id, m.forum_topic_created.name, icon)


@router.message(_in_ws, F.forum_topic_edited)
async def on_topic_edited(m: Message, bot: Bot) -> None:
    ed = m.forum_topic_edited
    if not m.message_thread_id or not m.from_user:
        return
    from core import can_manage
    if not await can_manage(bot, m.chat.id, m.from_user.id):
        return
    row = db.execute("SELECT emoji FROM colls WHERE chat_id=? AND topic_id=?", (m.chat.id, m.message_thread_id)).fetchone()
    if row and ed.name:
        db.execute("UPDATE colls SET name=? WHERE chat_id=? AND topic_id=?", (ed.name, m.chat.id, m.message_thread_id))
        db.commit()
    if ed.icon_custom_emoji_id:
        if row:  # the icon changed: the old emoji stops working, the new one takes over
            remove(m.chat.id, row[0])
        await _bind_by_icon(bot, m.chat.id, m.message_thread_id, ed.name or (db.execute(
            "SELECT name FROM colls WHERE chat_id=? AND topic_id=?", (m.chat.id, m.message_thread_id)).fetchone() or ["Collection"])[0],
            ed.icon_custom_emoji_id)


async def _bind_by_icon(bot: Bot, chat_id: int, topic_id: int, name: str, icon_id: str) -> None:
    emoji = next((e for e, i in await icons(bot, chat_id) if i == icon_id), None)
    if not emoji:
        return  # this icon is not a reaction emoji (or it is ❤️ = Favorites): nothing to bind
    cur = bound(chat_id, emoji)
    if cur and cur["topic_id"] != topic_id:
        return await _say(bot, chat_id, f"ℹ️ {emoji} already belongs to “{cur['name']}”. Pick another icon for this topic.", topic_id)
    save(chat_id, emoji, topic_id, name or "Collection", icon_id)
    await _say(bot, chat_id, f"🗂 Collection ready: react with {emoji} on any song and I copy it here.", topic_id)
