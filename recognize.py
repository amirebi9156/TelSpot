"""Identify a song from a short clip (voice message, video, video note or audio file) with Shazam's
public recognition service via the `shazamio` library. Needs ffmpeg on the server."""
from __future__ import annotations

import asyncio
import os
import shutil
import tempfile

from core import INSTAGRAM_COOKIES, log, ytdlp_opts

CLIP_SECONDS = 25
MAX_BYTES = 20 * 1024 * 1024  # Telegram bots can download up to 20 MB


def ffmpeg() -> str | None:
    """System ffmpeg, else the static binary shipped by the imageio-ffmpeg pip package."""
    for p in (shutil.which("ffmpeg"), "/usr/bin/ffmpeg", "/usr/local/bin/ffmpeg"):
        if p and os.path.exists(p):
            return p
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return None


def missing() -> str | None:
    """What is not installed (None = ready)."""
    try:
        import shazamio  # noqa: F401
    except Exception as e:
        return f"python package shazamio ({type(e).__name__}: {str(e)[:120]})"
    if ffmpeg() is None:
        return "ffmpeg"
    return None


def available() -> bool:
    return missing() is None


async def _to_wav(src: str, dst: str, start: int = 0) -> bool:
    """Mono 16 kHz wav of the loudest-looking part: skip 0 s, keep CLIP_SECONDS."""
    p = await asyncio.create_subprocess_exec(
        ffmpeg() or "ffmpeg", "-y", "-loglevel", "error", "-ss", str(start), "-i", src, "-vn", "-t", str(CLIP_SECONDS), "-ac", "1", "-ar", "16000", dst,
        stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.PIPE)
    _, err = await p.communicate()
    if p.returncode != 0:
        log.warning("ffmpeg failed: %s", err.decode(errors="ignore")[-200:])
    return p.returncode == 0


def parse(result: dict | None) -> dict | None:
    t = (result or {}).get("track")
    if not t or not t.get("title"):
        return None
    return {"title": t["title"], "artist": t.get("subtitle") or "", "url": t.get("url"),
            "cover": (t.get("images") or {}).get("coverart")}


async def identify_file(path: str, start: int = 0) -> dict | None:
    from shazamio import Shazam
    tmp = tempfile.mkdtemp(prefix="telspot_rec_")
    try:
        wav = os.path.join(tmp, "clip.wav")
        if not await _to_wav(path, wav, start):
            raise RuntimeError("could not read that audio")
        return parse(await asyncio.wait_for(Shazam().recognize(wav), 60))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


async def identify(bot, file_id: str, size: int = 0, suffix: str = ".ogg", duration: int = 0) -> dict | None:
    if size and size > MAX_BYTES:
        raise ValueError("too big")
    tmp = tempfile.mkdtemp(prefix="telspot_dl_")
    try:
        path = os.path.join(tmp, "in" + suffix)
        await bot.download(file_id, destination=path)
        # full songs: skip the (often quiet) intro; short clips are used from the start
        start = min(int(duration * 0.3), 75) if duration and duration > 90 else 0
        hit = await identify_file(path, start)
        if hit is None and start:
            hit = await identify_file(path, 0)  # second chance from the very beginning
        return hit
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


SOCIAL = __import__("re").compile(
    r"https?://(?:[\w-]+\.)?(?:instagram\.com/(?:reels?|p|tv)/[\w-]+|instagr\.am/(?:reels?|p)/[\w-]+|"
    r"tiktok\.com/\S+|vm\.tiktok\.com/\S+|vt\.tiktok\.com/\S+)", __import__("re").I)


def find_link(text: str) -> str | None:
    m = SOCIAL.search(text or "")
    return m.group(0) if m else None


class LinkError(Exception):
    """A readable reason why the link could not be used."""


def _download_audio(url: str, outdir: str) -> tuple[str, dict]:
    import yt_dlp
    opts = ytdlp_opts(noplaylist=True, format="bestaudio/best", outtmpl=os.path.join(outdir, "%(id)s.%(ext)s"),
                      max_filesize=60 * 1024 * 1024, socket_timeout=25, retries=2)
    if "instagram" in url or "instagr.am" in url:
        if INSTAGRAM_COOKIES:
            opts["cookiefile"] = INSTAGRAM_COOKIES
        else:
            opts.pop("cookiefile", None)
    with yt_dlp.YoutubeDL(opts) as ydl:
        try:
            info = ydl.extract_info(url, download=True)
        except yt_dlp.utils.DownloadError as e:
            s = str(e).lower()
            if any(k in s for k in ("login", "log in", "rate-limit", "rate limit", "cookies", "empty media response", "401", "403")):
                raise LinkError("login") from e
            if any(k in s for k in ("private", "not available", "unavailable", "404", "no video", "there is no video")):
                raise LinkError("unavailable") from e
            raise
        return ydl.prepare_filename(info), info


async def identify_link(url: str) -> tuple[dict | None, dict]:
    """Download the post's audio and recognise it. Returns (hit or None, post info)."""
    tmp = tempfile.mkdtemp(prefix="telspot_link_")
    try:
        path, info = await asyncio.to_thread(_download_audio, url, tmp)
        hit = await identify_file(path, 0)
        if hit is None:  # some posts name their music in the metadata
            t, a = info.get("track"), info.get("artist") or info.get("creator")
            if t:
                hit = {"title": t, "artist": a or "", "url": None, "cover": None}
        return hit, info
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
