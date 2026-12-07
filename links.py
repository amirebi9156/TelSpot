"""Music links pasted into the bot (Spotify / Deezer / YouTube / SoundCloud track pages):
turn them into the song's name, then the normal search shows the usual song card."""
from __future__ import annotations

import asyncio
import hashlib
import html
import re

import aiohttp
import yt_dlp

import music
from core import HEADERS, log, ytdlp_opts

RE = {
    "spotify": re.compile(r"open\.spotify\.com/(?:intl-[a-z]+/)?(track|artist)/([A-Za-z0-9]{10,30})"),
    "deezer": re.compile(r"deezer\.com/(?:[a-z]{2}/)?track/(\d+)"),
    "youtube": re.compile(r"(?:youtube\.com/(?:watch\?[^ ]*?v=|shorts/)|music\.youtube\.com/watch\?[^ ]*?v=|youtu\.be/)([\w-]{11})"),
    "soundcloud": re.compile(r"https?://(?:m\.)?soundcloud\.com/[\w-]+/[\w-]+"),
}


def find(text: str) -> tuple[str, str] | None:
    """(kind, id-or-url) of the first supported link in text."""
    t = text or ""
    if (m := RE["spotify"].search(t)):
        return f"spotify_{m.group(1)}", m.group(2)
    if (m := RE["deezer"].search(t)):
        return "deezer", m.group(1)
    if (m := RE["youtube"].search(t)):
        return "youtube", m.group(1)
    if (m := RE["soundcloud"].search(t)):
        return "soundcloud", m.group(0)
    return None


def _meta(page: str, prop: str) -> str:
    m = re.search(rf'<meta[^>]+property="{prop}"[^>]+content="([^"]*)"', page) or \
        re.search(rf'<meta[^>]+content="([^"]*)"[^>]+property="{prop}"', page)
    return html.unescape(m.group(1)).strip() if m else ""


async def _spotify(kind: str, sid: str) -> dict | None:
    url = f"https://open.spotify.com/{kind.split('_')[1]}/{sid}"
    async with aiohttp.ClientSession() as s:
        async with s.get(url, headers=HEADERS, timeout=aiohttp.ClientTimeout(total=15)) as r:
            page = await r.text()
    title = re.sub(r"\s*\|\s*Spotify$", "", _meta(page, "og:title"))
    if kind == "spotify_artist":
        return {"query": title} if title else None
    desc = _meta(page, "og:description")
    artist = desc.split("·")[0].strip() if "·" in desc else ""
    if not title:
        return None
    return {"query": f"{artist} - {title}" if artist else title}


def _ytdl(url: str) -> dict | None:
    with yt_dlp.YoutubeDL(ytdlp_opts(skip_download=True, noplaylist=True)) as y:
        return y.extract_info(url, download=False)


async def resolve(kind: str, val: str) -> dict | None:
    """{'query': 'Artist - Title', 'web': {...}?} or None when the link cannot be read."""
    try:
        if kind.startswith("spotify"):
            return await _spotify(kind, val)
        if kind == "deezer":
            t = await music.track(int(val))
            return {"query": f"{t['artist']} - {t['title']}"} if t else None
        url = f"https://www.youtube.com/watch?v={val}" if kind == "youtube" else val
        e = await asyncio.to_thread(_ytdl, url)
        if not e:
            return None
        chan = re.sub(r"\s*-\s*topic$", "", e.get("artist") or e.get("channel") or e.get("uploader") or "", flags=re.I).strip()
        title = e.get("track") or e.get("title") or ""
        import releases
        title = releases.clean_title(title, chan) or title
        out = {"query": f"{chan} - {title}".strip(" -")}
        if kind == "soundcloud" and e.get("duration"):
            out["web"] = {"yt": "sc" + hashlib.sha1(val.encode()).hexdigest()[:12], "url": val, "exact": True, "platform": "SoundCloud",
                          "title": e.get("title") or title, "artist": chan or "?", "duration": int(e["duration"]),
                          "cover": e.get("thumbnail")}
        if kind == "youtube" and e.get("duration"):
            out["web"] = {"yt": val, "exact": True, "platform": "YouTube", "title": e.get("title") or title, "artist": chan or "?", "duration": int(e["duration"]),
                          "cover": f"https://i.ytimg.com/vi/{val}/mqdefault.jpg"}
        return out
    except Exception as ex:
        log.info("link resolve failed (%s): %s", kind, ex)
        return None
