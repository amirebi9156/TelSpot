"""Web player: the bot serves the player UI (player/renderer) and a small JSON API over its own database.
Login: /player in a private chat gives a one-time link; it sets a cookie. Nobody can read a group that is not theirs.
Songs are fetched from Telegram with the bot's own token (Bot API limit: files up to 20 MB) and cached on disk."""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import re
import secrets
import time
from pathlib import Path
from urllib.parse import quote

import aiohttp
from aiohttp import web
from aiogram import Bot, F, Router
from aiogram.filters import Command, CommandObject
from aiogram.types import InlineKeyboardButton as B, InlineKeyboardMarkup as KB, Message

import access
from aiogram.exceptions import TelegramBadRequest
import collections_  # creates the colls tables
import favorites
import feed
import lyrics as lyr_mod
import music
from core import (CHAT_ID, DB_PATH, FAV_TOPIC_NAME, PICKS_TOPIC_NAME, RELEASES_TOPIC_NAME, STORAGE_CHAT_ID, _env, db, is_owner,
                  scope_where, sk, tg_call, user_ws, ws_ids, ws_title, can_manage)

log = logging.getLogger("telspot.player")
router = Router()
PLAYER_PORT = int(_env("PLAYER_PORT", "0") or 0)           # 0 = web player off
PLAYER_HOST = _env("PLAYER_HOST", "0.0.0.0")
PLAYER_URL = _env("PLAYER_URL", "").rstrip("/")             # public address, e.g. https://music.example.com or http://1.2.3.4:8088
LOGIN_TTL, SESSION_TTL = 600, 30 * 86400
MAX_CACHE = 1_500_000_000
RENDERER = Path(__file__).resolve().parent / "player" / "renderer"
CACHE = Path(DB_PATH).resolve().parent / "player_cache"
(CACHE / "audio").mkdir(parents=True, exist_ok=True)
(CACHE / "covers").mkdir(parents=True, exist_ok=True)
EXT = {"audio/mpeg": "mp3", "audio/mp4": "m4a", "audio/x-m4a": "m4a", "audio/ogg": "ogg", "audio/flac": "flac", "audio/x-wav": "wav"}

db.execute("CREATE TABLE IF NOT EXISTS player_tokens (token TEXT PRIMARY KEY, uid INTEGER, kind TEXT, exp INTEGER)")
db.execute("CREATE TABLE IF NOT EXISTS player_dead (chat_id INTEGER, msg_id INTEGER, PRIMARY KEY (chat_id, msg_id))")  # songs deleted from the group
db.execute("CREATE TABLE IF NOT EXISTS player_files (chat_id INTEGER, msg_id INTEGER, file_id TEXT, mime TEXT, PRIMARY KEY (chat_id, msg_id))")
db.commit()


# ------------------------------------------------------------------ login
def make_token(uid: int, kind: str, ttl: int) -> str:
    tok = secrets.token_urlsafe(32)
    db.execute("DELETE FROM player_tokens WHERE exp<?", (int(time.time()),))
    db.execute("INSERT INTO player_tokens VALUES (?,?,?,?)", (tok, uid, kind, int(time.time()) + ttl))
    db.commit()
    return tok


def token_uid(tok: str | None, kind: str) -> int | None:
    if not tok:
        return None
    r = db.execute("SELECT uid FROM player_tokens WHERE token=? AND kind=? AND exp>?", (tok, kind, int(time.time()))).fetchone()
    return r[0] if r else None


