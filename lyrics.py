"""Lyrics lookup via LRCLIB (https://lrclib.net), a free community lyrics database (no API key)."""
from __future__ import annotations

import asyncio
import re
import secrets
import unicodedata

import aiohttp
from aiogram import Bot
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import BufferedInputFile, InlineKeyboardButton, InlineKeyboardMarkup, Message, ReplyParameters

from core import db, log, tg_call

API = "https://lrclib.net/api"
UA = {"User-Agent": "TelSpot/1.0 (https://github.com/amirebi9156/TelSpot)"}
GT_URL = "https://translate.googleapis.com/translate_a/single"
db.execute("CREATE TABLE IF NOT EXISTS lyrics_fa (key TEXT PRIMARY KEY, text TEXT)")
# token -> {artist, title, duration, ids, doc}: lets the translate button edit the messages it sits under
PENDING: dict[str, dict] = {}
MSG_LIMIT = 4000  # Telegram allows 4096 characters per message
MAX_MESSAGES = 3  # longer lyrics are sent as a .txt file instead


def first_artist(artist: str) -> str:
    return (artist or "").split(",")[0].strip()


def clean_title(title: str) -> str:
    """Drop '(feat. X)', '- From "Album"', '- Remastered 2011' style noise that breaks matching."""
    t = re.sub(r"\s*[\(\[]\s*(?:feat|ft|with|prod)\b[^\)\]]*[\)\]]", "", title or "", flags=re.I)
    t = re.sub(r"\s+-\s+(?:from|remaster|\d{4}\b|live|single|radio edit|version).*$", "", t, flags=re.I)
    return t.strip()


def _norm(s: str) -> str:
    return re.sub(r"\W+", "", unicodedata.normalize("NFKC", s or "").lower())


async def _get(session: aiohttp.ClientSession, path: str, params: dict):
    try:
        async with session.get(
            f"{API}/{path}", params=params, headers=UA, timeout=aiohttp.ClientTimeout(total=15)
        ) as r:
            if r.status != 200:
                return None
            return await r.json(content_type=None)
    except Exception as e:
        log.warning("lrclib %s failed: %s", path, e)
        return None


def _usable(d) -> bool:
    return isinstance(d, dict) and bool(d.get("plainLyrics") or d.get("syncedLyrics") or d.get("instrumental"))


async def find_lyrics(session: aiohttp.ClientSession, artist: str, title: str, duration: int = 0):
    a = first_artist(artist)
    titles = list(dict.fromkeys([title, clean_title(title)]))
    if a:
        for t in titles:
            params = {"artist_name": a, "track_name": t}
            if duration:
                params["duration"] = int(duration)
            d = await _get(session, "get", params)
            if _usable(d):
                return d
    searches = [{"track_name": titles[-1], "artist_name": a}] if a else []
    searches.append({"q": f"{a} {titles[-1]}".strip()})
    for params in searches:
        res = await _get(session, "search", params)
        if isinstance(res, list):
            res = [x for x in res if _usable(x)]
            if res:
                if duration:
                    res.sort(key=lambda x: abs((x.get("duration") or 0) - duration))
                return res[0]
    return None


def lyrics_text(d: dict) -> str | None:
    """Plain lyrics (timestamps stripped from synced ones); None for instrumentals."""
    t = d.get("plainLyrics")
    if not t and d.get("syncedLyrics"):
        t = re.sub(r"^\[[^\]]*\]\s?", "", d["syncedLyrics"], flags=re.M)
    return (t or "").strip() or None


def chunk(text: str, limit: int = MSG_LIMIT) -> list[str]:
    out: list[str] = []
    cur = ""
    for line in text.split("\n"):
        while len(line) > limit:  # absurdly long single line
            if cur:
                out.append(cur.rstrip("\n"))
                cur = ""
            out.append(line[:limit])
            line = line[limit:]
        if len(cur) + len(line) + 1 > limit:
            out.append(cur.rstrip("\n"))
            cur = ""
        cur += line + "\n"
    if cur.strip():
        out.append(cur.rstrip("\n"))
    return out


async def search_candidates(query: str, limit: int = 6) -> list[dict]:
    """Songs on LRCLIB matching free text (for the 'search lyrics' menu)."""
    async with aiohttp.ClientSession() as session:
        res = await _get(session, "search", {"q": query})
    out, seen = [], set()
    for x in res if isinstance(res, list) else []:
        if not _usable(x):
            continue
        k = (_norm(x.get("artistName")), _norm(x.get("trackName")))
        if k in seen or not x.get("trackName"):
            continue
        seen.add(k)
        out.append({"artist": x.get("artistName") or "", "title": x["trackName"], "duration": int(x.get("duration") or 0)})
        if len(out) >= limit:
            break
    return out


