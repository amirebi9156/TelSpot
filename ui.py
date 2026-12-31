"""
Telegram menu for Tel Spot: playlists, artists, search, add songs, follow artists.
Works both inside the group (commands/buttons) and in a private chat with the bot
(for members of the group). Management actions need a group admin.
"""
from __future__ import annotations

import asyncio
import html
import math
import os
import re
import secrets
import shutil
import tempfile
import time

import aiohttp
from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError
from aiogram.filters import Command, CommandObject
from aiogram.types import (
    BufferedInputFile, CallbackQuery, ForceReply, FSInputFile, InlineKeyboardButton,
    InlineKeyboardMarkup, Message,
)

import favorites
import csvimport
import dlq
import health
import i18n
import links
import finder
import music
import playlists
import releases
from core import (
    ALLOWED_CB, ALLOWED_MSG, CHAT_ID, CSV_MAX_TRACKS, MAIN_LINK, PICKS_TOPIC_NAME, USER_MAX_GROUPS, active_ws, can_manage, can_use, db,
    dl_lock, fetch_image, is_owner, limits, log, require_join, is_pro, paywall_on, hist_add, hist_list, hist_get, hist_clear, access_open, pro_until, ws_all, ws_row, ws_owner, owner_id, scope_where, send_audio_topic, set_active_ws,
    set_setting, sk, song_quota, tg_call, usage_add, user_ws, ws_ids, ws_title,
)

router = Router()

PER_PAGE = 8
MAX_ADD_ALL = 30
PROMPT_PLAYLIST = "➕ Send a public Spotify playlist link (reply to this message)"
PROMPT_SEARCH = "🔎 Send a song name, an artist, or a line of lyrics you remember (reply to this message)"
PROMPT_LYRICS = "📝 Send a song name, like: Artist - Title (reply to this message). You can also just send me the music file."
PROMPT_COLL = "🗂 Send a name for the new collection (reply to this message)"
PROMPTS = {PROMPT_PLAYLIST, PROMPT_SEARCH, PROMPT_LYRICS, PROMPT_COLL}
PROMPT_BACK = {i18n.fa(p): p for p in PROMPTS}  # a Persian reader sees the prompt translated; map it back


def prompt_of(text: str | None) -> str | None:
    return PROMPT_BACK.get(text, text)
COLL_PICK: dict[str, dict] = {}  # token -> {"name", "ws", "icons"} while the emoji is being chosen
LYR: dict[str, list[dict]] = {}  # token -> lyrics candidates

BG: set[asyncio.Task] = set()  # keeps background tasks alive until they finish
_adding: set[str] = set()  # song keys currently being added (avoid double sends)
PENDING: dict[str, dict] = {}  # follow dialogs: token -> state
_bot_id: int | None = None


# ----------------------------------------------------------------- helpers
def esc(s: str) -> str:
    return html.escape(s or "", quote=False)


def cut(s: str, n: int) -> str:
    return s if len(s) <= n else s[: n - 1] + "…"


def mmss(sec: int) -> str:
    return f"{sec // 60}:{sec % 60:02d}"


def B(text: str, data: str | None = None, url: str | None = None, style: str | None = None) -> InlineKeyboardButton:
    """style: 'primary' (blue), 'success' (green), 'danger' (red); older clients just ignore it."""
    return InlineKeyboardButton(text=text, callback_data=data, url=url, style=style)


def KB(rows: list[list[InlineKeyboardButton]]) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=rows)


def topic_link(ws: int | None, topic_id: int | None) -> str | None:
    s = str(ws or CHAT_ID)
    return f"https://t.me/c/{s[4:]}/{topic_id}" if topic_id and s.startswith("-100") else None


def _thread(m: Message) -> int | None:
    return m.message_thread_id if m.is_topic_message else None


async def say(bot: Bot, m: Message, text: str, markup=None) -> Message:
    return await tg_call(
        lambda: bot.send_message(
            m.chat.id, text, message_thread_id=_thread(m), reply_markup=markup,
            parse_mode="HTML", disable_web_page_preview=True,
        )
    )


async def edit(cb: CallbackQuery, text: str, markup=None) -> None:
    try:
        await cb.message.edit_text(text, reply_markup=markup, parse_mode="HTML", disable_web_page_preview=True)
    except TelegramBadRequest as e:
        if "not modified" not in str(e).lower():
            raise


def spawn(coro) -> None:
    t = asyncio.create_task(coro)
    BG.add(t)
    t.add_done_callback(BG.discard)


async def my_id(bot: Bot) -> int:
    global _bot_id
    if _bot_id is None:
        _bot_id = (await bot.me()).id
    return _bot_id


def followed(name: str, ws: int = CHAT_ID) -> bool:
    n = releases._norm(name)
    return any(releases._norm(a.name) == n for a in releases.read_artists(ws))


def ws_of(chat, uid: int) -> int | None:
    """Which group a menu works on: the group itself, or (in private) the person's own active group."""
    if chat.type != "private":
        return chat.id if chat.id in ws_ids() else None
    return active_ws(uid)


async def connect_url(bot: Bot) -> str:
    me = (await bot.me()).username
    return f"https://t.me/{me}?startgroup=connect&admin=manage_topics+delete_messages+pin_messages+invite_users"


async def connect_button(bot: Bot, uid: int) -> InlineKeyboardButton:
    """Paid feature: people who have not paid see the offer instead of the connect link."""
    if is_pro(uid):
        return B("➕  Connect my own group", url=await connect_url(bot), style="success")
    return B("⭐  Get my own group", "pay:info", style="success")


def nav(prefix: str, page: int, pages: int) -> list[InlineKeyboardButton]:
    row = []
    if page > 0:
        row.append(B("◀", f"{prefix}:{page - 1}"))
    row.append(B(f"{page + 1}/{pages}", "noop"))
    if page < pages - 1:
        row.append(B("▶", f"{prefix}:{page + 1}"))
    return row


# keeps the last tracks we showed so a button press needs no extra API call
TRK: dict[int, dict] = {}


def remember(tracks: list[dict]) -> None:
    if len(TRK) > 3000:
        TRK.clear()
    for t in tracks:
        TRK[t["id"]] = t


# ----------------------------------------------------------------- screens
async def main_menu(bot: Bot, ws: int | None, uid: int, private: bool) -> tuple[str, InlineKeyboardMarkup]:
    rows = [[B("🔎  Search songs & artists", "m:se", style="primary")]]
    if hist_list(uid, 1):
        rows.append([B("🕘  Recent searches", "m:hi")])
    if ws:
        rows += [[B("🎵  Playlists", "m:pl"), B("🎤  Artists", "m:ar")],
                 [B("❤️  Favorites", "m:fv"), B("📝  Lyrics", "m:ly")]]
        if await can_manage(bot, ws, uid):
            rows.append([B("🗂  Collections", "m:co"), B("📊  Status", "m:st")])
        else:
            rows.append([B("📊  Status", "m:st")])
        text = "🎧 <b>Tel Spot</b>\n<blockquote>Your music, in Telegram.</blockquote>"
        if private:
            text += f"\n📁 Group: <b>{esc(ws_title(ws))}</b>"
    else:
        rows.append([B("📝  Lyrics", "m:ly")])
        rows.append([await connect_button(bot, uid)])
        text = ("🎧 <b>Tel Spot</b>\n<blockquote>Find songs and lyrics right here. Want your own playlists, "
                "new-release alerts and favorites? Connect a group of yours (a supergroup with Topics).</blockquote>")
    if private and not is_owner(uid) and MAIN_LINK["url"]:
        rows.append([B("⭐  Recommended group", url=MAIN_LINK["url"])])
    if private and ws is not None and len(user_ws(uid)) > 1:
        rows.append([B("🔁  My groups", "m:sw")])
    elif private and ws is None:
        pass
    if private and ws is not None and not is_owner(uid) and len(user_ws(uid)) < USER_MAX_GROUPS and is_pro(uid):
        rows.append([B("➕  Connect another group", url=await connect_url(bot))])
    if private:
        rows.append([InlineKeyboardButton(text="📤  Share a song in a chat", switch_inline_query="")])
        rows.append([B("👤  My settings", "m:ps")] + ([B("⚙️  Settings", "m:cf")] if is_owner(uid) else []))
    return text, KB(rows)


def collections_screen(ws: int) -> tuple[str, InlineKeyboardMarkup]:
    import collections_
    items = collections_.listing(ws)
    lines = ["🗂 <b>Collections</b>",
             "<blockquote>Each collection is a topic with an emoji icon. React with that emoji on any song in the group "
             "and I copy the song into the topic (remove the reaction to remove it).</blockquote>"]
    rows = []
    for c in items:
        link = topic_link(ws, c["topic_id"])
        lines.append(f"{c['emoji']} {'<a href=\"%s\">%s</a>' % (link, esc(c['name'])) if link else esc(c['name'])} · {c['n']} songs")
        rows.append([B(f"🗑  {c['emoji']} {cut(c['name'], 24)}", f"co:rm:{c['emoji']}", style="danger")])
    if not items:
        lines.append("\nNo collections yet.")
    lines.append("\n<i>Tip: you can also create a topic by hand with an icon, I bind it automatically. "
                 "For an old topic send</i> <code>/bind 🔥</code> <i>inside it. ❤️ is reserved for Favorites.</i>")
    rows.append([B("➕  New collection", "co:new", style="success")])
    rows.append([B("‹ Menu", "m:main")])
    return "\n".join(lines), KB(rows)


def switch_screen(uid: int) -> tuple[str, InlineKeyboardMarkup]:
    cur = active_ws(uid)
    rows = [[B(f"{'✅' if w == cur else '📁'}  {cut(ws_title(w), 36)}", f"sw:{w}")] for w in user_ws(uid)]
    rows.append([B("‹ Menu", "m:main")])
    return "🔁 <b>My groups</b>\n<blockquote>Pick the group the menu works on.</blockquote>", KB(rows)


def settings_screen() -> tuple[str, InlineKeyboardMarkup]:
    rj = require_join()
    ao = access_open()
    n_ws = len(ws_all()) - 1
    n_users = db.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    text = ("⚙️ <b>Settings</b>\n"
            f"<blockquote>Joining your main group is <b>{'mandatory' if rj else 'optional'}</b>.\n"
            "Mandatory: people who have not joined it cannot use the bot at all.\n"
            "Optional: anyone can use it; the group is only recommended.</blockquote>\n"
            f"<blockquote>Bot access: <b>{'open to everyone' if ao else 'secret question required'}</b>.</blockquote>\n"
            f"👥 {n_users} users · 📁 {n_ws} connected group(s)")
    if paywall_on():
        from core import PRO_PRICE_STARS, PRO_DAYS
        text += f"\n⭐ Personal group: {PRO_PRICE_STARS} Stars / {PRO_DAYS or '∞'} days (/payments, /grant, /revoke, /refund)"
    import inline
    if inline.ENABLED is False:
        text += "\n⚠️ Inline mode is off: @BotFather → /setinline → pick this bot → a placeholder like “Song or artist”."
    elif inline.ENABLED:
        text += "\n💡 For songs to appear inside the chat: @BotFather → /setinlinefeedback → this bot → Enabled."
    if rj and not MAIN_LINK["url"]:
        text += "\n⚠️ No invite link for the main group yet (set MAIN_GROUP_LINK or give the bot the invite right)."
    return text, KB([[B("🔓  Make joining optional" if rj else "🔒  Make joining mandatory", "cfg:rj", style="primary")],
                     [B("🌍  Require secret question" if ao else "🔓  Open to everyone", "cfg:ao")],
                     [B("📁  Connected groups", "cfg:gl")],
                     [B("‹ Menu", "m:main")]])


