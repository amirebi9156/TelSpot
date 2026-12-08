"""Inline mode: type @bot song name in any chat. Songs the bot already has play right there; for the rest a
"🎵 Artist — Title" card with a button that opens the bot and sends the song to the person who taps it."""
from __future__ import annotations

import asyncio
from types import SimpleNamespace

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramForbiddenError
from aiogram.types import (
    CallbackQuery, ChosenInlineResult, InlineKeyboardButton as B, InlineKeyboardMarkup as KB, InlineQuery,
    InlineQueryResultArticle, InlineQueryResultCachedAudio, InlineQueryResultsButton, InputMediaAudio,
    InputTextMessageContent,
)

import access
import dlq
import finder
import music
from core import STORAGE_CHAT_ID, can_use, db, log, song_quota

router = Router()
ENABLED: bool | None = None  # set at start from getMe; None = unknown
MIN_LEN = 2
LIMIT = 12
TIMEOUT = 5.0  # Telegram drops inline answers that take too long


def mmss(sec) -> str:
    sec = int(sec or 0)
    return f"{sec // 60}:{sec % 60:02d}"


def esc(s) -> str:
    return str(s or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def results_for(tracks: list[dict], me: str) -> list:
    out = []
    for t in tracks[:LIMIT]:
        cached = db.execute("SELECT file_id FROM files WHERE track_id=?", (f"dz:{t['id']}",)).fetchone()
        if cached:  # already in Telegram: plays right in the chat
            out.append(InlineQueryResultCachedAudio(id=f"a{t['id']}", audio_file_id=cached[0]))
            continue
        out.append(InlineQueryResultArticle(
            id=f"t{t['id']}",
            title=f"{t['artist']} — {t['title']}",
            description=f"{mmss(t.get('duration'))} · {t.get('album') or ''}".strip(" ·"),
            thumbnail_url=t.get("cover") or None,
            input_message_content=InputTextMessageContent(
                message_text=f"🎵 <b>{esc(t['artist'])} — {esc(t['title'])}</b>", parse_mode="HTML"),
            reply_markup=KB(inline_keyboard=[[B(text="⬇️ Get the song · دریافت آهنگ",
                                                 url=f"https://t.me/{me}?start=dz_{t['id']}")]]),
        ))
    return out


def open_button(text: str = "Open Tel Spot") -> InlineQueryResultsButton:
    return InlineQueryResultsButton(text=text, start_parameter="menu")


@router.inline_query()
async def on_inline(q: InlineQuery, bot: Bot) -> None:
    uid = q.from_user.id
    if access.blocked(uid):
        return await q.answer([], cache_time=30, is_personal=True)
    if access.gate_on() and not access.verified(uid):
        return await q.answer([], cache_time=5, is_personal=True, button=open_button("Verify first · ابتدا تأیید کنید"))
    if not await can_use(bot, SimpleNamespace(type="private", id=uid), uid):
        return await q.answer([], cache_time=5, is_personal=True, button=open_button("Join the group first · اول عضو شوید"))
    text = (q.query or "").strip()
    if len(text) < MIN_LEN:
        return await q.answer([], cache_time=5, button=open_button("Type a song or artist · نام آهنگ یا خواننده"))
    try:
        res = await asyncio.wait_for(finder.smart_search(text, LIMIT), TIMEOUT)
    except Exception as e:
        log.info("inline search failed for %r: %s", text, e)
        return await q.answer([], cache_time=3, button=open_button("Search failed, tap to open the bot"))
    me = (await bot.me()).username
    items = results_for(res["tracks"], me)
    await q.answer(items, cache_time=60, is_personal=False,
                   button=open_button("Open Tel Spot" if items else "Nothing found · چیزی پیدا نشد"))


# --------------------------------------------- the song appears in the chat itself
def deep_kb(me: str, tid: int) -> KB:
    return KB(inline_keyboard=[[B(text="⬇️ Get the song · دریافت آهنگ", url=f"https://t.me/{me}?start=dz_{tid}")]])


async def edit_text(bot: Bot, imid: str, text: str, kb: KB | None) -> None:
    try:
        await bot.edit_message_text(text, inline_message_id=imid, reply_markup=kb, parse_mode="HTML")
    except Exception as e:
        log.info("inline edit failed: %s", e)


@router.chosen_inline_result()
async def on_chosen(r: ChosenInlineResult, bot: Bot) -> None:
    """Needs /setinlinefeedback = Enabled in @BotFather. The person picked a card: get the song, put the audio
    file into that very message (a file id is the only thing Telegram lets an inline message be edited to)."""
    imid = r.inline_message_id
    if not imid or not r.result_id.startswith("t") or not r.result_id[1:].isdigit():
        return
    import ui  # late: ui is large and does not need inline
    uid, tid = r.from_user.id, int(r.result_id[1:])
    me = (await bot.me()).username
    back = deep_kb(me, tid)
    if access.blocked(uid) or (access.gate_on() and not access.verified(uid)) \
            or not await can_use(bot, SimpleNamespace(type="private", id=uid), uid):
        return await edit_text(bot, imid, "🎵 Open the bot to get this song · برای دریافت وارد ربات شوید", back)
    tr = ui.TRK.get(tid) or await music.track(tid)
    if not tr:
        return await edit_text(bot, imid, "😕 Song not found.", None)
    label = f"{tr['artist']} — {tr['title']}"
    if not song_quota(uid):
        return await edit_text(bot, imid, f"⏳ <b>{ui.esc(label)}</b>\nHourly limit reached · سقف ساعتی", back)
    job = dlq.start(uid, label)
    if job is None:
        return await edit_text(bot, imid, f"⏳ <b>{ui.esc(label)}</b>\nToo many downloads at once · چند دانلود هم‌زمان", back)
    watcher = asyncio.create_task(ui.watch_job(bot, None, None, job, inline_id=imid))
    try:
        cached = db.execute("SELECT file_id FROM files WHERE track_id=?", (f"dz:{tid}",)).fetchone()
        if cached:
            fid = cached[0]
        else:
            target = STORAGE_CHAT_ID or uid  # where the file is uploaded once to get its file id
            fid = await ui.send_here(bot, tr, target, None, job)
        await bot.edit_message_media(media=InputMediaAudio(media=fid), inline_message_id=imid)
    except dlq.Cancelled:
        watcher.cancel()
        await edit_text(bot, imid, f"✖ Cancelled · لغو شد: <b>{ui.esc(label)}</b>", back)
    except TelegramForbiddenError:  # never opened the bot, so it cannot upload to them
        watcher.cancel()
        await edit_text(bot, imid, f"🎵 <b>{ui.esc(label)}</b>\nTap to open the bot once, then it sends the song · یک بار ربات را باز کنید", back)
    except Exception as e:
        log.warning("inline song failed: %s", e)
        watcher.cancel()
        await edit_text(bot, imid, f"🎵 <b>{ui.esc(label)}</b>\n❌ Could not put it here, tap to get it in the bot · دریافت در ربات", back)
    finally:
        dlq.finish(job)
        watcher.cancel()


@router.callback_query(F.data.startswith("xq:"), F.inline_message_id)
async def on_inline_cancel(cb: CallbackQuery) -> None:
    job = dlq.JOBS.get(cb.data[3:])
    if not job or job.uid != cb.from_user.id:
        return await cb.answer("Already finished." if not job else "Not yours.")
    job.cancel()
    await cb.answer("✖ Cancelling…")