@router.message(F.chat.type == "private", Command("player"))
async def cmd_player(m: Message, command: CommandObject) -> None:
    uid = m.from_user.id
    if not PLAYER_PORT or not PLAYER_URL:
        return await m.answer("The web player is not switched on. The owner sets PLAYER_PORT and PLAYER_URL in .env.")
    if (command.args or "").strip() == "logout":
        db.execute("DELETE FROM player_tokens WHERE uid=?", (uid,))
        db.commit()
        return await m.answer("✅ Signed out of the player on every device.")
    if not user_ws(uid):
        return await m.answer("Connect a group first (Add playlist / My groups). The player shows the songs of your groups.")
    link = f"{PLAYER_URL}/login?t={make_token(uid, 'login', LOGIN_TTL)}"
    await m.answer("🎧 <b>Player</b>\nOpen this link on your computer or phone. It works once and expires in 10 minutes; "
                   "then the browser stays signed in for 30 days. <code>/player logout</code> signs out everywhere.",
                   parse_mode="HTML", reply_markup=KB(inline_keyboard=[[B(text="▶️  Open the player", url=link)]]))


def pending_scan() -> list[tuple[int, int]]:
    """Messages whose file id or name we don't know yet."""
    out = []
    for chat in ws_ids():
        for t in topics_of(chat):
            for m, k in rows_of(chat, t["id"]):
                if db.execute("SELECT 1 FROM player_files WHERE chat_id=? AND msg_id=?", (chat, m)).fetchone() and meta_of(k)[1]:
                    continue
                out.append((chat, m))
    return list(dict.fromkeys(out))


@router.message(F.chat.type == "private", Command("playerscan"))
async def cmd_scan(m: Message, bot: Bot) -> None:
    """Step 1 (always): hide songs that were deleted from the group. Step 2 (needs STORAGE_CHAT_ID): read names and files."""
    if not is_owner(m.from_user.id):
        return
    todo = pending_scan()
    if not todo:
        return await m.answer("✅ Nothing to scan: every song already has its name and file.")
    st = await m.answer(f"🔎 Checking {len(todo)} songs…")
    from ui import msg_alive
    done = bad = hidden = 0
    seen: set = set()
    queue = list(todo)
    i = 0
    while queue:
        chat, msg = queue.pop(0)
        if (chat, msg) in seen:
            continue
        seen.add((chat, msg))
        i += 1
        if not await msg_alive(bot, chat, msg):
            db.execute("INSERT OR IGNORE INTO player_dead VALUES (?,?)", (chat, msg))
            db.commit()
            hidden += 1
        elif STORAGE_CHAT_ID:
            try:
                await file_id_for(bot, chat, msg, m.from_user.id)
                done += 1
            except Exception:
                bad += 1
        await asyncio.sleep(0.3)
        if not queue:  # songs whose recorded message was gone may have a second copy: check those too
            queue = [x for x in pending_scan() if x not in seen]
        if i % 25 == 0:
            try:
                await st.edit_text(f"🔎 Checking… {i}")
            except Exception:
                pass
    tail = "" if STORAGE_CHAT_ID else "\nTo also read names/files of the rest, set STORAGE_CHAT_ID (a private channel where the bot is admin) and send /playerscan again."
    await st.edit_text(f"✅ Done: {hidden} songs deleted from the group are now hidden, {done} songs ready, {bad} skipped.{tail}")


def current_uid(req: web.Request) -> int | None:
    return token_uid(req.cookies.get("tsp"), "session")


def groups_of(uid: int) -> list[int]:
    return [c for c in user_ws(uid) if c in ws_ids()]


def need_group(req: web.Request, uid: int) -> int:
    try:
        chat = int(req.query.get("chat", ""))
    except ValueError:
        raise web.HTTPBadRequest()
    if chat not in groups_of(uid):
        raise web.HTTPForbidden()
    return chat


# ------------------------------------------------------------------ catalog
def unscope(chat: int, k: str) -> str:
    return k.split("|", 1)[1] if chat != CHAT_ID and "|" in k else k


def meta_of(key: str) -> tuple[str, str, int]:
    r = db.execute("SELECT artist, title, duration FROM audio_meta WHERE key=?", (key,)).fetchone()
    if r and r[1]:
        return (r[0] or "", r[1] or "", r[2] or 0)
    for tbl in ("picks", "releases"):
        r2 = db.execute(f"SELECT artist, title FROM {tbl} WHERE key=? OR key LIKE ?", (key, "%|" + key)).fetchone()
        if r2 and r2[1]:
            return (r2[0] or "", r2[1] or "", 0)
    return ("", "", 0)