def prefs_screen(uid: int) -> tuple[str, InlineKeyboardMarkup]:
    import lyrics
    fa_on, hist = lyrics.fa_pref(uid), i18n.hist_on(uid)
    cur = i18n.lang(uid)
    text = ("👤 <b>My settings</b>\n<blockquote>Your preferences. They only change what you see.</blockquote>\n"
            f"🌐 Language: <b>{'فارسی' if cur == 'fa' else 'English'}</b>\n"
            f"📝 Lyrics translation: <b>{'English + Persian' if fa_on else 'English only'}</b>\n"
            f"🕘 Remember my searches: <b>{'on' if hist else 'off'}</b>")
    return text, KB([
        [B("🌐  English" if cur == "fa" else "🌐  فارسی", "ps:lang")],
        [B("📝  English only" if fa_on else "📝  English + Persian", "ps:fa")],
        [B("🕘  Stop remembering" if hist else "🕘  Remember my searches", "ps:hist")],
        [B("‹ Menu", "m:main")]])


def tgdate(ts) -> str:
    return time.strftime("%Y-%m-%d", time.gmtime(int(ts))) if ts else "-"


def groups_admin_screen() -> tuple[str, InlineKeyboardMarkup]:
    rows_db = db.execute("SELECT chat_id, owner_uid, title, created_at FROM ws ORDER BY created_at").fetchall()
    lines = ["📁 <b>Connected groups</b>", f"<i>{len(rows_db)} group(s). Tap one for creator, address and actions.</i>"]
    kb = []
    for cid, ou, title, ts in rows_db:
        paused = "" if is_pro(ou) else " ⏸"
        kb.append([B(f"📁 {cut(title or str(cid), 30)}{paused}", f"cfg:g:{cid}")])
    if not rows_db:
        lines.append("\nNo personal groups yet.")
    kb.append([B("‹ Settings", "m:cf")])
    return "\n".join(lines), KB(kb)


def who(uid: int) -> str:
    r = db.execute("SELECT username, name FROM users WHERE uid=?", (uid,)).fetchone()
    if not r:
        return f"<code>{uid}</code>"
    un = f" @{esc(r[0])}" if r[0] else ""
    return f"<a href=\"tg://user?id={uid}\">{esc(r[1] or uid)}</a>{un} · <code>{uid}</code>"


async def group_detail(bot: Bot, cid: int) -> tuple[str, InlineKeyboardMarkup]:
    r = ws_row(cid)
    if not r:
        return "Group not found.", KB([[B("‹ Groups", "cfg:gl")]])
    _, ou, title, ts = r
    addr = "-"
    try:
        chat = await bot.get_chat(cid)
        if getattr(chat, "username", None):
            addr = f"https://t.me/{chat.username}"
        else:
            link = getattr(chat, "invite_link", None)
            if not link:
                try:
                    link = await bot.export_chat_invite_link(cid)
                except Exception:
                    link = None
            addr = link or "(private; no invite link, give me the invite right)"
        try:
            n = await bot.get_chat_member_count(cid)
        except Exception:
            n = "?"
    except Exception:
        n = "?"
        addr = "(I cannot see this group anymore)"
    import playlists as _pl
    pls = len(_pl.playlist_overview(cid))
    arts = len(releases.read_artists(cid))
    pro = pro_until(ou)
    from core import FOREVER
    plan = "owner" if is_owner(ou) else ("forever" if pro >= FOREVER else f"until {tgdate(pro)}" if pro > time.time() else "expired ⏸ (paused)")
    text = (f"📁 <b>{esc(title)}</b>\n"
            f"Creator: {who(ou)}\n"
            f"Address: {esc(addr)}\n"
            f"ID: <code>{cid}</code> · Members: {n}\n"
            f"Connected: {tgdate(ts)} · Plan: {plan}\n"
            f"🎵 {pls} playlist(s) · 🎤 {arts} artist(s)")
    return text, KB([[B("🗑  Disconnect & leave", f"cfg:gd:{cid}", style="danger")], [B("‹ Groups", "cfg:gl")]])


def playlists_screen(admin: bool, ws: int = CHAT_ID) -> tuple[str, InlineKeyboardMarkup]:
    rows = playlists.playlist_overview(ws)
    lines = ["🎵 <b>Playlists</b>", "<blockquote>Each playlist is a topic in the group.</blockquote>"]
    if not rows:
        lines.append("Nothing here yet.")
    for r in rows:
        link = topic_link(ws, r["topic_id"])
        name = esc(r["name"])
        lines.append(f"▫️ {f'<a href=\"{link}\">{name}</a>' if link else name} · {r['tracks']}")
    if admin and ws != CHAT_ID:
        lines.append(f"<i>{len(rows)}/{limits(ws)[0]} playlists</i>")
    kb_rows = [[B("➕  Add playlist", "pl:add", style="success")]] if admin else []
    if admin:
        for r in rows:
            kb_rows.append([B(f"✖  {cut(r['name'], 32)}", f"pl:rm:{r['id']}", style="danger")])
    kb_rows.append([B("‹ Menu", "m:main")])
    return "\n".join(lines), KB(kb_rows)


def artists_screen(admin: bool, ws: int = CHAT_ID) -> tuple[str, InlineKeyboardMarkup]:
    arts = releases.read_artists(ws)
    lines = ["🎤 <b>Followed artists</b>", "<blockquote>New songs land in the 🆕 New Releases topic.</blockquote>"]
    if not arts:
        lines.append("Nobody yet. Search an artist and tap Follow.")
    for a in arts:
        lines.append(f"▫️ {esc(a.name)} · YT {len(a.yt)} · SC {len(a.sc)}")
    kb_rows = [[B("⭐  Find & follow an artist", "m:se", style="success")]] if admin else []
    if admin:
        for a in arts:
            kb_rows.append([B(f"✖  {cut(a.name, 32)}", f"ar:rm:{releases.artist_hash(a.name)}", style="danger")])
    kb_rows.append([B("‹ Menu", "m:main")])
    return "\n".join(lines), KB(kb_rows)


def favorites_screen(ws: int = CHAT_ID) -> tuple[str, InlineKeyboardMarkup]:
    link = topic_link(ws, favorites.topic_id(ws))
    n = favorites.count(ws)
    text = ("❤️ <b>Favorites</b>\n<blockquote>React with ❤️ to any song in the group and it is copied into the "
            "Favorites topic. Remove the heart to remove it again.</blockquote>\n"
            f"{n} song(s) so far" + (f" · <a href=\"{link}\">open topic</a>" if link else ""))
    return text, KB([[B("‹ Menu", "m:main")]])


def ago(ts: float | None) -> str:
    if not ts:
        return "not yet"
    s = int(time.time() - ts)
    return f"{s}s ago" if s < 90 else f"{s // 60} min ago" if s < 5400 else f"{s // 3600} h ago"


def status_screen(admin: bool, ws: int = CHAT_ID) -> tuple[str, InlineKeyboardMarkup]:
    def q(table: str, col: str, extra: str = "") -> int:
        cond, args = scope_where(ws, col)
        return db.execute(f"SELECT COUNT(*) FROM {table} WHERE {cond} {extra}", args).fetchone()[0]
    failed = q("failed", "playlist_id", f"AND attempts >= {playlists.MAX_ATTEMPTS}")
    bad = health.failing()
    lines = [
        "📊 <b>Status</b>",
        f"<blockquote>Playlists checked {ago(health.LAST_OK.get('playlists'))}\n"
        f"Releases checked {ago(health.LAST_OK.get('releases'))}\n"
        f"Running for {ago(health.START).replace(' ago', '')}</blockquote>",
        f"🎵 {len(playlists.read_playlist_ids(ws))} playlists · {q('tracks', 'playlist_id')} songs sent",
        f"🎤 {len(releases.read_artists(ws))} artists · {q('releases', 'key')} new releases sent",
        f"🎧 {q('picks', 'key')} songs added from search",
    ]
    lines.append(f"{'⚠️' if failed else '✅'} {failed} songs gave up after repeated failures")
    if bad and is_owner_view(admin, ws):
        lines.append("⚠️ Having trouble: " + ", ".join(f"{esc(k.split(':', 1)[-1])} ×{v}" for k, v in list(bad.items())[:5]))
    for ts, what in list(health.RECENT)[:3]:
        lines.append(f"🕘 {ago(ts)}: {esc(what)}")
    rows = [[B("🩺  Check connections", "st:check")]]
    if admin:
        rows.append([B(f"🔁  Retry failed ({failed})", "st:retry", style="primary")])
    rows.append([B("‹ Menu", "m:main")])
    return "\n".join(lines), KB(rows)


def is_owner_view(admin: bool, ws: int) -> bool:
    return admin and ws == CHAT_ID  # server-wide problems are only shown for the owner's group


def help_text() -> str:
    return (
        "📝 <b>Lyrics</b>\n<blockquote>Lyrics are sent to you in private, so the group stays clean.</blockquote>\n"
        "• Open me in private and send a song name or the music file\n"
        "• Or reply to a song in the group with /lyrics (or the word متن)\n\n"
        "<b>Commands</b>\n/menu · /favorites · /search name · /playlists · /addplaylist link · /artists · /status · /lyrics\n"
        "In private you can also just type an artist or song name, or paste a Spotify playlist link."
    )


async def ask_lyrics(bot: Bot, m: Message) -> None:
    await tg_call(lambda: bot.send_message(m.chat.id, PROMPT_LYRICS, reply_markup=ForceReply()))


def lyr_mode_button(uid: int, token: str) -> tuple[str, str]:
    import lyrics
    on = lyrics.fa_pref(uid)
    return ("🌐  English + Persian ✅" if on else "🌐  English + Persian ⬜"), f"lm:{token}"


async def do_lyrics_search(bot: Bot, m: Message, query: str) -> None:
    import lyrics
    parts = re.split(r"\s+[-–—]\s+", query.strip(), maxsplit=1)
    if len(parts) == 2:  # "Artist - Title": go straight to the lyrics
        await lyrics.deliver(bot, None, parts[0], parts[1], dest=m.chat.id)
        return
    found = await lyrics.search_candidates(query.strip())
    if not found:
        await say(bot, m, f"No lyrics found for <b>{esc(query)}</b>.\nTry <code>Artist - Title</code>.",
                  KB([[B("‹ Menu", "m:main")]]))
        return
    token = secrets.token_hex(3)
    if len(LYR) > 100:
        LYR.clear()
    LYR[token] = found
    rows = [[B(f"📝  {cut(c['artist'] + ' — ' + c['title'], 44)}", f"lg:{token}:{i}")] for i, c in enumerate(found)]
    rows.append([B(*lyr_mode_button(m.from_user.id, token))])
    rows.append([B("‹ Menu", "m:main")])
    await say(bot, m, f"📝 <b>{esc(query)}</b>\n<blockquote>Pick the song to get its lyrics.</blockquote>", KB(rows))


