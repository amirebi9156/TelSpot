"""Download queue seen by the person: a position while they wait, a progress bar while a song downloads,
and a Cancel button. Downloads still run one at a time (shared lock), this adds visibility and cancel."""
from __future__ import annotations

import asyncio
import secrets
import time
from contextlib import asynccontextmanager

from yt_dlp.utils import DownloadCancelled

from core import dl_lock, is_owner

MAX_ACTIVE_PER_USER = 3  # unfinished downloads one person may have at the same time


class Cancelled(DownloadCancelled):
    """Raised inside yt-dlp (and by the queue) when the person pressed Cancel."""


class Job:
    def __init__(self, uid: int, label: str, total: int = 1):
        self.id = secrets.token_hex(3)
        self.uid = uid
        self.label = label
        self.total = total      # songs in this job (1 for a single song)
        self.done = 0
        self.pct = 0.0          # progress of the song being downloaded
        self.state = "queued"   # queued | downloading | sending | done
        self.cancelled = False
        self.created = time.time()

    def cancel(self) -> None:
        self.cancelled = True

    def check(self) -> None:
        if self.cancelled:
            raise Cancelled("cancelled")

    def hook(self, d: dict) -> None:
        """yt-dlp progress hook (runs in the download thread)."""
        self.check()
        if d.get("status") == "downloading":
            tot = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
            if tot:
                self.pct = min(99.0, 100.0 * (d.get("downloaded_bytes") or 0) / tot)
        elif d.get("status") == "finished":
            self.pct = 100.0


JOBS: dict[str, Job] = {}
WAITING: list[Job] = []


def start(uid: int, label: str, total: int = 1) -> Job | None:
    """New job, or None when the person already has too many running (owner is never limited)."""
    if not is_owner(uid) and sum(1 for j in JOBS.values() if j.uid == uid) >= MAX_ACTIVE_PER_USER:
        return None
    j = Job(uid, label, total)
    JOBS[j.id] = j
    return j


def finish(job: Job) -> None:
    job.state = "done"
    JOBS.pop(job.id, None)
    if job in WAITING:
        WAITING.remove(job)


def ahead(job: Job) -> int:
    """How many downloads must finish before this one starts."""
    n = WAITING.index(job) if job in WAITING else 0
    return n + (1 if dl_lock().locked() else 0)


@asynccontextmanager
async def slot(job: Job | None):
    """Wait for the download lock; a cancel while waiting leaves the queue at once."""
    if job is None:
        async with dl_lock():
            yield
        return
    WAITING.append(job)
    acq = asyncio.ensure_future(dl_lock().acquire())
    try:
        while not acq.done():
            if job.cancelled:
                acq.cancel()
                raise Cancelled("cancelled")
            await asyncio.wait({acq}, timeout=0.5)
    except BaseException:
        if acq.done() and not acq.cancelled() and acq.exception() is None:
            dl_lock().release()
        raise
    finally:
        if job in WAITING:
            WAITING.remove(job)
    job.state = "downloading"
    try:
        job.check()
        yield
    finally:
        dl_lock().release()


def bar(pct: float, width: int = 10) -> str:
    n = round(width * pct / 100)
    return "▰" * n + "▱" * (width - n) + f" {int(pct)}%"