def fa_pref(uid: int | None) -> bool:
    if uid is None:
        return False
    row = db.execute("SELECT value FROM meta WHERE key=?", (f"lyr_fa:{uid}",)).fetchone()
    return bool(row and row[0] == "1")


def set_fa_pref(uid: int, on: bool) -> None:
    db.execute("INSERT OR REPLACE INTO meta VALUES (?, ?)", (f"lyr_fa:{uid}", "1" if on else "0"))
    db.commit()


_ARABIC = re.compile(r"[\u0600-\u06FF]")
_LETTER = re.compile(r"[^\W\d_]")
_SECTION = re.compile(r"^\s*[\[(].*[\])]\s*$")


def is_persian(text: str) -> bool:
    letters = _LETTER.findall(text)
    return bool(letters) and len(_ARABIC.findall(text)) / len(letters) > 0.5


def translatable(line: str) -> bool:
    return bool(_LETTER.search(line)) and not _SECTION.match(line) and not _ARABIC.search(line)


async def _google(session: aiohttp.ClientSession, text: str, client: str) -> str:
    async with session.get(GT_URL, params={"client": client, "sl": "auto", "tl": "fa", "dt": "t", "q": text},
                           headers={"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/120 Safari/537.36"},
                           timeout=aiohttp.ClientTimeout(total=20)) as r:
        r.raise_for_status()
        d = await r.json(content_type=None)
    out = "".join(seg[0] for seg in d[0] if seg and seg[0])
    if not out:
        raise RuntimeError("empty translation")
    return out


async def _mymemory(session: aiohttp.ClientSession, text: str) -> str:
    """Fallback: MyMemory (free, ~500 chars per request), line by line."""
    res = []
    for line in text.split("\n"):
        if not line.strip():
            res.append("")
            continue
        async with session.get("https://api.mymemory.translated.net/get", params={"q": line[:480], "langpair": "en|fa"},
                               timeout=aiohttp.ClientTimeout(total=20)) as r:
            r.raise_for_status()
            d = await r.json(content_type=None)
        t = (d.get("responseData") or {}).get("translatedText") or ""
        if not t or "MYMEMORY WARNING" in t.upper():
            raise RuntimeError("mymemory refused")
        res.append(t)
    return "\n".join(res)


async def _gt(session: aiohttp.ClientSession, text: str) -> str:
    """Try Google Translate (two client ids), then MyMemory. Raises the last error if all fail."""
    err: Exception | None = None
    for fn in (lambda: _google(session, text, "gtx"), lambda: _google(session, text, "dict-chrome-ex"),
               lambda: _mymemory(session, text)):
        try:
            return await fn()
        except Exception as e:
            err = e
            log.warning("translate provider failed: %s: %s", type(e).__name__, str(e)[:200])
    raise err  # type: ignore[misc]


async def translate_lines(session: aiohttp.ClientSession, lines: list[str]) -> list[str]:
    """Persian translation of each line (same count, same order). Batches lines to keep requests few."""
    out: list[str] = []
    i = 0
    while i < len(lines):
        batch, size = [], 0
        while i < len(lines) and (not batch or size + len(lines[i]) < 900):
            batch.append(lines[i]); size += len(lines[i]) + 1; i += 1
        try:
            res = (await _gt(session, "\n".join(batch))).split("\n")
        except Exception as e:
            log.warning("batch translate failed: %s", e)
            res = []
        if len(res) != len(batch):  # lines got merged/split: do this batch line by line
            sem = asyncio.Semaphore(4)

            async def one(line: str) -> str:
                async with sem:
                    return (await _gt(session, line)).replace("\n", " ")
            res = await asyncio.gather(*(one(x) for x in batch))
        out += [x.strip() for x in res]
    return out


async def with_translation(session: aiohttp.ClientSession, text: str) -> str:
    """Each English line followed by its Persian translation, a blank line between pairs."""
    src = text.splitlines()
    todo = [i for i, ln in enumerate(src) if translatable(ln)]
    fa = await translate_lines(session, [src[i].strip() for i in todo])
    tr = dict(zip(todo, fa))
    out: list[str] = []
    for i, ln in enumerate(src):
        if not ln.strip():
            out.append("")  # stanza break (together with the pair spacing it reads as a bigger gap)
            continue
        out.append(ln)
        if i in tr and tr[i]:
            out.append("\u200f" + tr[i])  # RLM: Persian line aligns to the right
        out.append("")
    return re.sub(r"\n{4,}", "\n\n\n", "\n".join(out)).strip()


def toggle_markup(artist: str, title: str, duration: int, to_fa: bool) -> tuple[InlineKeyboardMarkup, str]:
    if len(PENDING) > 300:
        PENDING.clear()
    tok = secrets.token_hex(3)
    PENDING[tok] = dict(artist=artist, title=title, duration=duration, ids=[], doc=False)
    label = "🌐  + Persian translation" if to_fa else "🔤  English only"
    kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text=label, callback_data=f"lfa:{tok}:{int(to_fa)}")]])
    return kb, tok