def clip_of(m: Message):
    """(file, suffix, duration) of whatever audio/video a message carries, else None."""
    if m.voice:
        return m.voice, ".ogg", m.voice.duration or 0
    if m.video_note:
        return m.video_note, ".mp4", m.video_note.duration or 0
    if m.video:
        return m.video, ".mp4", m.video.duration or 0
    if m.audio:
        ext = os.path.splitext(m.audio.file_name or "")[1] or ".mp3"
        return m.audio, ext, m.audio.duration or 0
    d = m.document
    if d and ((d.mime_type or "").startswith(("audio/", "video/"))
              or os.path.splitext(d.file_name or "")[1].lower() in AUDIO_EXTS):
        return d, os.path.splitext(d.file_name or "")[1] or ".mp3", 0
    return None


LYRICS_HOOK: dict = {}
AUDIO_EXTS = {".mp3", ".m4a", ".aac", ".ogg", ".oga", ".opus", ".wav", ".flac", ".wma", ".mp4", ".mov", ".mkv", ".webm", ".avi"}


async def offer_clip(bot: Bot, m: Message) -> None:
    """A tagged music file: ask whether to identify it or fetch its lyrics. Anything else: identify."""
    a = m.audio
    f = clip_of(m)
    if a or (m.document and f):  # a music file: offer the Feed as well
        tagged = a and (a.title or a.performer or " - " in (a.file_name or ""))
        rows = [[B("📥  Add to Feed", "rf", style="primary")],
                [B("🎶  Identify the song", "rc"), *([B("📝  Lyrics", "rl")] if tagged else [])]]
        return await tg_call(lambda: bot.send_message(
            m.chat.id, "What do you want from this file?", reply_to_message_id=m.message_id, reply_markup=KB(rows)))
    await recognize_clip(bot, m)


async def recognize_clip(bot: Bot, m: Message) -> None:
    """Identify the song in a voice message / video / audio file, then offer it like a search result."""
    import recognize
    why = recognize.missing()
    if why:
        log.warning("song recognition unavailable: %s", why)
        return await say(bot, m, "Song recognition is not set up on this server yet."
                         + (f"\n<code>missing: {esc(why)}</code>" if is_owner(m.from_user.id) else ""))
    found = clip_of(m)
    if not found:
        return await say(bot, m, "Send a voice message, a video or an audio file.")
    f, suffix, duration = found
    wait = await say(bot, m, "🎧 Listening…")
    try:
        hit = await recognize.identify(bot, f.file_id, getattr(f, "file_size", 0) or 0, suffix, duration)
    except ValueError:
        hit, err = None, "That file is too big (max 20 MB). Send a shorter clip."
    except Exception as e:
        log.warning("recognition failed: %s", e)
        hit, err = None, "Recognition failed right now. Try again in a minute."
    else:
        err = "I could not recognise that. Try a clearer, longer clip (10-20 s) with less noise, or type a lyric line."
    await show_hit(bot, m, wait, hit, err)


async def show_hit(bot: Bot, m: Message, wait: Message | None, hit: dict | None, err: str) -> None:
    """Replace the 'Listening…' note by the found song (+ lyrics button + search results), or by the error."""
    if wait:
        try:
            await bot.delete_message(m.chat.id, wait.message_id)
        except Exception:
            pass
    if not hit:
        return await say(bot, m, "❓ " + err)
    token = secrets.token_hex(3)
    if len(LYR) > 100:
        LYR.clear()
    LYR[token] = [dict(artist=hit["artist"], title=hit["title"], duration=0)]
    await say(bot, m, f"🎶 <b>{esc(hit['artist'])} — {esc(hit['title'])}</b>",
              KB([[B("📝  Lyrics", f"lg:{token}:0")]]))
    await do_search(bot, m, f"{hit['artist']} {hit['title']}".strip())


async def recognize_link(bot: Bot, m: Message, url: str) -> None:
    """An Instagram / TikTok link: take the post's audio and find the song."""
    import recognize
    why = recognize.missing()
    if why:
        log.warning("song recognition unavailable: %s", why)
        return await say(bot, m, "Song recognition is not set up on this server yet."
                         + (f"\n<code>missing: {esc(why)}</code>" if is_owner(m.from_user.id) else ""))
    wait = await say(bot, m, "🔗 Reading the post and listening to its audio…")
    hit, err = None, "I could not recognise the music in that post. If it only has speech or a very short/quiet sound, there is nothing to match."
    try:
        async with dl_lock():
            hit, _info = await recognize.identify_link(url)
    except recognize.LinkError as e:
        if str(e) == "login":
            err = ("Instagram did not let me read that post (it asks for a login). "
                   + ("Owner: set INSTAGRAM_COOKIES (or YTDLP_COOKIES) to a cookies.txt from a logged-in browser." if is_owner(m.from_user.id)
                      else "Try again later or send the audio/video itself."))
        else:
            err = "That post is private, deleted or not available."
    except Exception as e:
        log.warning("link recognition failed: %s", e)
        err = "Could not read that link right now. Try again later, or download the video and send it to me."
    await show_hit(bot, m, wait, hit, err)


async def check_connections() -> list[str]:
    targets = {
        "Telegram": "https://api.telegram.org", "Spotify": "https://open.spotify.com",
        "YouTube": "https://www.youtube.com", "SoundCloud": "https://soundcloud.com",
        "Lyrics (LRCLIB)": "https://lrclib.net", "Deezer": "https://api.deezer.com/infos",
    }

    async def one(name: str, url: str) -> str:
        try:
            async with aiohttp.ClientSession() as s:
                async with s.get(url, timeout=aiohttp.ClientTimeout(total=8)) as r:
                    return f"{'✅' if r.status < 500 else '❌'} {name}"
        except Exception:
            return f"❌ {name}"

    out = list(await asyncio.gather(*(one(n, u) for n, u in targets.items())))
    try:  # can yt-dlp really search YouTube from this server?
        await asyncio.to_thread(playlists._yt_search, "music", 1)
        out.append("✅ YouTube search (yt-dlp)")
    except Exception as e:
        out.append(f"❌ YouTube search (yt-dlp): {esc(health.hint(str(e)) or cut(str(e), 80))}")
    return out


# ------------------------------------------------------------------ search
WEB: dict[str, dict] = {}  # YouTube video id -> song info, for the "add from YouTube" buttons
SEARCHQ: dict[str, str] = {}  # token -> artist name typed by the user (follow without Deezer)


def web_song_search(query: str) -> list[dict]:
    """Blocking: YouTube results that look like songs (used when Deezer has nothing, e.g. Persian names)."""
    out = []
    for e in playlists._yt_search(query, 10):
        dur = e.get("duration") or 0
        if not e.get("id") or not (60 <= dur <= 720):
            continue
        chan = re.sub(r"\s*-\s*topic$", "", (e.get("channel") or e.get("uploader") or ""), flags=re.I).strip()
        out.append({"yt": e["id"], "title": releases.clean_title(e.get("title") or "", chan) or e.get("title") or "?",
                    "artist": chan or "?", "duration": int(dur), "cover": f"https://i.ytimg.com/vi/{e['id']}/mqdefault.jpg"})
        if len(out) >= 6:
            break
    return out


def is_non_latin(s: str) -> bool:
    return any(c.isalpha() and ord(c) > 0x24F for c in s)


async def do_search(bot: Bot, m: Message, query: str, uid: int | None = None) -> None:
    uid = uid or m.from_user.id
    usage_add(uid, "search")
    import recognize
    link = recognize.find_link(query)
    if link:  # Instagram / TikTok post: find the song used in it
        return await recognize_link(bot, m, link)
    pre_web: list[dict] = []
    lk = links.find(query)
    if lk:  # Spotify / Deezer / YouTube / SoundCloud link: use the song it points to
        info = await links.resolve(*lk)
        if not info:
            return await say(bot, m, "😕 I could not read that link. Send the song name instead (Artist - Title).",
                             KB([[B("‹ Menu", "m:main")]]))
        query = info["query"]
        pre_web = [info["web"]] if info.get("web") else []
    ws = ws_of(m.chat, uid)
    manage = bool(ws) and await can_manage(bot, ws, uid)
    res = await finder.smart_search(query, 8)
    arts, trks, confident = res["artists"], res["tracks"], res["confident"]
    web: list[dict] = []
    by_lyrics: list[dict] = []
    # unsure or Persian/non-Latin (Deezer is weak there): also look on YouTube directly; long queries may be lyrics
    cq = finder.clean_query(query)
    lyric_like = len(cq.split()) >= 3
    jobs = []
    if is_non_latin(query) or len(trks) < 3 or not confident:
        jobs.append(asyncio.to_thread(web_song_search, query))
    if lyric_like and not confident:
        jobs.append(music.search_by_lyrics(cq or query))
    got = await asyncio.gather(*jobs, return_exceptions=True)
    for g in got:
        if isinstance(g, Exception):
            log.warning("search part failed: %s", g)
        elif g and "yt" in g[0]:
            web = g
        elif g:
            by_lyrics = g
    have = {t["id"] for t in trks}
    by_lyrics = [t for t in by_lyrics if t["id"] not in have][:4]
    # YouTube hits: drop the ones Deezer already showed, keep the ones that really match the words
    web = [w for w in web if not any(finder.similar(w["artist"], w["title"], t["artist"], t["title"]) >= 0.75
                                    for t in trks + by_lyrics)]
    close = [w for w in web if finder.coverage(cq or query, f"{w['artist']} {w['title']}") >= 0.4]
    web = (close or web[:3])[:5]
    if pre_web:  # the exact video the person pasted: always offered first (beats, remixes, anything Deezer lacks)
        web = pre_web + [w for w in web if w["yt"] != pre_web[0]["yt"]]
    if lyric_like and not trks and not by_lyrics and not web:
        try:
            web = await asyncio.to_thread(web_song_search, query + " lyrics")
        except Exception as e:
            log.warning("web lyrics search failed: %s", e)
    if not arts and not trks and not web and not by_lyrics:
        await say(bot, m, f"Nothing found for <b>{esc(query)}</b>.\n<blockquote>Try: Artist - Title, fewer words, "
                          "or send a voice message / music file / Instagram link.</blockquote>", KB([[B("‹ Menu", "m:main")]]))
        return
    remember(trks + by_lyrics)
    if not lk and i18n.hist_on(uid):
        hist_add(uid, query)
    rows = [[B(f"🎤  {cut(a['name'], 32)} · {a['fans']:,}", f"a:{a['id']}", style="primary")] for a in arts]
    rows += [
        song_row(f"{'🎯' if (i == 0 and confident) else ''}💿  {cut(t['artist'] + ' — ' + t['title'], 36)} · {mmss(t['duration'])}",
                 f"t:{t['id']}", f"g:{t['id']}", manage)
        for i, t in enumerate(trks)
    ]
    if by_lyrics:
        rows += [song_row(f"🔤💿  {cut(t['artist'] + ' — ' + t['title'], 36)} · {mmss(t['duration'])}", f"t:{t['id']}", f"g:{t['id']}", manage)
                 for t in by_lyrics]
    if web:
        for w in web:
            WEB[w["yt"]] = w
        if len(WEB) > 500:
            for k in list(WEB)[:250]:
                WEB.pop(k, None)
        rows += [song_row(f"{'🔗  ' + w.get('platform', 'Link') + ' link: ' if w.get('exact') else '📺  '}{cut(w['title'] if w.get('exact') else w['artist'] + ' — ' + w['title'], 28 if w.get('exact') else 34)} · {mmss(w['duration'])}", f"w:{w['yt']}", f"wg:{w['yt']}", manage) for w in web]
    qtok = secrets.token_hex(3)
    SEARCHQ[qtok] = query.strip()[:80]
    extra = []
    if len(trks) >= 3:
        extra.append(B("➕  More results", f"sm:{qtok}:1"))
    if not by_lyrics and len(finder.clean_query(query).split()) >= 2:
        extra.append(B("🔤  Search by lyrics", f"sl:{qtok}"))
    if extra:
        rows.append(extra)
    if not arts and manage:
        token = secrets.token_hex(3)
        SEARCHQ[token] = query.strip()[:60]
        rows.append([B(f"⭐  Follow “{cut(query.strip(), 26)}” for new songs", f"fq:{token}", style="success")])
    rows.append([B("‹ Menu", "m:main")])
    notes = []
    if confident:
        notes.append("🎯 best match")
    elif trks and not by_lyrics:
        notes.append("Not the one? Try: Artist - Title")
    legend = []
    if trks or by_lyrics:
        legend.append("💿 Deezer catalog (I fetch the audio for you)")
    if by_lyrics:
        legend.append("🔤 matched by lyrics")
    if any(not w.get("exact") for w in web):
        legend.append("📺 found on YouTube")
    if any(w.get("exact") for w in web):
        legend.append("🔗 your link: downloaded straight from that page (beats, remixes, anything the catalog lacks)")
    notes += legend
    note = "\n<blockquote>" + "\n".join(notes) + "</blockquote>"
    await say(bot, m, f"🔎 <b>{esc(query)}</b>{note}", KB(rows))