def topics_of(chat: int) -> list[dict]:
    out = []
    cond, args = scope_where(chat, "playlist_id")
    for pid, name in db.execute(f"SELECT playlist_id, name FROM playlists WHERE {cond} ORDER BY rowid", args):
        if db.execute("SELECT 1 FROM tracks WHERE playlist_id=? LIMIT 1", (pid,)).fetchone():
            out.append({"id": "p:" + pid, "title": name or pid, "emoji": "🎧"})
    for emoji, name in db.execute("SELECT emoji, name FROM colls WHERE chat_id=? ORDER BY rowid", (chat,)):
        out.append({"id": "c:" + emoji, "title": name or emoji, "emoji": emoji})
    if feed.count():
        out.append({"id": "feed", "title": "Feed", "emoji": "📥"})
    cond, args = scope_where(chat, "key")
    if db.execute(f"SELECT 1 FROM favs WHERE {cond} LIMIT 1", args).fetchone():
        out.append({"id": "fav", "title": FAV_TOPIC_NAME.split(" ", 1)[-1], "emoji": "❤️"})
    if db.execute(f"SELECT 1 FROM picks WHERE {cond} LIMIT 1", args).fetchone():
        out.append({"id": "picks", "title": PICKS_TOPIC_NAME.split(" ", 1)[-1], "emoji": "🎧"})
    if db.execute(f"SELECT 1 FROM releases WHERE {cond} LIMIT 1", args).fetchone():
        out.append({"id": "rel", "title": RELEASES_TOPIC_NAME.split(" ", 1)[-1], "emoji": "🆕"})
    return out


def first_msg(chat: int, key: str) -> int | None:
    r = db.execute("SELECT MIN(msg_id) FROM audios WHERE chat_id=? AND key=?", (chat, key)).fetchone()
    return r[0] if r and r[0] else None


def rows_of(chat: int, topic: str) -> list[tuple[int, str]]:
    """(message id, unscoped song key) of every song in a topic, newest first."""
    rows: list[tuple[int, str]] = []
    if topic == "feed":
        return feed.rows()
    cond, args = scope_where(chat, "playlist_id")
    if topic.startswith("p:"):
        pid = topic[2:]
        if not db.execute(f"SELECT 1 FROM playlists WHERE playlist_id=? AND {cond}", (pid, *args)).fetchone():
            return []
        dead = {m for (m,) in db.execute("SELECT msg_id FROM player_dead WHERE chat_id=?", (chat,))}
        for t, m in db.execute("SELECT track_id, message_id FROM tracks WHERE playlist_id=?", (pid,)):
            if not m or m in dead:  # the recorded message is gone: the song may still sit in the topic under another message
                alt = [a for (a,) in db.execute("SELECT msg_id FROM audios WHERE chat_id=? AND key=? ORDER BY msg_id DESC", (chat, "sp:" + t)) if a not in dead]
                m = alt[0] if alt else 0
            if m:
                rows.append((m, "sp:" + t))
    elif topic.startswith("c:"):
        for src, copy in db.execute("SELECT src_msg, copy_msg FROM coll_items WHERE chat_id=? AND emoji=?", (chat, topic[2:])):
            k = favorites.song_key(chat, src)
            if k and copy:
                rows.append((copy, k))
    elif topic == "fav":
        c2, a2 = scope_where(chat, "key")
        rows = [(m, unscope(chat, k)) for k, m in db.execute(f"SELECT key, fav_msg FROM favs WHERE {c2}", a2) if m]
    elif topic in ("picks", "rel"):
        c2, a2 = scope_where(chat, "key")
        for (k,) in db.execute(f"SELECT key FROM {'picks' if topic == 'picks' else 'releases'} WHERE {c2}", a2):
            k = unscope(chat, k)
            m = first_msg(chat, k)
            if m:
                rows.append((m, k))
    dead = {m for (m,) in db.execute("SELECT msg_id FROM player_dead WHERE chat_id=?", (chat,))}
    rows = [r for r in rows if r[0] not in dead]
    rows.sort(key=lambda r: -r[0])
    return rows


