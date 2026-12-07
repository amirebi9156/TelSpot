"""Precise song search. Deezer's own ranking is loose, so we: normalise the query (Persian/Arabic letters,
digits, noise words), understand "artist - title" forms, ask Deezer several ways in parallel, merge and
de-duplicate, drop karaoke/cover versions, and rank by how well artist and title match plus popularity."""
from __future__ import annotations

import asyncio
import math
import re
import time
import unicodedata
from difflib import SequenceMatcher

import music

_FA = str.maketrans({"ي": "ی", "ك": "ک", "ة": "ه", "ۀ": "ه", "ؤ": "و", "إ": "ا", "أ": "ا", "ئ": "ی", "ى": "ی",
                     "‌": " ", "‏": "", "‎": "", "ـ": ""})
_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
NOISE = {"lyrics", "lyric", "official", "video", "audio", "mp3", "download", "full", "song", "music", "hd", "hq",
         "دانلود", "آهنگ", "متن", "موزیک", "ویدیو", "کامل", "جدید"}
JUNK = ("karaoke", "tribute", "made famous", "originally performed", "cover version", "instrumental", "lullaby",
        "8d audio", "nightcore", "sped up", "slowed", "reverb", "ringtone", "backing track", "in the style of",
        "کارائوکه", "کاور")
VARIANT = ("live", "remix", "acoustic", "version", "edit", "mix", "remaster", "demo", "radio", "extended", "ریمیکس", "زنده")
_BRACKETS = re.compile(r"[\(\[\{].*?[\)\]\}]")
_FEAT = re.compile(r"\b(feat|ft|featuring|with)\b.*$", re.I)


def norm(s: str) -> str:
    s = unicodedata.normalize("NFKC", s or "").translate(_FA).translate(_DIGITS)
    s = "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c) or ord(c) > 0x2FF)  # Latin accents
    s = re.sub(r"[ً-ٰٟ]", "", s)  # Arabic diacritics
    s = re.sub(r"[^\w\s]", " ", s.lower())
    return re.sub(r"\s+", " ", s).strip()


def tokens(s: str) -> list[str]:
    return norm(s).split()


_NOISE_N: set[str] = set()


def _noise() -> set[str]:
    if not _NOISE_N:
        _NOISE_N.update(norm(w) for w in NOISE)
    return _NOISE_N


def clean_query(q: str) -> str:
    toks = tokens(q)
    kept = [t for t in toks if t not in _noise()]
    return " ".join(kept or toks)


def parse(q: str) -> tuple[str, str] | None:
    """('artist', 'title') when the query has an explicit shape: 'A - T', 'T by A'."""
    for sep in (" - ", " – ", " — ", " | ", " : "):
        if sep in q:
            a, t = (x.strip() for x in q.split(sep, 1))
            if a and t:
                return a, t
    m = re.match(r"^(.+?)\s+by\s+(.+)$", q, re.I)
    if m:
        return m.group(2).strip(), m.group(1).strip()
    return None


def _ratio(a: str, b: str) -> float:
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    return SequenceMatcher(None, a, b).ratio()


def _tok_match(qt: str, ct: list[str]) -> float:
    best = 0.0
    for c in ct:
        if qt == c:
            return 1.0
        if len(qt) >= 3 and (c.startswith(qt) or qt.startswith(c)) and min(len(qt), len(c)) >= 3:
            best = max(best, 0.85)
        else:
            best = max(best, _ratio(qt, c) if _ratio(qt, c) >= 0.8 else 0.0)
    return best


def coverage(q: str, text: str) -> float:
    qt, ct = tokens(q), tokens(text)
    if not qt:
        return 0.0
    return sum(_tok_match(t, ct) for t in qt) / len(qt)


def base_title(t: str) -> str:
    t = _FEAT.sub("", _BRACKETS.sub(" ", t))
    return norm(re.sub(r"\s-\s.*$", "", t))  # "Song - Remastered 2011" -> "Song"