def artist_screen(a: dict, ws: int | None = None, manage: bool = False) -> tuple[str, InlineKeyboardMarkup]:
    text = f"🎤 <b>{esc(a['name'])}</b>\n<blockquote>{a['fans']:,} fans · {a['albums']} albums</blockquote>"
    rows = []
    if manage and ws:
        fol = followed(a["name"], ws)
        rows.append([B("✅  Following" if fol else "⭐  Follow · auto-send new songs",
                       "noop" if fol else f"f:{a['id']}", style=None if fol else "success")])
    rows += [[B("🎵  Top songs", f"at:{a['id']}:0"), B("💿  Albums", f"ab:{a['id']}:0")],
             [B("‹ Menu", "m:main")]]
    return text, KB(rows)


def more_screen(query: str, token: str, tracks: list[dict], page: int, manage: bool) -> tuple[str, InlineKeyboardMarkup]:
    pages = max(1, math.ceil(len(tracks) / PER_PAGE))
    page = min(max(page, 0), pages - 1)
    chunk = tracks[page * PER_PAGE:(page + 1) * PER_PAGE]
    remember(chunk)
    rows = [song_row(f"💿  {cut(t['artist'] + ' — ' + t['title'], 36)} · {mmss(t['duration'])}", f"t:{t['id']}", f"g:{t['id']}", manage)
            for t in chunk]
    if pages > 1:
        rows.append(nav(f"sm:{token}", page, pages))
    rows.append([B("‹ Menu", "m:main")])
    return f"🔎 <b>{esc(query)}</b> · more results\n<blockquote>💿 Deezer catalog. Tap a song to get it here.</blockquote>", KB(rows)


def history_screen(uid: int) -> tuple[str, InlineKeyboardMarkup]:
    items = hist_list(uid)
    if not items:
        return "🕘 <b>Recent searches</b>\n<blockquote>Nothing yet. Search for a song and it shows up here.</blockquote>", KB([[B("‹ Menu", "m:main")]])
    rows = [[B(f"🔎  {cut(q, 40)}", f"hq:{i}")] for i, q in items]
    rows.append([B("🗑  Clear", "hx", style="danger"), B("‹ Menu", "m:main")])
    return "🕘 <b>Recent searches</b>\n<blockquote>Tap one to search it again.</blockquote>", KB(rows)


def song_row(label: str, send: str, group: str, manage: bool = True) -> list[InlineKeyboardButton]:
    """Tap the title: get the song here. Tap 👥 (group managers only): add it to the group instead."""
    return [B(label, send), B("👥", group)] if manage else [B(label, send)]


def songs_page(title: str, tracks: list[dict], page: int, prefix: str, kind: str, ident: int,
               back: list[InlineKeyboardButton], manage: bool = True) -> tuple[str, InlineKeyboardMarkup]:
    pages = max(1, math.ceil(len(tracks) / PER_PAGE))
    page = min(max(page, 0), pages - 1)
    chunk = tracks[page * PER_PAGE:(page + 1) * PER_PAGE]
    remember(chunk)
    rows = [song_row(f"💿  {cut(t['title'], 32)} · {mmss(t['duration'])}", f"t:{t['id']}", f"g:{t['id']}", manage) for t in chunk]
    if pages > 1:
        rows.append(nav(prefix, page, pages))
    if manage:
        rows.append([B("➕  All on this page", f"ap:{kind}:{ident}:{page}", style="success")])
        if kind == "al":
            rows.append([B(f"➕  Whole album ({len(tracks)})", f"ap:{kind}:{ident}:-1", style="success")])
    rows.append(back + [B("‹ Menu", "m:main")])
    hint = "Tap a song to get it here · 👥 adds it to the group." if manage else "Tap a song to get it here."
    return f"{title}\n<blockquote>{hint}</blockquote>", KB(rows)


# ------------------------------------------------------------ adding songs
async def msg_alive(bot: Bot, chat_id: int, msg_id: int) -> bool:
    """Does a message still exist? (Telegram never tells the bot about deletions, so probe with a harmless edit.)"""
    try:
        await bot.edit_message_reply_markup(chat_id=chat_id, message_id=msg_id)
    except Exception as e:
        return "not found" not in str(e).lower() and "message_id_invalid" not in str(e).lower()
    return True


async def picks_alive(bot: Bot, ws: int, key: str) -> bool:
    """Is at least one recorded copy of this song still in the group? A song nobody can find (deleted, or sent before
    songs were recorded) counts as gone, so it can be added again."""
    for (mid,) in db.execute("SELECT msg_id FROM audios WHERE chat_id=? AND key=?", (ws, key)).fetchall():
        if await msg_alive(bot, ws, mid):
            return True
    return False


async def add_song(bot: Bot, tr: dict, ws: int = CHAT_ID, job: dlq.Job | None = None) -> tuple[str, str]:
    """Returns ('ok'|'dup'|'fail', detail)."""
    usage_add(ws, "add")
    key = releases.release_key(tr["artist"], tr["title"])
    fkey = f"yt:{tr['yt']}" if tr.get("yt") else f"dz:{tr['id']}"
    skey = sk(ws, key)
    if db.execute("SELECT 1 FROM picks WHERE key=?", (skey,)).fetchone():
        if await picks_alive(bot, ws, key):
            return "dup", PICKS_TOPIC_NAME
        db.execute("DELETE FROM picks WHERE key=?", (skey,))  # it was deleted from the topic: add it again
        db.execute("DELETE FROM audios WHERE chat_id=? AND key=?", (ws, key))
        db.commit()
    if db.execute("SELECT 1 FROM releases WHERE key=?", (skey,)).fetchone():
        if await picks_alive(bot, ws, key):
            return "dup", releases.RELEASES_TOPIC_NAME
        # the release post is gone (deleted, or posted before songs were recorded): put it in Picks instead
        # (the release record stays, so the feed does not announce it again)
    if skey in _adding:
        return "dup", "already being added"
    _adding.add(skey)
    try:
        cached = db.execute("SELECT file_id FROM files WHERE track_id=?", (fkey,)).fetchone()
        if cached:
            msg = await send_audio_topic(bot, ws, "picks_topic", PICKS_TOPIC_NAME, 0xFFD67E, cached[0], song_key=key)
        else:
            tmp = tempfile.mkdtemp(prefix="telspot_pick_")
            try:
                track = {"artist": tr["artist"], "title": tr["title"], "duration": tr["duration"]}
                async with dlq.slot(job):
                    hook = job.hook if job else None
                    if tr.get("yt"):
                        path = await asyncio.to_thread(playlists.download_video, tr.get("url") or tr["yt"], tmp, hook)
                    else:
                        path = await asyncio.to_thread(playlists.download_audio, track, tmp, hook)
                img = None
                if tr.get("cover"):
                    async with aiohttp.ClientSession() as session:
                        img = await fetch_image(session, tr["cover"], max_bytes=200_000)
                msg = await send_audio_topic(
                    bot, ws, "picks_topic", PICKS_TOPIC_NAME, 0xFFD67E, FSInputFile(path), song_key=key,
                    title=tr["title"], performer=tr["artist"], duration=tr["duration"] or None,
                    thumbnail=BufferedInputFile(img, "cover.jpg") if img else None
                )
                db.execute("INSERT OR REPLACE INTO files VALUES (?, ?)", (fkey, msg.audio.file_id))
            finally:
                shutil.rmtree(tmp, ignore_errors=True)
        db.execute(
            "INSERT OR REPLACE INTO picks (key, dz_id, artist, title) VALUES (?,?,?,?)",
            (skey, tr.get("id") or 0, tr["artist"], tr["title"]),
        )
        db.commit()
        await health.ok(bot, "download", "downloads work again")
        return "ok", ""
    except dlq.Cancelled:
        return "cancel", ""
    except Exception as e:
        log.warning("add song failed: %s - %s: %s", tr["artist"], tr["title"], e)
        await health.fail(bot, "download", "Downloads keep failing (songs added from the menu)", str(e), threshold=5)
        return "fail", cut(str(e), 120)
    finally:
        _adding.discard(skey)


async def send_here(bot: Bot, tr: dict, chat_id: int, thread: int | None = None, job: dlq.Job | None = None) -> str:
    """Send the song to one chat only (the person's private chat). Nothing goes to the group."""
    usage_add(chat_id, "dl")
    fkey = f"yt:{tr['yt']}" if tr.get("yt") else f"dz:{tr['id']}"
    cached = db.execute("SELECT file_id FROM files WHERE track_id=?", (fkey,)).fetchone()
    if cached:
        await tg_call(lambda: bot.send_audio(chat_id, cached[0], message_thread_id=thread))
        return cached[0]
    tmp = tempfile.mkdtemp(prefix="telspot_here_")
    try:
        try:
            async with dlq.slot(job):
                hook = job.hook if job else None
                if tr.get("yt"):
                    path = await asyncio.to_thread(playlists.download_video, tr.get("url") or tr["yt"], tmp, hook)
                else:
                    path = await asyncio.to_thread(playlists.download_audio,
                                                   {"artist": tr["artist"], "title": tr["title"], "duration": tr["duration"]}, tmp, hook)
        except dlq.Cancelled:
            raise
        except Exception as e:
            await health.fail(bot, "download", "Downloads keep failing (songs from the menu)", str(e), threshold=5)
            raise
        if job:
            job.state = "sending"
        img = None
        if tr.get("cover"):
            async with aiohttp.ClientSession() as session:
                img = await fetch_image(session, tr["cover"], max_bytes=200_000)
        msg = await tg_call(lambda: bot.send_audio(
            chat_id, FSInputFile(path), message_thread_id=thread, title=tr["title"], performer=tr["artist"],
            duration=tr["duration"] or None, thumbnail=BufferedInputFile(img, "cover.jpg") if img else None))
        db.execute("INSERT OR REPLACE INTO files VALUES (?, ?)", (fkey, msg.audio.file_id))
        db.commit()
        await health.ok(bot, "download", "downloads work again")
        return msg.audio.file_id
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def job_text(job: dlq.Job) -> str:
    name = f"<b>{esc(job.label)}</b>"
    if job.state == "queued":
        n = dlq.ahead(job)
        return f"⏳ {name}\nIn queue: {n} ahead of you" if n else f"⏳ {name}\nStarting…"
    if job.state == "sending":
        return f"📤 {name}\nSending…"
    head = f"⬇️ {name}"
    if job.total > 1:
        head += f"\nSong {min(job.done + 1, job.total)} of {job.total}"
    return head + "\n" + (dlq.bar(job.pct) if job.pct else "Searching the best source…")