def key_of_msg(chat: int, msg: int) -> str | None:
    if msg < 0:
        return feed.key(-msg) if feed.exists(-msg) else None
    r = db.execute("SELECT key FROM audios WHERE chat_id=? AND msg_id=?", (chat, msg)).fetchone()
    if r:
        return r[0]
    cond, args = scope_where(chat, "playlist_id")
    r = db.execute(f"SELECT track_id FROM tracks WHERE message_id=? AND {cond}", (msg, *args)).fetchone()
    if r:
        return "sp:" + r[0]
    r = db.execute("SELECT src_msg FROM coll_items WHERE chat_id=? AND copy_msg=?", (chat, msg)).fetchone()
    return favorites.song_key(chat, r[0]) if r else None



# ------------------------------------------------------------------ hearts and collections (same effect as reacting in Telegram)
def fav_set(chat: int) -> set[str]:
    c2, a2 = scope_where(chat, "key")
    return {unscope(chat, k) for (k,) in db.execute(f"SELECT key FROM favs WHERE {c2}", a2)}


def coll_map(chat: int) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for emoji, src in db.execute("SELECT emoji, src_msg FROM coll_items WHERE chat_id=?", (chat,)):
        k = favorites.song_key(chat, src)
        if k:
            out.setdefault(k, []).append(emoji)
    return out


async def perms(bot: Bot, chat: int, uid: int) -> dict:
    fav = access.verified(uid) and (chat != CHAT_ID or is_owner(uid))
    coll = bool(collections_.listing(chat)) and await can_manage(bot, chat, uid)
    return {"fav": bool(fav), "coll": bool(coll),
            "colls": [{"emoji": c["emoji"], "name": c["name"]} for c in collections_.listing(chat)] if coll else []}


async def unfav(bot: Bot, chat: int, key: str) -> None:
    fk = sk(chat, key)
    row = db.execute("SELECT fav_msg FROM favs WHERE key=?", (fk,)).fetchone()
    if not row:
        return
    db.execute("DELETE FROM favs WHERE key=?", (fk,))
    db.commit()
    try:
        await tg_call(lambda: bot.delete_message(chat, row[0]))
    except Exception as e:
        log.warning("could not delete favorite copy: %s", e)


# ------------------------------------------------------------------ files
_locks: dict[str, asyncio.Lock] = {}
COVER_SLOTS = asyncio.Semaphore(3)  # at most 3 Deezer lookups at once


def learn_meta(key: str | None, a) -> None:
    """Remember artist/title/duration read from an audio message (so the list shows real names)."""
    if key and (a.title or a.file_name) and not meta_of(key)[1]:
        title = a.title or (a.file_name or "").rsplit(".", 1)[0]
        db.execute("INSERT OR REPLACE INTO audio_meta VALUES (?,?,?,?)", (key, a.performer or "", title, int(a.duration or 0)))
        db.commit()


