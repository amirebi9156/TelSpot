"""Feed: songs that come from outside the playlists (forwarded to the bot, later read from groups/channels).
Every item is shown in the player as the "Feed" topic. In the player an item's message id is -feed.id, so it can
never clash with a real Telegram message id."""
from __future__ import annotations

import os
import time

from aiogram.types import Message

from core import db

db.execute("""CREATE TABLE IF NOT EXISTS feed (
    id INTEGER PRIMARY KEY AUTOINCREMENT, uniq TEXT UNIQUE, file_id TEXT, mime TEXT, size INTEGER,
    artist TEXT, title TEXT, duration INTEGER, src TEXT, added INTEGER, uid INTEGER)""")
db.commit()


def key(fid: int) -> str:
    return f"fd:{fid}"


def exists(fid: int) -> bool:
    return bool(db.execute("SELECT 1 FROM feed WHERE id=?", (fid,)).fetchone())


def file_of(fid: int) -> tuple[str, str] | None:
    r = db.execute("SELECT file_id, mime FROM feed WHERE id=?", (fid,)).fetchone()
    return (r[0], r[1] or "") if r else None


def count() -> int:
    return db.execute("SELECT COUNT(*) FROM feed").fetchone()[0]


def rows(limit: int = 500) -> list[tuple[int, str]]:
    """(player message id, song key), newest first."""
    return [(-i, key(i)) for (i,) in db.execute("SELECT id FROM feed ORDER BY id DESC LIMIT ?", (limit,))]


def add_item(uniq: str, file_id: str, mime: str, size: int, artist: str, title: str, duration: int, src: str, uid: int) -> tuple[int, bool]:
    """Insert one song; returns (feed id, True if it was new)."""
    r = db.execute("SELECT id FROM feed WHERE uniq=?", (uniq,)).fetchone()
    if r:
        return r[0], False
    cur = db.execute("INSERT INTO feed (uniq, file_id, mime, size, artist, title, duration, src, added, uid) VALUES (?,?,?,?,?,?,?,?,?,?)",
                     (uniq, file_id, mime, size, artist, title, duration, src, int(time.time()), uid))
    fid = cur.lastrowid
    db.execute("INSERT OR REPLACE INTO audio_meta VALUES (?,?,?,?)", (key(fid), artist, title, duration))
    db.commit()
    return fid, True


def add_message(m: Message, uid: int) -> tuple[int, bool] | None:
    """Add the audio carried by a message (audio, or an audio file sent as a document)."""
    f = m.audio or m.document
    if not f:
        return None
    a = m.audio
    name = os.path.splitext(f.file_name or "")[0]
    title = (a.title if a and a.title else "") or name or "Untitled"
    artist = (a.performer if a and a.performer else "")
    if not artist and " - " in title:
        artist, title = [x.strip() for x in title.split(" - ", 1)]
    origin = getattr(m, "forward_origin", None)
    src = ""
    chat = getattr(origin, "chat", None)
    if chat is not None:
        src = getattr(chat, "title", "") or getattr(chat, "username", "") or ""
    return add_item(f.file_unique_id, f.file_id, getattr(f, "mime_type", "") or "", getattr(f, "file_size", 0) or 0,
                    artist, title, int(getattr(f, "duration", 0) or 0), src, uid)