def cancel_kb(job: dlq.Job) -> InlineKeyboardMarkup:
    return KB([[B("✖  Cancel", f"xq:{job.id}", style="danger")]])


WATCH_EVERY = 2.5  # seconds between status edits


async def watch_job(bot: Bot, chat_id: int | None, message_id: int | None, job: dlq.Job, inline_id: str | None = None) -> None:
    """Keep the status message up to date until the job ends (edits only when the text changes)."""
    last = ""
    while job.state != "done":
        text = job_text(job)
        if text != last:
            last = text
            try:
                if inline_id:  # a message sent through inline mode
                    await bot.edit_message_text(text, inline_message_id=inline_id, reply_markup=cancel_kb(job), parse_mode="HTML")
                else:
                    await bot.edit_message_text(text, chat_id=chat_id, message_id=message_id,
                                                reply_markup=cancel_kb(job), parse_mode="HTML")
            except Exception:
                pass
        await asyncio.sleep(WATCH_EVERY)


async def with_status(bot: Bot, msg: Message, job: dlq.Job, work) -> None:
    """Show the status message (position / progress / Cancel) around `work()`; remove it when done."""
    status = await say(bot, msg, job_text(job), cancel_kb(job))
    watcher = asyncio.create_task(watch_job(bot, msg.chat.id, status.message_id, job))
    try:
        await work()
    except dlq.Cancelled:
        await say(bot, msg, f"✖ Cancelled: <b>{esc(job.label)}</b>")
    finally:
        dlq.finish(job)
        watcher.cancel()
        try:
            await bot.delete_message(msg.chat.id, status.message_id)
        except Exception:
            pass


async def send_here_task(bot: Bot, cb: CallbackQuery, tr: dict) -> None:
    await deliver_song(bot, cb.message, cb.from_user.id, tr)


async def deliver_song(bot: Bot, msg: Message, uid: int, tr: dict) -> None:
    """Send one song to the person (their private chat) with queue status; msg = where they asked."""
    private = msg.chat.type == "private"
    dest, thread = (msg.chat.id, None) if private else (uid, None)
    if not song_quota(uid):
        return await say(bot, msg, "⏳ You reached the hourly song limit. Try again a bit later.")
    job = dlq.start(uid, f"{tr['artist']} — {tr['title']}") if private else None
    if private and job is None:
        return await say(bot, msg, f"⏳ You already have {dlq.MAX_ACTIVE_PER_USER} downloads running. Wait for one to finish.")

    async def work() -> None:
        try:
            await send_here(bot, tr, dest, thread, job)
        except TelegramForbiddenError:
            await say(bot, msg, "Open me in private and press Start once, then tap the song again. "
                      "Songs you only want for yourself are sent there.",
                      KB([[B("📩  Open the bot", url=f"https://t.me/{(await bot.me()).username}?start=menu", style="primary")]]))
        except dlq.Cancelled:
            raise
        except Exception as e:
            log.warning("send here failed: %s", e)
            await say(bot, msg, f"❌ Could not get <b>{esc(tr['artist'])} — {esc(tr['title'])}</b>: {esc(cut(str(e), 120))}")

    if job:
        await with_status(bot, msg, job, work)
    else:
        await work()


async def add_songs_task(bot: Bot, ctx: Message, tracks: list[dict], ws: int = CHAT_ID) -> None:
    job = None
    if ctx.chat.type == "private":  # status + Cancel only where the person is alone with the bot
        label = f"{tracks[0]['artist']} — {tracks[0]['title']}" if len(tracks) == 1 else f"{len(tracks)} songs"
        job = dlq.start(ctx.chat.id, label, len(tracks))
        if job is None:
            return await say(bot, ctx, f"⏳ You already have {dlq.MAX_ACTIVE_PER_USER} downloads running. Wait for one to finish.")
    ok = dup = fail = 0
    last = ("", "")
    result: dict = {}

    async def work() -> None:
        nonlocal ok, dup, fail, last
        for tr in tracks:
            if job:
                job.check()
                job.pct = 0
            status, detail = await add_song(bot, tr, ws, job)
            if status == "cancel":
                raise dlq.Cancelled("cancelled")
            ok, dup, fail = ok + (status == "ok"), dup + (status == "dup"), fail + (status == "fail")
            last = (status, detail)
            if job:
                job.done += 1
            if len(tracks) > 1:
                await asyncio.sleep(1.5)

    if job:
        status_msg = await say(bot, ctx, job_text(job), cancel_kb(job))
        watcher = asyncio.create_task(watch_job(bot, ctx.chat.id, status_msg.message_id, job))
        try:
            await work()
        except dlq.Cancelled:
            note = f" ({ok} added before)" if ok else ""
            await say(bot, ctx, f"✖ Cancelled: <b>{esc(job.label)}</b>{note}")
            return
        finally:
            dlq.finish(job)
            watcher.cancel()
            try:
                await bot.delete_message(ctx.chat.id, status_msg.message_id)
            except Exception:
                pass
    else:
        await work()
    where = "this group" if ctx.chat.id == ws else "your group"
    if len(tracks) == 1:
        t = tracks[0]
        name = f"<b>{esc(t['artist'])} — {esc(t['title'])}</b>"
        if last[0] == "ok":
            text = f"✅ {name} → {esc(PICKS_TOPIC_NAME)} in {where}"
        elif last[0] == "dup":
            text = f"ℹ️ {name} is already in {esc(last[1])}"
        else:
            text = f"❌ Could not add {name}: {esc(last[1])}"
    else:
        text = f"✅ Added {ok} · already there {dup} · failed {fail} → {esc(PICKS_TOPIC_NAME)} in {where}"
    await say(bot, ctx, text)


# ---------------------------------------------------------------- playlists from a CSV file
PENDING_CSV: dict[str, tuple[int, int, str, list[dict]]] = {}


def is_list_file(m: Message) -> bool:
    d = m.document
    name = (d.file_name or "").lower() if d else ""
    return bool(d) and (name.endswith((".csv", ".tsv", ".txt")) or (d.mime_type or "") in ("text/csv", "text/plain"))