async def file_id_for(bot: Bot, chat: int, msg: int, uid: int) -> tuple[str, str]:
    if msg < 0:
        r = feed.file_of(-msg)
        if not r:
            raise web.HTTPNotFound(text="Unknown song")
        return r
    r = db.execute("SELECT file_id, mime FROM player_files WHERE chat_id=? AND msg_id=?", (chat, msg)).fetchone()
    if r:
        return r[0], r[1] or ""
    key = key_of_msg(chat, msg)
    fid = None
    if key:
        r = db.execute("SELECT file_id FROM files WHERE track_id=?", (key[3:] if key.startswith("sp:") else key,)).fetchone()
        fid = r[0] if r else None
    if not fid:  # last resort: forward the message to read its file id, then remove the forwarded copy
        target = STORAGE_CHAT_ID or uid
        try:
            fw = await bot.forward_message(target, chat, msg, disable_notification=True)
        except TelegramBadRequest as e:
            if "not found" in str(e).lower():  # somebody deleted that song from the group: hide it from now on
                db.execute("INSERT OR IGNORE INTO player_dead VALUES (?,?)", (chat, msg))
                db.commit()
                raise web.HTTPGone(text="This song was deleted from the group")
            raise
        try:
            await bot.delete_message(target, fw.message_id)
        except Exception:
            pass
        if not fw.audio:
            raise web.HTTPNotFound()
        fid = fw.audio.file_id
        learn_meta(key, fw.audio)
    db.execute("INSERT OR REPLACE INTO player_files VALUES (?,?,?,?)", (chat, msg, fid, ""))
    db.commit()
    return fid, ""


def trim_cache() -> None:
    files = [(p, p.stat()) for p in (CACHE / "audio").glob("*") if not p.name.endswith(".part")]
    total = sum(s.st_size for _, s in files)
    for p, s in sorted(files, key=lambda x: x[1].st_atime):
        if total <= MAX_CACHE:
            break
        try:
            p.unlink()
            total -= s.st_size
        except OSError:
            pass


async def audio_path(bot: Bot, chat: int, msg: int, uid: int) -> Path:
    fid, _ = await file_id_for(bot, chat, msg, uid)
    base = hashlib.sha1(fid.encode()).hexdigest()[:20]
    for p in (CACHE / "audio").glob(base + ".*"):
        if not p.name.endswith(".part"):
            p.touch()
            return p
    lock = _locks.setdefault(base, asyncio.Lock())
    async with lock:
        for p in (CACHE / "audio").glob(base + ".*"):
            if not p.name.endswith(".part"):
                return p
        f = await bot.get_file(fid)
        if f.file_size and f.file_size > 20 * 1024 * 1024:
            raise web.HTTPRequestEntityTooLarge(max_size=20 * 1024 * 1024, actual_size=f.file_size, text="Telegram bots can only serve files up to 20 MB")
        name = (f.file_path or "").rsplit("/", 1)[-1]
        ext = name.rsplit(".", 1)[-1].lower() if "." in name else "mp3"
        if not ext.isalnum() or len(ext) > 5:
            ext = "mp3"
        dest = CACHE / "audio" / f"{base}.{ext}"
        part = dest.parent / (dest.name + ".part")
        await bot.download_file(f.file_path, destination=part)
        part.rename(dest)
        trim_cache()
        return dest


def _clean(t: str) -> str:
    t = re.sub(r"[\(\[][^\)\]]*(feat|ft\.|official|video|audio|lyric|remaster|version|prod)[^\)\]]*[\)\]]", " ", t, flags=re.I)
    t = re.sub(r"\b(official|music video|lyrics?|audio|video|hd|4k)\b", " ", t, flags=re.I)
    return re.sub(r"\s+", " ", re.sub(r"[\"“”!]", " ", t.split(" - ")[0] if t.count(" - ") == 1 and len(t.split(" - ")[0]) > 3 else t)).strip()


async def _image(url: str) -> bytes | None:
    try:
        async with aiohttp.ClientSession() as s, s.get(url, timeout=aiohttp.ClientTimeout(total=15), headers=music.HEADERS) as r:
            data = await r.read()
        return data if r.status == 200 and len(data) > 1500 else None  # tiny image = a blank placeholder
    except Exception as e:
        log.debug("cover fetch failed: %s", e)
        return None