def score(t: dict, q: str, guess: tuple[str, str] | None) -> float:
    full = f"{t['artist']} {t['title']}"
    cov = coverage(q, full)
    if guess:
        a, ti = guess
        tit = max(_ratio(norm(ti), base_title(t["title"])), coverage(ti, t["title"]) * 0.95)
        art = max(_ratio(norm(a), norm(t["artist"])), coverage(a, t["artist"]) * 0.95)
        match = 0.55 * tit + 0.45 * art
        match = max(match, cov * 0.9)
    else:
        match = cov
        if base_title(t["title"]) == norm(q):  # the query is exactly the title
            match = max(match, 0.95)
    pop = min(1.0, math.log10((t.get("rank") or 0) + 10) / 6)
    qn = norm(q)
    hay = norm(full + " " + (t.get("album") or ""))
    pen = 0.0
    if any(j in hay and j not in qn for j in JUNK):
        pen += 0.6
    if any(re.search(rf"\b{v}\b", hay) and not re.search(rf"\b{v}\b", qn) for v in VARIANT):
        pen += 0.2
    extra = max(0, len(tokens(t["title"])) - len(tokens(q)) - 3) * 0.02  # very long titles are rarely the one
    return 0.72 * match + 0.2 * pop - pen - extra


def dedupe(tracks: list[dict]) -> list[dict]:
    seen, out = set(), []
    for t in tracks:  # already sorted best first
        k = (norm(t["artist"]), base_title(t["title"]))
        if k in seen:
            continue
        seen.add(k)
        out.append(t)
    return out


_cache: dict[str, tuple[float, dict]] = {}


async def smart_search(q: str, limit: int = 8) -> dict:
    """{'tracks': [...best first], 'artists': [...], 'confident': bool, 'guess': (artist,title)|None}"""
    key = f"{norm(q)}|{parse(q)}|{limit}"
    hit = _cache.get(key)
    if hit and time.time() - hit[0] < 300:
        return hit[1]
    cq = clean_query(q)
    guess = parse(q)
    jobs = [music.search_tracks(q, 25)]
    if cq and cq != norm(q):
        jobs.append(music.search_tracks(cq, 25))
    if guess:
        a, t = guess
        jobs.append(music.search_tracks(f'artist:"{a}" track:"{t}"', 15))
        jobs.append(music.search_tracks(f"{a} {t}", 15))
    jobs.append(music.search_artists(guess[0] if guess else cq or q, 6))
    res = await asyncio.gather(*jobs, return_exceptions=True)
    arts = res[-1] if isinstance(res[-1], list) else []
    pool, seen_ids = [], set()
    for r in res[:-1]:
        for t in (r if isinstance(r, list) else []):
            if t["id"] not in seen_ids:
                seen_ids.add(t["id"])
                pool.append(t)
    qs = " ".join(filter(None, [guess[0], guess[1]])) if guess else cq
    for t in pool:
        t["score"] = score(t, qs, guess)
    pool.sort(key=lambda t: -t["score"])
    tracks = dedupe([t for t in pool if t["score"] > 0.12])[:limit]
    # artists: exact-ish name first, then fame
    for a in arts:
        a["score"] = _ratio(norm(a["name"]), norm(guess[0] if guess else cq)) * 0.8 + min(1.0, math.log10(a["fans"] + 10) / 7) * 0.2
    arts = sorted({norm(a["name"]): a for a in arts}.values(), key=lambda a: -a["score"])
    arts = [a for a in arts if a["score"] > 0.35][:4]
    confident = bool(tracks) and tracks[0]["score"] >= 0.62 and (
        len(tracks) == 1 or tracks[0]["score"] - tracks[1]["score"] >= 0.06)
    out = {"tracks": tracks, "artists": arts, "confident": confident, "guess": guess}
    if len(_cache) > 200:
        _cache.clear()
    _cache[key] = (time.time(), out)
    return out


def similar(a_artist: str, a_title: str, b_artist: str, b_title: str) -> float:
    return (coverage(f"{a_artist} {a_title}", f"{b_artist} {b_title}") + coverage(f"{b_artist} {b_title}", f"{a_artist} {a_title}")) / 2
