"""Playlists with more than 100 songs: Spotify's public page only shows the first 100. Export the playlist
to CSV (exportify.net, TuneMyMusic, ...) and send the file to the bot: every row becomes a song.
Accepts CSV with a header (Track Name / Artist Name(s) / Duration (ms) ...), or a plain text file with one
"Artist - Title" per line."""
from __future__ import annotations

import csv
import hashlib
import io
import re

MAX_BYTES = 2_000_000
TITLE_COLS = ("track name", "track", "title", "song", "song name", "name", "track title")
ARTIST_COLS = ("artist name(s)", "artist names", "artist name", "artists", "artist", "performer", "singer")
DURATION_COLS = ("duration (ms)", "duration_ms", "duration ms", "duration (s)", "duration", "length")


def decode(raw: bytes) -> str:
    for enc in ("utf-8-sig", "utf-16", "cp1256", "latin-1"):
        try:
            return raw.decode(enc)
        except (UnicodeDecodeError, UnicodeError):
            continue
    return raw.decode("utf-8", "ignore")


def _find(header: list[str], names: tuple[str, ...]) -> int | None:
    low = [h.strip().lower() for h in header]
    for n in names:  # earlier names win
        if n in low:
            return low.index(n)
    return None


def _duration(v: str, col: str) -> int:
    try:
        n = float(str(v).strip().replace(",", "."))
    except ValueError:
        if ":" in str(v):
            try:
                m, s = str(v).strip().split(":")[-2:]
                return int(m) * 60 + int(s)
            except ValueError:
                return 0
        return 0
    if "ms" in col or n > 10_000:  # milliseconds
        n /= 1000
    return int(n)


def track_id(artist: str, title: str) -> str:
    """Stable id from the words, so importing the same file twice never doubles a song."""
    key = re.sub(r"\W+", "", f"{artist}|{title}".lower())
    return "c" + hashlib.sha1(key.encode()).hexdigest()[:14]


def _mk(artist: str, title: str, duration: int = 0) -> dict | None:
    artist = re.sub(r"\s+", " ", artist or "").strip()
    title = re.sub(r"\s+", " ", title or "").strip()
    if not title:
        return None
    first = re.split(r"\s*[;]\s*|\s*,\s*(?=[A-Z؀-ۿ])", artist)[0].strip() or artist or "Unknown"
    return {"id": track_id(first, title), "title": title, "artist": first,
            "performer": (artist or first).replace(";", ", "), "duration": duration}


def parse(raw: bytes) -> tuple[list[dict], int]:
    """(tracks, skipped rows). Raises ValueError with a readable reason when nothing usable is found."""
    if len(raw) > MAX_BYTES:
        raise ValueError("The file is too big (max 2 MB).")
    text = decode(raw).strip()
    if not text:
        raise ValueError("The file is empty.")
    sample = text[:4000]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    rows = list(csv.reader(io.StringIO(text), dialect))
    rows = [r for r in rows if any(c.strip() for c in r)]
    tracks: list[dict] = []
    skipped = 0
    seen: set[str] = set()

    def add(t: dict | None) -> None:
        nonlocal skipped
        if not t or t["id"] in seen:
            skipped += 1
            return
        seen.add(t["id"])
        tracks.append(t)

    header = rows[0] if rows else []
    ti, ai = _find(header, TITLE_COLS), _find(header, ARTIST_COLS)
    if ti is not None and (ai is not None or len(header) >= 2):
        di = _find(header, DURATION_COLS)
        for r in rows[1:]:
            title = r[ti] if ti < len(r) else ""
            artist = r[ai] if ai is not None and ai < len(r) else ""
            if not artist and " - " in title:  # "Artist - Title" in one column
                artist, title = title.split(" - ", 1)
            dur = _duration(r[di], header[di].lower()) if di is not None and di < len(r) else 0
            add(_mk(artist, title, dur))
    else:  # no header: "Artist - Title" per line, or two columns artist, title
        for r in rows:
            if len(r) == 1 and " - " in r[0]:
                a, t = r[0].split(" - ", 1)
                add(_mk(a, t))
            elif len(r) >= 2:
                add(_mk(r[0], r[1]))
            else:
                skipped += 1
    if not tracks:
        raise ValueError("I could not find songs in that file. It needs a title and an artist column "
                         "(for example an Exportify CSV), or one “Artist - Title” per line.")
    return tracks, skipped