async def _find_cover(key: str, artist: str, title: str) -> bytes | None:
    """Several sources in turn: Spotify (for Spotify songs), Deezer exact, Deezer loose, iTunes."""
    if key.startswith("sp:") and re.fullmatch(r"[A-Za-z0-9]{22}", key[3:]):
        try:
            async with aiohttp.ClientSession() as s, s.get("https://open.spotify.com/oembed", params={"url": f"spotify:track:{key[3:]}"},
                                                         timeout=aiohttp.ClientTimeout(total=12), headers=music.HEADERS) as r:
                u = (await r.json(content_type=None)).get("thumbnail_url") if r.status == 200 else None
            if u and (img := await _image(u)):
                return img
        except Exception:
            pass
    ct, ca = _clean(title), _clean(artist)
    for q in ([f'artist:"{artist}" track:"{title}"'] if artist else []) + [f"{ca} {ct}".strip(), ct]:
        d = await music._get("/search", {"q": q, "limit": 3})
        for it in (d or {}).get("data", []):
            al = it.get("album") or {}
            u = al.get("cover_big") or al.get("cover_medium") or al.get("cover")
            if u and (img := await _image(u)):
                return img
    try:
        async with aiohttp.ClientSession() as s, s.get("https://itunes.apple.com/search", params={"term": f"{ca} {ct}".strip(), "entity": "song", "limit": 1},
                                                     timeout=aiohttp.ClientTimeout(total=12)) as r:
            res = (await r.json(content_type=None)).get("results") if r.status == 200 else None
        if res and res[0].get("artworkUrl100"):
            return await _image(res[0]["artworkUrl100"].replace("100x100bb", "400x400bb"))
    except Exception:
        pass
    return None


MISS_TTL = 6 * 3600


async def cover_path(chat: int, msg: int) -> Path | None:
    key = key_of_msg(chat, msg)
    if not key:
        return None
    artist, title, _ = meta_of(key)
    if not title:
        return None
    p = CACHE / "covers" / (hashlib.sha1(f"{artist}|{title}".lower().encode()).hexdigest()[:20] + ".jpg")
    if p.exists():
        if p.stat().st_size:
            return p
        if time.time() - p.stat().st_mtime < MISS_TTL:
            return None  # looked for recently, nothing found
    data = await _find_cover(key, artist, title)
    p.write_bytes(data or b"")
    return p if data else None


_LRC = re.compile(r"\[(\d+):(\d+(?:\.\d+)?)\]")


def parse_lrc(text: str) -> list[dict]:
    out = []
    for line in (text or "").splitlines():
        stamps = _LRC.findall(line)
        body = _LRC.sub("", line).strip()
        for mm, ss in stamps:
            out.append({"t": round(int(mm) * 60 + float(ss), 2), "x": body})
    out.sort(key=lambda d: d["t"])
    return out


async def lyrics_for(chat: int, msg: int) -> dict:
    key = key_of_msg(chat, msg)
    artist, title, dur = meta_of(key) if key else ("", "", 0)
    if not title:
        return {"none": True}
    p = CACHE / "lyrics" / (hashlib.sha1(f"{artist}|{title}".lower().encode()).hexdigest()[:20] + ".json")
    if p.exists():
        try:
            d = json.loads(p.read_text("utf-8"))
            if d.get("lines") or d.get("plain") or d.get("instrumental") or time.time() - p.stat().st_mtime < MISS_TTL:
                return d
        except Exception:
            pass
    async with aiohttp.ClientSession() as s:
        raw = await lyr_mod.find_lyrics(s, artist, title, dur)
    d: dict = {"none": True}
    if raw:
        lines = parse_lrc(raw.get("syncedLyrics") or "")
        d = {"lines": lines, "plain": raw.get("plainLyrics") or "", "instrumental": bool(raw.get("instrumental")) and not lines}
        if not (lines or d["plain"] or d["instrumental"]):
            d = {"none": True}
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(d, ensure_ascii=False), "utf-8")
    return d