async def offer_csv(bot: Bot, m: Message) -> None:
    """A .csv / .txt song list was sent in private: show what was found and ask before importing."""
    uid = m.from_user.id
    ws = ws_of(m.chat, uid)
    if not ws:
        return await no_group(bot, m)
    if not await can_manage(bot, ws, uid):
        return await no_rights(bot, m, ws)
    if len(playlists.read_playlist_ids(ws)) >= limits(ws)[0]:
        return await say(bot, m, f"❌ This group already has {len(playlists.read_playlist_ids(ws))} playlists (the limit). Remove one first.")
    d = m.document
    if (d.file_size or 0) > csvimport.MAX_BYTES:
        return await say(bot, m, "The file is too big (max 2 MB).")
    try:
        buf = await bot.download(d)
        tracks, skipped = csvimport.parse(buf.read())
    except ValueError as e:
        return await say(bot, m, f"❌ {esc(str(e))}")
    except Exception as e:
        log.warning("csv download failed: %s", e)
        return await say(bot, m, "❌ I could not read that file. Send it again.")
    if not is_owner(uid) and len(tracks) > CSV_MAX_TRACKS:
        return await say(bot, m, f"❌ {len(tracks)} songs is too many (max {CSV_MAX_TRACKS} per file). Split the file.")
    name = re.sub(r"\.(csv|tsv|txt)$", "", d.file_name or "Imported playlist", flags=re.I).replace("_", " ").strip()[:60] or "Imported playlist"
    token = secrets.token_hex(3)
    PENDING_CSV[token] = (uid, ws, name, tracks)
    first = "\n".join(f"• {esc(t['artist'])} — {esc(t['title'])}" for t in tracks[:3])
    mins = max(1, len(tracks) * 15 // 60)
    text = (f"📥 <b>{esc(name)}</b>\n{len(tracks)} songs found"
            + (f" ({skipped} skipped: empty or duplicate)" if skipped else "") + f"\n{first}\n…\n"
            f"They are added to their own topic in the background (about {mins} min). Import?")
    await say(bot, m, text, KB([[B(f"✅  Import {len(tracks)} songs", f"ci:{token}:y", style="success"), B("✖  Cancel", f"ci:{token}:n")]]))


async def import_csv(bot: Bot, cb: CallbackQuery, token: str, yes: bool) -> None:
    item = PENDING_CSV.pop(token, None)
    if not item or item[0] != cb.from_user.id:
        return await cb.answer("This import expired. Send the file again.", show_alert=True)
    if not yes:
        await cb.answer("Cancelled")
        return await edit(cb, "✖ Cancelled.")
    _, ws, name, tracks = item
    if len(playlists.read_playlist_ids(ws)) >= limits(ws)[0]:
        return await cb.answer("This group is full of playlists. Remove one first.", show_alert=True)
    pid = playlists.save_csv_list(name, tracks)
    playlists.add_playlist_id(ws, pid, name)
    await cb.answer("✔")
    pk = sk(ws, pid)
    total = len(tracks)
    started = time.monotonic()
    state = {"last": 0.0}
    markup = KB([[B("✖  Stop import", f"ci:{ws}:{pid}:x")]])
    chat_id, mid = cb.message.chat.id, cb.message.message_id

    def text_for(done: int, failed: int, final: str = "") -> str:
        bar = dlq.bar(done * 100 / max(total, 1))
        eta = ""
        if done >= 3 and not final:
            left = (time.monotonic() - started) / done * (total - done)
            eta = f"\n⏱ about {max(1, int(left // 60))} min left"
        fl = f" · ⚠️ {failed} failed" if failed else ""
        return f"📥 <b>{esc(name)}</b>\n{final or bar}\n{done}/{total}{fl}{eta}"

    async def progress(done: int, tot: int, failed: int) -> None:
        now = time.monotonic()
        if done < tot and now - state["last"] < 8:
            return
        state["last"] = now
        try:
            fin = "✅ Done" if done >= tot else ""
            await bot.edit_message_text(text_for(done, failed, fin), chat_id=chat_id, message_id=mid, parse_mode="HTML",
                                        reply_markup=None if fin else markup)
        except Exception:
            pass
    playlists.PROGRESS[pk] = progress
    playlists.CANCELLED.discard(pk)
    await edit(cb, text_for(0, 0), markup)

    async def run() -> None:
        async with aiohttp.ClientSession() as session:
            try:
                await playlists.sync_playlist(bot, ws, pid, session)
            except Exception as e:
                log.error("sync after csv import failed for %s: %s", pid, e)
            finally:
                playlists.PROGRESS.pop(pk, None)
    spawn(run())


async def stop_import(bot: Bot, cb: CallbackQuery, ws_s: str, pid: str) -> None:
    """Stop a running CSV import; songs already sent stay, the rest is dropped from the group's list."""
    try:
        ws = int(ws_s)
    except ValueError:
        return await cb.answer()
    pk = sk(ws, pid)
    if not await can_manage(bot, ws, cb.from_user.id):
        return await cb.answer("Only the group's admin can do this.", show_alert=True)
    playlists.CANCELLED.add(pk)
    playlists.remove_playlist_id(ws, pid)
    await cb.answer("Stopped")
    await edit(cb, "✖ Import stopped. Songs already sent stay in the topic.")


# ---------------------------------------------------------------- playlists
async def add_playlist_from_text(bot: Bot, m: Message, text: str, ws: int = CHAT_ID) -> None:
    pid = playlists.parse_playlist_id(text)
    if not pid:
        await say(bot, m, "That does not look like a Spotify playlist link.")
        return
    if pid.startswith(("37i9dQZF1E", "37i9dQZEVX")):
        await say(bot, m, "⚠️ This is a Spotify <b>made-for-you</b> playlist (Daily Mix, Repeat Rewind, Discover Weekly…). "
                          "Spotify builds it separately for every listener, so I cannot see <i>your</i> version and would fill the topic with different songs.\n\n"
                          "Fix: in Spotify, open it, select all songs, ⋯ → Add to playlist → New playlist, make that copy <b>Public</b> and send me its link.")
        return
    have = playlists.read_playlist_ids(ws)
    if pid in have:
        await say(bot, m, "That playlist is already added.")
        return
    if len(have) >= limits(ws)[0]:
        await say(bot, m, f"❌ This group already has {len(have)} playlists (the limit). Remove one first.")
        return
    try:
        async with aiohttp.ClientSession() as session:
            data = await playlists.fetch_playlist(session, pid)
    except Exception as e:
        await say(bot, m, f"❌ Could not read it: {esc(str(e))}\nMake sure the playlist is <b>Public</b>.")
        return
    playlists.add_playlist_id(ws, pid, data["name"])
    note = "\n⚠️ Only the first ~100 songs of a playlist can be read." if len(data["tracks"]) >= 100 else ""
    await say(bot, m, f"✅ Added <b>{esc(data['name'])}</b> ({len(data['tracks'])} songs). "
                      f"Sending it to its own topic now…{note}")

    async def run() -> None:
        async with aiohttp.ClientSession() as session:
            try:
                await playlists.sync_playlist(bot, ws, pid, session)
            except Exception as e:
                log.error("sync after add failed for %s: %s", pid, e)
    spawn(run())


# ----------------------------------------------------------------- handlers
async def deny(m: Message, bot: Bot) -> None:
    rows = [[B("⭐  Join the group first", url=MAIN_LINK["url"], style="primary")]] if MAIN_LINK["url"] else []
    await say(bot, m, "To use me, first join the creator's music group.", KB(rows) if rows else None)


async def ctx(bot: Bot, chat, uid: int) -> tuple[int | None, bool]:
    """(group the menu works on, may this person change it?)"""
    ws = ws_of(chat, uid)
    return ws, bool(ws) and await can_manage(bot, ws, uid)


async def show_menu(bot: Bot, m: Message, uid: int, note: str = "") -> None:
    ws = ws_of(m.chat, uid)
    text, kb = await main_menu(bot, ws, uid, m.chat.type == "private")
    await say(bot, m, text + note, kb)


async def no_group(bot: Bot, m: Message, uid: int | None = None) -> None:
    """uid: the person who asked (m may be the bot's own message when a button was pressed)."""
    await say(bot, m, "📁 You have no group connected yet. Add me to your own supergroup (with Topics) to use this.",
              KB([[await connect_button(bot, uid or m.from_user.id)]]))


async def no_rights(bot: Bot, m: Message, ws: int | None) -> None:
    if ws == CHAT_ID:
        return await say(bot, m, "This is the creator's group: only the creator manages it. "
                                 "Connect your own group to use your own playlists.")
    await say(bot, m, "Only the group owner or its admins can change this.")


@router.message(ALLOWED_MSG, Command("menu", "start", "help"))
async def cmd_menu(m: Message, command: CommandObject, bot: Bot) -> None:
    if not await can_use(bot, m.chat, m.from_user.id):
        return await deny(m, bot)
    arg = (command.args or "").strip()
    if m.chat.type == "private" and arg == "lyrics":
        return await ask_lyrics(bot, m)
    if m.chat.type == "private" and arg.startswith("dz_") and arg[3:].isdigit():  # from an inline result
        tr = TRK.get(int(arg[3:])) or await music.track(int(arg[3:]))
        if not tr:
            return await say(bot, m, "Song not found.")
        return await deliver_song(bot, m, m.from_user.id, tr)
    await show_menu(bot, m, m.from_user.id, "\n\n" + help_text())


@router.message(ALLOWED_MSG, Command("search", "s", "artist", "follow"))
async def cmd_search(m: Message, command: CommandObject, bot: Bot) -> None:
    if not await can_use(bot, m.chat, m.from_user.id):
        return await deny(m, bot)
    if command.args:
        await do_search(bot, m, command.args.strip())
    else:
        await tg_call(lambda: bot.send_message(m.chat.id, PROMPT_SEARCH, message_thread_id=_thread(m),
                                               reply_markup=ForceReply(selective=True),
                                               reply_parameters=None))


@router.message(F.chat.type == "private", Command("mysettings", "lang", "language"))
async def cmd_prefs(m: Message, bot: Bot) -> None:
    text, kb = prefs_screen(m.from_user.id)
    await say(bot, m, text, kb)


@router.message(F.chat.type == "private", Command("history", "recent"))
async def cmd_history(m: Message, bot: Bot) -> None:
    if not await can_use(bot, m.chat, m.from_user.id):
        return await deny(m, bot)
    text, kb = history_screen(m.from_user.id)
    await say(bot, m, text, kb)


@router.message(ALLOWED_MSG, Command("playlists"))
async def cmd_playlists(m: Message, bot: Bot) -> None:
    if not await can_use(bot, m.chat, m.from_user.id):
        return await deny(m, bot)
    ws, manage = await ctx(bot, m.chat, m.from_user.id)
    if not ws:
        return await no_group(bot, m)
    text, kb = playlists_screen(manage, ws)
    await say(bot, m, text, kb)


@router.message(ALLOWED_MSG, Command("favorites", "fav"))
async def cmd_favorites(m: Message, bot: Bot) -> None:
    if not await can_use(bot, m.chat, m.from_user.id):
        return await deny(m, bot)
    ws, _ = await ctx(bot, m.chat, m.from_user.id)
    if not ws:
        return await no_group(bot, m)
    text, kb = favorites_screen(ws)
    await say(bot, m, text, kb)


@router.message(ALLOWED_MSG, Command("status"))
async def cmd_status(m: Message, bot: Bot) -> None:
    if not await can_use(bot, m.chat, m.from_user.id):
        return await deny(m, bot)
    ws, manage = await ctx(bot, m.chat, m.from_user.id)
    if not ws:
        return await no_group(bot, m)
    text, kb = status_screen(manage, ws)
    await say(bot, m, text, kb)


@router.message(ALLOWED_MSG, Command("artists"))
async def cmd_artists(m: Message, bot: Bot) -> None:
    if not await can_use(bot, m.chat, m.from_user.id):
        return await deny(m, bot)
    ws, manage = await ctx(bot, m.chat, m.from_user.id)
    if not ws:
        return await no_group(bot, m)
    text, kb = artists_screen(manage, ws)
    await say(bot, m, text, kb)


@router.message(ALLOWED_MSG, Command("collections", "collection"))
async def cmd_collections(m: Message, bot: Bot) -> None:
    if not await can_use(bot, m.chat, m.from_user.id):
        return await deny(m, bot)
    ws, manage = await ctx(bot, m.chat, m.from_user.id)
    if not ws:
        return await no_group(bot, m)
    if not manage:
        return await no_rights(bot, m, ws)
    text, kb = collections_screen(ws)
    await say(bot, m, text, kb)


@router.message(F.chat.type != "private", Command("bind"))
async def cmd_bind(m: Message, command: CommandObject, bot: Bot) -> None:
    """Inside an existing topic: /bind 🔥 makes it the collection of that emoji."""
    import collections_
    if m.chat.id not in ws_ids() or not await can_manage(bot, m.chat.id, m.from_user.id):
        return
    if not m.message_thread_id:
        return await say(bot, m, "Send /bind 🔥 inside the topic you want to turn into a collection.")
    emoji = collections_.norm((command.args or "").strip().split(" ")[0])
    ok = dict(await collections_.icons(bot, m.chat.id))
    if not emoji or emoji not in ok:
        return await say(bot, m, "Send /bind followed by one emoji that works as a reaction here, like: /bind 🔥\n"
                                 "Available: " + " ".join(ok) if ok else "No usable emoji found for this group.")
    cur = collections_.bound(m.chat.id, emoji)
    if cur and cur["topic_id"] != m.message_thread_id:
        return await say(bot, m, f"{emoji} already belongs to “{cur['name']}”.")
    name = (m.reply_to_message.forum_topic_created.name if m.reply_to_message and m.reply_to_message.forum_topic_created
            else f"{emoji} collection")
    collections_.save(m.chat.id, emoji, m.message_thread_id, name, ok[emoji])
    await say(bot, m, f"🗂 Done: react with {emoji} on any song and I copy it into this topic.")


@router.message(F.chat.type == "private", Command("settings"))
async def cmd_settings(m: Message, bot: Bot) -> None:
    if not is_owner(m.from_user.id):
        return
    text, kb = settings_screen()
    await say(bot, m, text, kb)


@router.message(F.chat.type == "private", Command("groups", "mygroups"))
async def cmd_groups(m: Message, bot: Bot) -> None:
    if not await can_use(bot, m.chat, m.from_user.id):
        return await deny(m, bot)
    if not user_ws(m.from_user.id):
        return await no_group(bot, m)
    text, kb = switch_screen(m.from_user.id)
    await say(bot, m, text, kb)


@router.message(ALLOWED_MSG, Command("addplaylist", "add"))
async def cmd_addplaylist(m: Message, command: CommandObject, bot: Bot) -> None:
    if not await can_use(bot, m.chat, m.from_user.id):
        return await deny(m, bot)
    ws, manage = await ctx(bot, m.chat, m.from_user.id)
    if not ws:
        return await no_group(bot, m)
    if not manage:
        return await no_rights(bot, m, ws)
    if command.args:
        await add_playlist_from_text(bot, m, command.args, ws)
    else:
        await tg_call(lambda: bot.send_message(m.chat.id, PROMPT_PLAYLIST, message_thread_id=_thread(m),
                                               reply_markup=ForceReply(selective=True)))


async def start_coll_pick(bot: Bot, m: Message) -> None:
    import collections_
    ws, manage = await ctx(bot, m.chat, m.from_user.id)
    if not manage:
        return await no_rights(bot, m, ws)
    name = (m.text or "").strip()[:60]
    if not name:
        return await say(bot, m, "Send a name for the collection.")
    used = {c["emoji"] for c in collections_.listing(ws)}
    try:
        choices = [(e, i) for e, i in await collections_.icons(bot, ws) if e not in used]
    except Exception as e:
        log.warning("icons: %s", e)
        return await say(bot, m, "Could not read the icon list right now. Try again later.")
    if not choices:
        return await say(bot, m, "No free emoji left (or none works as an icon and a reaction in this group).")
    token = secrets.token_hex(3)
    if len(COLL_PICK) > 50:
        COLL_PICK.clear()
    COLL_PICK[token] = {"name": name, "ws": ws, "icons": choices}
    rows, row = [], []
    for i, (e, _) in enumerate(choices):
        row.append(B(e, f"cp:{token}:{i}"))
        if len(row) == 6:
            rows.append(row); row = []
    if row:
        rows.append(row)
    rows.append([B("✖  Cancel", "m:co")])
    await say(bot, m, f"🗂 <b>{esc(name)}</b>\nPick its emoji. It becomes the topic icon, and reacting with it on a song "
                      "copies the song there.", KB(rows))


async def is_prompt_reply(m: Message, bot: Bot) -> bool:
    r = m.reply_to_message
    return bool(r and prompt_of(r.text) in PROMPTS and r.from_user and r.from_user.id == await my_id(bot))


@router.message(ALLOWED_MSG, F.text, is_prompt_reply)
async def on_prompt_reply(m: Message, bot: Bot) -> None:
    if not await can_use(bot, m.chat, m.from_user.id):
        return await deny(m, bot)
    if prompt_of(m.reply_to_message.text) == PROMPT_LYRICS:
        return await do_lyrics_search(bot, m, m.text)
    if prompt_of(m.reply_to_message.text) == PROMPT_COLL:
        return await start_coll_pick(bot, m)
    if prompt_of(m.reply_to_message.text) == PROMPT_PLAYLIST:
        ws, manage = await ctx(bot, m.chat, m.from_user.id)
        if not manage:
            return await no_rights(bot, m, ws)
        await add_playlist_from_text(bot, m, m.text, ws)
    else:
        await do_search(bot, m, m.text.strip())


@router.message(F.chat.type == "private", F.text, ~F.text.startswith("/"))
async def on_private_text(m: Message, bot: Bot) -> None:
    """In a private chat: a playlist link adds the playlist to your group, anything else is a search."""
    if not await can_use(bot, m.chat, m.from_user.id):
        return await deny(m, bot)
    if playlists.parse_playlist_id(m.text):
        ws, manage = await ctx(bot, m.chat, m.from_user.id)
        if not ws:
            return await no_group(bot, m)
        if not manage:
            return await no_rights(bot, m, ws)
        await add_playlist_from_text(bot, m, m.text, ws)
    else:
        await do_search(bot, m, m.text.strip())


CB_PATTERN = r"^(m|pl|ar|a|at|ab|al|ap|t|g|w|wg|lg|f|fq|fs|fo|fc|st|sw|cfg|rc|rl|lfa|lm|co|cp|sm|sl|hq|hx|ps|xq|ci|noop)(:|$)"


@router.callback_query(ALLOWED_CB, F.data.regexp(CB_PATTERN))
async def on_callback(cb: CallbackQuery, bot: Bot) -> None:
    msg = cb.message
    if msg is None:
        return await cb.answer()
    uid = cb.from_user.id
    if not await can_use(bot, msg.chat, uid):
        return await cb.answer("Join the creator's group first.", show_alert=True)
    p = (cb.data or "").split(":")
    cmd = p[0] if len(p) == 1 or p[0] not in ("pl", "ar", "st", "cfg", "co") else f"{p[0]}:{p[1]}"
    ws, manage = await ctx(bot, msg.chat, uid)
    ADMIN_ONLY = {"co:new", "co:rm", "cp", "m:co", "pl:add", "pl:rm", "ar:rm", "st:retry", "f", "fq", "fs", "fo", "ap", "g", "wg"}
    if cmd in ADMIN_ONLY and not manage:
        return await cb.answer("Only the group owner or admins can do that." if ws else "Connect your own group first.",
                               show_alert=True)
    if cmd.startswith("cfg") or (cmd == "m" and len(p) > 1 and p[1] == "cf"):
        if not is_owner(uid):
            return await cb.answer("Only the owner can do that.", show_alert=True)
        if cmd == "cfg:ao":
            set_setting("access_open", "0" if access_open() else "1")
            await cb.answer("Saved")
        elif cmd == "cfg:gl":
            await cb.answer()
            text, kb = groups_admin_screen()
            return await edit(cb, text, kb)
        elif cmd == "cfg:g":
            await cb.answer()
            text, kb = await group_detail(bot, int(p[2]))
            return await edit(cb, text, kb)
        elif cmd == "cfg:gd":
            cid = int(p[2])
            owner = ws_owner(cid)
            from core import ws_unregister
            ws_unregister(cid)
            try:
                await bot.leave_chat(cid)
            except Exception:
                pass
            if owner:
                try:
                    await bot.send_message(owner, "ℹ️ The bot owner disconnected your group. Data is kept.")
                except Exception:
                    pass
            await cb.answer("Disconnected")
            text, kb = groups_admin_screen()
            return await edit(cb, text, kb)
        elif cmd == "cfg:rj":
            set_setting("require_join", "0" if require_join() else "1")
            await cb.answer("Saved")
        else:
            await cb.answer()
        text, kb = settings_screen()
        return await edit(cb, text, kb)
    if cmd == "sw":
        if int(p[1]) in user_ws(uid):
            set_active_ws(uid, int(p[1]))
        await cb.answer("Switched")
        text, kb = await main_menu(bot, ws_of(msg.chat, uid), uid, msg.chat.type == "private")
        return await edit(cb, text, kb)

    if cmd == "rf":
        import feed
        src = msg.reply_to_message
        if not src or not (src.audio or src.document):
            return await cb.answer("Send the file again.", show_alert=True)
        got = feed.add_message(src, uid)
        await cb.answer("Added to Feed 📥 (open it in the player)" if got and got[1] else "Already in the Feed", show_alert=False)
        try:
            await msg.delete()
        except Exception:
            pass
        return
    if cmd in ("rc", "rl"):
        src = msg.reply_to_message
        if not src or not clip_of(src):
            return await cb.answer("Send the file again.", show_alert=True)
        await cb.answer()
        if cmd == "rc":
            return spawn(recognize_clip(bot, src))
        return await LYRICS_HOOK["audio"](bot, src, uid)  # set by bot.py
    if cmd == "lm":  # toggle "English + Persian" for this person's lyrics
        import lyrics
        lyrics.set_fa_pref(uid, not lyrics.fa_pref(uid))
        await cb.answer("English + Persian" if lyrics.fa_pref(uid) else "English only")
        try:
            kb = msg.reply_markup.inline_keyboard
            kb[-2][0] = B(*lyr_mode_button(uid, p[1]))
            await tg_call(lambda: msg.edit_reply_markup(reply_markup=InlineKeyboardMarkup(inline_keyboard=kb)))
        except Exception as e:
            log.debug("lm edit: %s", e)
        return
    if cmd == "lfa":  # button under delivered lyrics: switch this song to / from the translated version
        import lyrics
        ent = lyrics.PENDING.get(p[1])
        if not ent:
            return await cb.answer("Search again, this button expired.", show_alert=True)
        await cb.answer("🌐 Translating…" if p[2] == "1" else "📝")
        lyrics.PENDING.pop(p[1], None)
        return await lyrics.deliver(bot, None, ent["artist"], ent["title"], ent["duration"], dest=uid,
                                    fa=p[2] == "1", replace=ent if ent["ids"] else None)
    if cmd == "noop":
        return await cb.answer()
    if cmd in ("co:new", "co:rm", "cp", "m:co"):
        import collections_
        await cb.answer()
        if cmd == "co:new":
            return await tg_call(lambda: bot.send_message(msg.chat.id, PROMPT_COLL, message_thread_id=_thread(msg),
                                                          reply_markup=ForceReply()))
        if cmd == "co:rm":
            collections_.remove(ws, p[2])
            text, kb = collections_screen(ws)
            return await edit(cb, text, kb)
        if cmd == "cp":
            st = COLL_PICK.pop(p[1], None)
            if not st or st["ws"] != ws:
                return await cb.answer("Start again with ➕ New collection.", show_alert=True)
            emoji, icon = st["icons"][int(p[2])]
            if collections_.bound(ws, emoji):
                return await cb.answer("That emoji is taken.", show_alert=True)
            try:
                c = await collections_.create(bot, ws, emoji, icon, st["name"])
            except Exception as e:
                log.warning("create collection: %s", e)
                return await edit(cb, "❌ Could not create the topic. The bot needs the Manage topics right.", None)
            text, kb = collections_screen(ws)
            return await edit(cb, f"✅ Created {emoji} <b>{esc(st['name'])}</b>. React with {emoji} on a song to add it.\n\n" + text, kb)
        text, kb = collections_screen(ws)  # m:co
        return await edit(cb, text, kb)
    if cmd == "m":
        await cb.answer()
        what = p[1]
        if what == "main":
            text, kb = await main_menu(bot, ws, uid, msg.chat.type == "private")
            return await edit(cb, text, kb)
        if what == "sw":
            text, kb = switch_screen(uid)
            return await edit(cb, text, kb)
        if what == "ps":
            text, kb = prefs_screen(uid)
            return await edit(cb, text, kb)
        if what == "hi":
            text, kb = history_screen(uid)
            return await edit(cb, text, kb)
        if what in ("fv", "pl", "ar", "st", "co") and not ws:
            return await no_group(bot, msg, uid)
        if what == "co":
            if not manage:
                return await no_rights(bot, msg, ws)
            text, kb = collections_screen(ws)
            return await edit(cb, text, kb)
        if what == "fv":
            text, kb = favorites_screen(ws)
            return await edit(cb, text, kb)
        if what == "pl":
            text, kb = playlists_screen(manage, ws)
            return await edit(cb, text, kb)
        if what == "ar":
            text, kb = artists_screen(manage, ws)
            return await edit(cb, text, kb)
        if what == "ly":
            if msg.chat.type == "private":
                return await ask_lyrics(bot, msg)
            link = f"https://t.me/{(await bot.me()).username}?start=lyrics"
            return await edit(cb, help_text(), KB([[B("📩  Open the bot for lyrics", url=link, style="primary")],
                                                   [B("‹ Menu", "m:main")]]))
        if what == "st":
            text, kb = status_screen(manage, ws)
            return await edit(cb, text, kb)
        if what == "se":
            return await tg_call(lambda: bot.send_message(
                msg.chat.id, PROMPT_SEARCH, message_thread_id=_thread(msg), reply_markup=ForceReply()))
    if cmd == "lg":
        import lyrics
        lst = LYR.get(p[1])
        c = lst[int(p[2])] if lst and int(p[2]) < len(lst) else None
        if not c:
            return await cb.answer("Search again, this result expired.", show_alert=True)
        try:
            await cb.answer("📝 Finding lyrics…")
            return await lyrics.deliver(bot, None, c["artist"], c["title"], c["duration"], dest=uid)
        except Exception as e:
            log.warning("lyrics delivery failed: %s", e)
            return
    if cmd == "st:retry":
        cond, args = scope_where(ws, "playlist_id")
        n = db.execute(f"SELECT COUNT(*) FROM failed WHERE {cond}", args).fetchone()[0]
        db.execute(f"DELETE FROM failed WHERE {cond}", args)
        db.commit()
        await cb.answer(f"🔁 Retrying {n} song(s)…")

        async def again() -> None:
            await playlists.sync_all(bot)
        spawn(again())
        text, kb = status_screen(True, ws)
        return await edit(cb, text, kb)
    if cmd == "st:check":
        await cb.answer("🩺 Checking…")
        await edit(cb, "🩺 Checking connections…")
        results = await check_connections()
        text, kb = status_screen(manage, ws)
        return await edit(cb, "🩺 <b>Connections</b>\n" + "\n".join(results) + "\n\n" + text, kb)
    if cmd == "pl:add":
        await cb.answer()
        return await tg_call(lambda: bot.send_message(
            msg.chat.id, PROMPT_PLAYLIST, message_thread_id=_thread(msg), reply_markup=ForceReply()))
    if cmd == "pl:rm":
        playlists.remove_playlist_id(ws, p[2])
        await cb.answer("Removed. Songs already in Telegram stay.")
        text, kb = playlists_screen(True, ws)
        return await edit(cb, text, kb)
    if cmd == "ar:rm":
        arts = [a for a in releases.read_artists(ws) if releases.artist_hash(a.name) != p[2]]
        releases.write_artists(arts, ws)
        await cb.answer("Unfollowed.")
        text, kb = artists_screen(True, ws)
        return await edit(cb, text, kb)

    if cmd == "a":
        a = await music.artist(int(p[1]))
        if not a:
            return await cb.answer("Artist not found.", show_alert=True)
        await cb.answer()
        text, kb = artist_screen(a, ws, manage)
        return await edit(cb, text, kb)
    if cmd in ("at", "ab", "al"):
        await cb.answer()
        ident, page = int(p[1]), int(p[2])
        if cmd == "at":
            a, tracks = await music.artist(ident), await music.artist_top(ident)
            title = f"🎵 <b>{esc(a['name'] if a else '')}</b> — top songs"
            text, kb = songs_page(title, tracks, page, f"at:{ident}", "at", ident, [B("‹ Artist", f"a:{ident}")], manage)
            return await edit(cb, text, kb)
        if cmd == "ab":
            a, albums = await music.artist(ident), await music.artist_albums(ident)
            pages = max(1, math.ceil(len(albums) / PER_PAGE))
            page = min(max(page, 0), pages - 1)
            rows = [[B(f"💿 {al['year']} · {cut(al['title'], 38)} ({al['type']})", f"al:{al['id']}:0")]
                    for al in albums[page * PER_PAGE:(page + 1) * PER_PAGE]]
            if pages > 1:
                rows.append(nav(f"ab:{ident}", page, pages))
            rows.append([B("‹ Artist", f"a:{ident}"), B("‹ Menu", "m:main")])
            return await edit(cb, f"💿 <b>{esc(a['name'] if a else '')}</b> — albums & singles", KB(rows))
        al = await music.album(ident)
        if not al:
            return await cb.answer("Album not found.", show_alert=True)
        title = f"💿 <b>{esc(al['title'])}</b> ({al['year']}) — {esc(al['artist'])}"
        back = [B("‹ Albums", f"ab:{al['artist_id']}:0")] if al.get("artist_id") else []
        text, kb = songs_page(title, al["tracks"], page, f"al:{ident}", "al", ident, back, manage)
        return await edit(cb, text, kb)
    if cmd == "t":
        tr = TRK.get(int(p[1])) or await music.track(int(p[1]))
        if not tr:
            return await cb.answer("Song not found.", show_alert=True)
        await cb.answer("⏳ Getting it for you…")
        return spawn(send_here_task(bot, cb, tr))
    if cmd == "g":
        tr = TRK.get(int(p[1])) or await music.track(int(p[1]))
        if not tr:
            return await cb.answer("Song not found.", show_alert=True)
        await cb.answer("⏳ Adding… I'll tell you when it's in the group.")
        return spawn(add_songs_task(bot, msg, [tr], ws))
    if cmd == "ap":  # ap:<kind>:<id>:<page>   (page -1 = whole album)
        kind, ident, page = p[1], int(p[2]), int(p[3])
        if kind == "at":
            tracks = await music.artist_top(ident)
        else:
            al = await music.album(ident)
            tracks = al["tracks"] if al else []
        if page >= 0:
            tracks = tracks[page * PER_PAGE:(page + 1) * PER_PAGE]
        tracks = tracks[:MAX_ADD_ALL]
        if not tracks:
            return await cb.answer("Nothing to add.", show_alert=True)
        await cb.answer(f"⏳ Adding {len(tracks)} songs…")
        return spawn(add_songs_task(bot, msg, tracks, ws))

    if cmd == "ci":
        if p[-1] == "x":
            return await stop_import(bot, cb, p[1], p[2])
        return await import_csv(bot, cb, p[1], p[2] == "y")
    if cmd == "xq":
        job = dlq.JOBS.get(p[1])
        if not job or job.uid != uid:
            return await cb.answer("Already finished.")
        job.cancel()
        return await cb.answer("✖ Cancelling…")

    # ---- more results / lyrics search / history
    if cmd == "sm":
        q = SEARCHQ.get(p[1])
        if not q:
            return await cb.answer("Search again, this button expired.", show_alert=True)
        await cb.answer()
        res = await finder.smart_search(q, 40)
        text, kb = more_screen(q, p[1], res["tracks"], int(p[2]), manage)
        return await edit(cb, text, kb)
    if cmd == "sl":
        q = SEARCHQ.get(p[1])
        if not q:
            return await cb.answer("Search again, this button expired.", show_alert=True)
        await cb.answer("🔤 Searching lyrics…")
        found = await music.search_by_lyrics(finder.clean_query(q) or q, 8)
        if not found:
            return await cb.answer("No song found with those words.", show_alert=True)
        remember(found)
        rows = [song_row(f"🔤💿  {cut(t['artist'] + ' — ' + t['title'], 36)} · {mmss(t['duration'])}", f"t:{t['id']}", f"g:{t['id']}", manage)
                for t in found]
        rows.append([B("‹ Menu", "m:main")])
        return await edit(cb, f"🔎 <b>{esc(q)}</b> · matched by lyrics\n<blockquote>🔤💿 Deezer songs whose lyrics contain these words.</blockquote>", KB(rows))
    if cmd == "hq":
        q = hist_get(uid, int(p[1]))
        if not q:
            return await cb.answer("Gone.", show_alert=True)
        await cb.answer("🔎")
        return await do_search(bot, msg, q, uid)
    if cmd == "ps":
        import lyrics
        if p[1] == "lang":
            i18n.set_lang(uid, "en" if i18n.lang(uid) == "fa" else "fa")
        elif p[1] == "fa":
            lyrics.set_fa_pref(uid, not lyrics.fa_pref(uid))
        elif p[1] == "hist":
            i18n.set_hist(uid, not i18n.hist_on(uid))
        await cb.answer("✔")
        text, kb = prefs_screen(uid)
        return await edit(cb, text, kb)
    if cmd == "hx":
        hist_clear(uid)
        await cb.answer("Cleared")
        text, kb = history_screen(uid)
        return await edit(cb, text, kb)

    # ---- follow an artist: pick where to watch, then save
    if cmd in ("f", "fq"):
        if cmd == "f":
            a = await music.artist(int(p[1]))
            name = a["name"] if a else None
        else:
            name = SEARCHQ.get(p[1])
        if not name:
            return await cb.answer("Artist not found. Search again.", show_alert=True)
        await cb.answer("🔎 Looking for channels…")
        await edit(cb, f"⏳ Looking for <b>{esc(name)}</b> on YouTube and SoundCloud…")
        cands = await asyncio.to_thread(releases.follow_candidates, name)
        for k in [k for k, v in PENDING.items() if time.time() - v["ts"] > 1800]:
            PENDING.pop(k, None)
        token = secrets.token_hex(3)
        PENDING[token] = {"name": name, "cands": cands, "ts": time.time()}
        text, kb = follow_screen(token)
        return await edit(cb, text, kb)
    if cmd in ("w", "wg"):
        w = WEB.get(p[1])
        if not w:
            return await cb.answer("Search again, this result expired.", show_alert=True)
        await cb.answer("⏳ Getting it for you…" if cmd == "w" else "⏳ Adding… I'll tell you when it's in the group.")
        return spawn(send_here_task(bot, cb, w) if cmd == "w" else add_songs_task(bot, msg, [w], ws))
    if cmd in ("fs", "fo", "fc"):
        st = PENDING.get(p[1])
        if not st:
            return await cb.answer("This dialog expired. Open the artist again.", show_alert=True)
        if cmd == "fc":
            PENDING.pop(p[1], None)
            await cb.answer("Cancelled.")
            text, kb = await main_menu(bot, ws, uid, msg.chat.type == "private")
            return await edit(cb, text, kb)
        if cmd == "fs":
            c = st["cands"][int(p[2])]
            c["on"] = not c["on"]
            await cb.answer()
            text, kb = follow_screen(p[1])
            return await edit(cb, text, kb)
        picks = [(c["platform"], c["id"], c["label"]) for c in st["cands"] if c["on"]]
        if not picks:
            return await cb.answer("Select at least one source.", show_alert=True)
        arts = releases.read_artists(ws)
        if len(arts) >= limits(ws)[1] and not followed(st["name"], ws):
            return await cb.answer(f"Limit reached: {limits(ws)[1]} artists per group.", show_alert=True)
        releases.add_artist(arts, st["name"], picks, save=True, chat_id=ws)
        PENDING.pop(p[1], None)
        await cb.answer("Saved!")
        return await edit(
            cb,
            f"⭐ Following <b>{esc(st['name'])}</b> on {len(picks)} source(s).\n"
            f"New songs will appear in <b>{esc(releases.RELEASES_TOPIC_NAME)}</b> "
            "(songs that already exist are ignored; checks run every few minutes).",
            KB([[B("‹ Menu", "m:main")]]),
        )
    await cb.answer()


def follow_screen(token: str) -> tuple[str, InlineKeyboardMarkup]:
    st = PENDING[token]
    head = (f"⭐ <b>{esc(st['name'])}</b>\n<blockquote>Where should I watch for new songs? "
            "Tap to toggle, then Save. An “- Topic” YouTube channel is usually the fastest.</blockquote>")
    if not st["cands"]:
        return head + "\n\nI could not find channels automatically.", KB([[B("✖  Cancel", f"fc:{token}", style="danger")]])
    rows = []
    for i, c in enumerate(st["cands"]):
        site = "YouTube" if c["platform"] == "yt" else "SoundCloud"
        rows.append([B(f"{'✅' if c['on'] else '⬜'}  {site} · {cut(c['label'], 38)}", f"fs:{token}:{i}")])
    rows.append([B("💾  Save", f"fo:{token}", style="success"), B("✖  Cancel", f"fc:{token}", style="danger")])
    return head, KB(rows)
