"""Inline mode: type @bot song name in any chat. Songs the bot already has play right there; for the rest a
"🎵 Artist — Title" card with a button that opens the bot and sends the song to the person who taps it."""
from __future__ import annotations

import asyncio
from types import SimpleNamespace

from aiogram import Bot, Router
from aiogram.types import (
    InlineKeyboardButton as B, InlineKeyboardMarkup as KB, InlineQuery, InlineQueryResultArticle,
    InlineQueryResultCachedAudio, InlineQueryResultsButton, InputTextMessageContent,
)

import access
import finder
from core import can_use, db, log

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