# ------------------------------------------------------------------ http
def build_app(bot: Bot) -> web.Application:
    @web.middleware
    async def secure(req: web.Request, handler):
        resp = await handler(req)
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["Referrer-Policy"] = "no-referrer"
        resp.headers.setdefault("Cache-Control", "no-store")
        return resp

    async def index(req):
        html = (RENDERER / "index.html").read_text(encoding="utf-8")
        html = html.replace('<script src="app.js"></script>', '<script src="web-api.js"></script>\n<script src="app.js"></script>')
        return web.Response(text=html, content_type="text/html")

    async def login(req):
        uid = token_uid(req.query.get("t"), "login")
        if not uid:
            return web.Response(status=403, text="This link expired. Send /player to the bot again.", content_type="text/plain")
        db.execute("DELETE FROM player_tokens WHERE token=?", (req.query["t"],))
        db.commit()
        resp = web.HTTPFound("/")
        resp.set_cookie("tsp", make_token(uid, "session", SESSION_TTL), max_age=SESSION_TTL, httponly=True, samesite="Lax",
                        secure=PLAYER_URL.startswith("https://"), path="/")
        return resp

    async def state(req):
        uid = current_uid(req)
        me = ""
        if uid:
            r = db.execute("SELECT username, name FROM users WHERE uid=?", (uid,)).fetchone()
            me = ("@" + r[0]) if r and r[0] else (r[1] if r else str(uid))
        return web.json_response({"web": True, "hasKeys": True, "loggedIn": bool(uid), "me": me})

    def auth(req) -> int:
        uid = current_uid(req)
        if not uid:
            raise web.HTTPUnauthorized()
        return uid

    async def groups(req):
        uid = auth(req)
        return web.json_response([{"id": str(c), "title": ws_title(c), "forum": True} for c in groups_of(uid)])

    async def topics(req):
        return web.json_response(topics_of(need_group(req, auth(req))))

    async def tracks(req):
        chat = need_group(req, auth(req))
        off = int(req.query.get("offsetId") or 0)
        lim = min(int(req.query.get("limit") or 100), 200)
        out = []
        c2, a2 = scope_where(chat, "key")
        favs = {k for (k,) in db.execute(f"SELECT key FROM favs WHERE {c2}", a2)}  # stored (scoped) keys
        cmap = coll_map(chat)
        for m, k in rows_of(chat, req.query.get("topic", "")):
            if off and ((m <= off) if m < 0 else (m >= off)):
                continue
            artist, title, dur = meta_of(k)
            out.append({"id": m, "title": title, "artist": artist, "duration": dur, "fav": sk(chat, (favorites.song_key(chat, m, loose=True) if m > 0 else None) or k) in favs,
                        "colls": cmap.get((favorites.song_key(chat, m) if m > 0 else None) or k, [])})
            if len(out) >= lim:
                break
        return web.json_response(out)

    async def colls(req):
        uid = auth(req)
        chat = need_group(req, uid)
        return web.json_response(await perms(bot, chat, uid))

    async def react(req):
        uid = auth(req)
        origin = req.headers.get("Origin")
        if origin and origin.split("://", 1)[-1] != req.host:
            raise web.HTTPForbidden()  # only our own page may change things
        try:
            d = await req.json()
            chat, msg, kind, on = int(d["chat"]), int(d["id"]), str(d["kind"]), bool(d["on"])
        except Exception:
            raise web.HTTPBadRequest()
        if chat not in groups_of(uid):
            raise web.HTTPForbidden()
        if msg < 0:
            raise web.HTTPConflict(text="Hearts for Feed songs are coming soon.")
        key = key_of_msg(chat, msg)
        if not key:
            raise web.HTTPNotFound(text="Unknown song")
        p = await perms(bot, chat, uid)
        if kind == "fav":
            if not p["fav"]:
                raise web.HTTPForbidden(text="You cannot change Favorites in this group")
            fk = sk(chat, favorites.song_key(chat, msg, loose=True) or key)
            if on:
                ok = await favorites.add(bot, chat, msg, uid)
                log.info("player favorite %s/%s -> %s %s", chat, msg, ok, favorites.last_error)
            else:
                await unfav(bot, chat, key)
            now = bool(db.execute("SELECT 1 FROM favs WHERE key=?", (fk,)).fetchone())
            if on and not now:
                raise web.HTTPConflict(text=favorites.last_error or "Could not add to Favorites")
            return web.json_response({"on": now})
        emoji = collections_.norm(str(d.get("emoji", "")))
        coll = collections_.bound(chat, emoji) if p["coll"] else None
        if not coll:
            raise web.HTTPForbidden(text="You cannot change this collection")
        if on:
            ok = await collections_.add_item(bot, chat, coll, msg, uid)
            if not ok and coll["emoji"] not in coll_map(chat).get(key, []):
                raise web.HTTPConflict(text="Could not add to this collection (Telegram refused to copy the song)")
        else:
            for (src,) in db.execute("SELECT src_msg FROM coll_items WHERE chat_id=? AND emoji=?", (chat, coll["emoji"])).fetchall():
                if favorites.song_key(chat, src) == key:
                    await collections_.remove_item(bot, chat, coll, src)
        return web.json_response({"on": coll["emoji"] in coll_map(chat).get(key, [])})

    async def audio(req):
        uid = auth(req)
        chat = need_group(req, uid)
        msg = int(req.query.get("id", "0"))
        try:
            path = await audio_path(bot, chat, msg, uid)
        except web.HTTPException:
            raise
        except Exception as e:  # tell the player why (shown as a message), and keep it in the log
            log.warning("player audio %s/%s failed: %s", chat, msg, e)
            raise web.HTTPBadGateway(text=f"Telegram refused: {str(e)[:150]}")
        return web.FileResponse(path, headers={"Cache-Control": "private, max-age=86400"})

    async def cover(req):
        chat = need_group(req, auth(req))
        try:
            async with COVER_SLOTS:
                p = await asyncio.wait_for(cover_path(chat, int(req.query.get("id", "0"))), 20)
        except Exception as e:
            log.info("player cover failed: %s", e)
            p = None
        if not p:
            raise web.HTTPNotFound()
        return web.FileResponse(p, headers={"Cache-Control": "private, max-age=604800"})

    async def lyrics_api(req):
        chat = need_group(req, auth(req))
        try:
            d = await asyncio.wait_for(lyrics_for(chat, int(req.query.get("id", "0"))), 20)
        except Exception as e:
            log.info("player lyrics failed: %s", e)
            d = {"none": True, "error": True}
        return web.json_response(d, headers={"Cache-Control": "private, max-age=3600"})

    async def logout(req):
        uid = current_uid(req)
        if uid:
            db.execute("DELETE FROM player_tokens WHERE token=?", (req.cookies.get("tsp"),))
            db.commit()
        return web.json_response({})

    app = web.Application(middlewares=[secure])
    app.add_routes([web.get("/", index), web.get("/login", login), web.get("/api/state", state), web.get("/api/groups", groups),
                    web.get("/api/topics", topics), web.get("/api/tracks", tracks), web.get("/api/audio", audio),
                    web.get("/api/cover", cover), web.get("/api/lyrics", lyrics_api), web.get("/api/colls", colls), web.post("/api/react", react),
                    web.post("/api/logout", logout)])
    app.router.add_static("/", RENDERER, show_index=False)
    return app


async def serve(bot: Bot) -> None:
    if not PLAYER_PORT:
        return
    runner = web.AppRunner(build_app(bot))
    await runner.setup()
    await web.TCPSite(runner, PLAYER_HOST, PLAYER_PORT).start()
    log.info("web player on %s:%s (%s)", PLAYER_HOST, PLAYER_PORT, PLAYER_URL or "PLAYER_URL not set")
    await asyncio.Event().wait()