async def deliver(bot: Bot, anchor: Message | None, artist: str, title: str, duration: int = 0,
                  dest: int | None = None, fa: bool | None = None, replace: dict | None = None) -> None:
    """Find lyrics and send them. With `dest` (a user id) they go to that private chat and the group
    stays clean; otherwise they are posted as a reply to `anchor` in its topic."""
    if dest is not None or anchor is None:
        chat_id, thread, reply = dest, None, None
    else:
        chat_id = anchor.chat.id
        thread = anchor.message_thread_id if anchor.is_topic_message else None
        reply = ReplyParameters(message_id=anchor.message_id, allow_sending_without_reply=True)

    if fa is None:
        fa = fa_pref(dest)

    async def say(text: str, as_reply: bool = True, markup=None) -> Message:
        return await tg_call(
            lambda: bot.send_message(
                chat_id, text, message_thread_id=thread, reply_parameters=reply if as_reply else None,
                reply_markup=markup,
            )
        )

    shown_artist, shown_title = first_artist(artist), clean_title(title) or title
    head = f"🎵 {shown_artist} — {shown_title}".strip(" —")
    key = _norm(shown_artist) + "|" + _norm(shown_title)

    row = db.execute("SELECT text FROM lyrics_cache WHERE key=?", (key,)).fetchone()
    text = row[0] if row else None
    if text is None:
        async with aiohttp.ClientSession() as session:
            d = await find_lyrics(session, artist, title, duration)
        if d is None:
            await say(f"❌ No lyrics found for {head[2:]}.\nTry: /lyrics Artist - Title")
            return
        text = lyrics_text(d)
        if text is None:
            await say(f"🎼 {head[2:]} is instrumental.")
            return
        db.execute("INSERT OR REPLACE INTO lyrics_cache VALUES (?, ?)", (key, text))
        db.commit()

    body, note, shown_fa = text, "", False
    if fa:
        if is_persian(text):
            note = "\n(already Persian)"
        else:
            key_fa = key
            cached = db.execute("SELECT text FROM lyrics_fa WHERE key=?", (key_fa,)).fetchone()
            try:
                if cached:
                    body = cached[0]
                else:
                    async with aiohttp.ClientSession() as session:
                        body = await with_translation(session, text)
                    db.execute("INSERT OR REPLACE INTO lyrics_fa VALUES (?, ?)", (key_fa, body))
                    db.commit()
                shown_fa = True
            except Exception as e:
                log.warning("lyrics translation failed: %s", e)
                body, note = text, "\n⚠️ Translation is unavailable right now, here are the original lyrics."
    head_full = head + (" · 🌐 EN + فارسی" if shown_fa else "") + note
    markup, tok = (None, None) if is_persian(text) else toggle_markup(artist, title, duration, not shown_fa)
    old_ids: list[int] = list(replace["ids"]) if replace else []
    old_doc = bool(replace and replace["doc"])

    async def drop(ids: list[int]) -> None:
        for mid in ids:
            try:
                await tg_call(lambda: bot.delete_message(chat_id, mid))
            except Exception as e:
                log.debug("could not delete old lyrics message: %s", e)

    new_ids: list[int] = []
    is_doc = False
    parts = chunk(f"{head_full}\n\n{body}")
    if len(parts) > MAX_MESSAGES:
        is_doc = True
        await drop(old_ids)  # a file cannot replace text messages
        doc = BufferedInputFile(f"{head_full}\n\n{body}".encode("utf-8"), f"{shown_artist} - {shown_title}.txt")
        m = await tg_call(
            lambda: bot.send_document(
                chat_id, doc, message_thread_id=thread, reply_parameters=reply, caption=head, reply_markup=markup
            )
        )
        new_ids = [m.message_id] if m is not None else []
    else:
        if old_doc:
            await drop(old_ids)
            old_ids = []
        for i, part in enumerate(parts):
            mk = markup if i == len(parts) - 1 else None
            if i < len(old_ids):  # edit the message that is already there instead of sending a new one
                try:
                    await tg_call(lambda: bot.edit_message_text(part, chat_id=chat_id, message_id=old_ids[i], reply_markup=mk))
                    new_ids.append(old_ids[i])
                    continue
                except TelegramBadRequest as e:
                    if "not modified" in str(e).lower():
                        new_ids.append(old_ids[i])
                        continue
                    log.warning("lyrics edit failed (%s), sending a new message", e)
                    await drop([old_ids[i]])
            m = await say(part, as_reply=(i == 0), markup=mk)
            if m is not None:
                new_ids.append(m.message_id)
        await drop(old_ids[len(parts):])  # the new text is shorter: remove leftover parts
    if tok:
        PENDING[tok]["ids"], PENDING[tok]["doc"] = new_ids, is_doc
