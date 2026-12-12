"""Public facade of the download engine. The GUI and the native host use only this."""

from __future__ import annotations

import asyncio
import os
import re
from collections.abc import Mapping
from pathlib import Path

import httpx

from .categories import category
from .db import Database, Job
from .osutil import data_dir, find_tool
from .probe import filename_from
from .queue import Event, JobQueue
from .streams.ytdlp import BROWSERS, usable

__all__ = ["Event", "Job", "Manager", "link_kind"]

DEFAULT_SEGMENTS = 8
MAX_SEGMENTS = 32
# The engine sets these itself; captured browser values would corrupt the transfer.
ENGINE_HEADERS = {
    "accept-encoding",
    "connection",
    "content-length",
    "host",
    "if-range",
    "range",
    "transfer-encoding",
}
# Other extensions `link_kind` takes for files, besides those that have a category.
PROGRAMS = {".apk", ".appimage", ".bin", ".deb", ".dmg", ".exe", ".img", ".msi", ".rpm", ".torrent"}


class Manager:
    """Queue control. Downloads run only inside `async with manager:` (or after start()).

    All methods must be called from the thread that runs the event loop. Several
    processes may share one database; each job is run by exactly one of them.
    """

    def __init__(
        self,
        db_path: Path | str | None = None,
        *,
        retries: int = 5,
        backoff: float = 0.5,
        interval: float = 0.5,
        timeout: float = 30,
        site_gap: float = 5.0,
    ):
        """`backoff` is the first retry delay; `interval` the progress/checkpoint period."""
        path = Path(db_path) if db_path else data_dir() / "grabbit.db"
        self._db = Database(path)
        self._queue = JobQueue(
            self._db,
            path.with_name(path.name + ".locks"),
            retries=retries,
            backoff=backoff,
            interval=interval,
            timeout=timeout,
            site_gap=site_gap,
        )

    async def __aenter__(self):
        self.start()
        return self

    async def __aexit__(self, *exc):
        await self.close()

    def start(self) -> None:
        self._queue.start()

    async def close(self) -> None:
        await self._queue.close()

    async def wait_idle(self) -> None:
        await self._queue.wait_idle()

    def add(
        self,
        url: str,
        headers: Mapping[str, str] | None = None,
        dest: Path | str = ".",
        *,
        segments: int = DEFAULT_SEGMENTS,
        kind: str | None = None,
        max_height: int | None = None,
        page_url: str | None = None,
        categorize: bool = False,
        title: str | None = None,
    ) -> int:
        """Queue a download into `dest` (a directory or a file name) and return its id.

        `kind` is "file", "stream" (an HLS or DASH manifest, saved as mp4), "ytdlp" (a web
        page) or "link" (find out whether it is a page or a file); by default it follows the
        URL's extension. `max_height` limits which variant is picked; 0 means audio only.
        `page_url` is the web page a stream came from, for `use_ytdlp`. With `categorize`
        the file goes into a subfolder (Video, Audio, ...) chosen by its extension.
        `title` (a page download only) names the file when yt-dlp finds no title of its own.
        """
        parsed = _web_url(url)
        if parsed is None:
            raise ValueError("only http and https URLs can be downloaded")
        if kind is None:
            kind = "stream" if parsed.path.lower().endswith((".m3u8", ".mpd")) else "file"
        if kind not in ("file", "stream", "ytdlp", "link"):
            raise ValueError(f"unknown kind of download {kind!r}")
        if max_height is not None and max_height < 0:
            raise ValueError("the height limit can't be negative")
        if page_url and _web_url(page_url) is None:
            page_url = None
        if max_height == 0 and category(parsed.path) != "Audio":
            if not find_tool("yt-dlp"):
                raise ValueError("audio only needs yt-dlp, which is not installed")
            kind = "ytdlp"  # it takes the audio out of anything, manifests and videos too
        if kind == "ytdlp":
            page_url = url if max_height == 0 else page_url or url
        if not 1 <= segments <= MAX_SEGMENTS:
            raise ValueError(f"segments must be between 1 and {MAX_SEGMENTS}")
        kept = {}
        for name, value in (headers or {}).items():
            if not re.fullmatch(r"[!#$%&'*+.^_`|~0-9A-Za-z-]+", name):
                raise ValueError(f"invalid header name {name!r}")
            if not value.isascii() or any(c in value for c in "\r\n\0"):
                raise ValueError(f"invalid value for header {name}")
            if name.lower() not in ENGINE_HEADERS:
                kept[name] = value
        folder = str(dest).endswith((os.sep, os.altsep or os.sep))  # Windows also takes "/"
        target = os.path.abspath(dest) + (os.sep if folder else "")
        job_id = self._db.add(
            url, kept, target, segments, kind, max_height, page_url, categorize, title
        )
        self._queue.emit(job_id)
        return job_id

    async def pause(self, job_id: int) -> None:
        await self._queue.pause(job_id)

    def resume(self, job_id: int) -> None:
        self._queue.resume(job_id)

    async def cancel(self, job_id: int) -> None:
        """Stop the job and delete its partial file. Finished files are never touched."""
        await self._queue.cancel(job_id)

    async def remove(self, job_id: int, *, delete_file: bool = False) -> None:
        """Cancel if unfinished, then delete the job and its stored headers (cookies).

        A finished file stays, unless `delete_file` is set.
        """
        await self._queue.remove(job_id, delete_file)

    def redownload(self, job_id: int) -> None:
        """Queue a done, failed or cancelled job again from scratch.

        Raises ValueError for any other. A finished file that still exists is left alone.
        """
        self._queue.redownload(job_id)

    def rename(self, job_id: int, name: str) -> None:
        """Rename a finished download's file. Raises ValueError or OSError."""
        self._queue.rename(job_id, name)

    def hold(self, held: bool) -> None:
        """Stop downloading while `held`, without pausing anything (metered connections)."""
        self._queue.hold(held)

    async def check_files(self) -> set[int]:
        """Cancel unfinished jobs whose .part file was deleted; return finished jobs whose
        file is missing. Call it every few seconds."""
        return await self._queue.check_files()

    def find_duplicates(self, url: str) -> list[Job]:
        """Jobs for exactly this URL, except cancelled ones."""
        return [j for j in self._db.list() if j.url == url and j.status != "cancelled"]

    def can_use_ytdlp(self, job: Job) -> bool:
        """Whether to offer yt-dlp: a stream that failed (not for DRM) and its page is known."""
        return usable(job)

    def use_ytdlp(self, job_id: int) -> None:
        """Retry that job by handing its page to yt-dlp. Raises ValueError if not offered."""
        self._queue.use_ytdlp(job_id)

    def get(self, job_id: int) -> Job:
        return self._db.get(job_id)

    def list(self) -> list[Job]:
        self._queue.recover()
        return self._db.list()

    def active(self) -> list[int]:
        """Ids of the jobs this manager is downloading right now."""
        return sorted(self._queue.tasks)

    def subscribe(self, maxsize: int = 1000) -> asyncio.Queue[Event]:
        """Events for jobs run or controlled through this manager."""
        queue = asyncio.Queue(maxsize)
        self._queue.subscribers.add(queue)
        return queue

    def unsubscribe(self, queue: asyncio.Queue) -> None:
        self._queue.subscribers.discard(queue)

    @property
    def max_jobs(self) -> int:
        """How many jobs download at once; stored in the database."""
        return self._queue.max_jobs

    @max_jobs.setter
    def max_jobs(self, value: int) -> None:
        if value < 1:
            raise ValueError("max_jobs must be at least 1")
        self._db.set_setting("max_jobs", str(value))

    @property
    def cookies_from_browser(self) -> str:
        """The browser whose sign-in yt-dlp may use; empty, the default, for none."""
        return self._db.setting("cookies_from_browser", "")

    @cookies_from_browser.setter
    def cookies_from_browser(self, value: str) -> None:
        if value and value not in BROWSERS:
            raise ValueError(f"unknown browser: {value}")
        self._db.set_setting("cookies_from_browser", value)


def link_kind(url: str) -> str:
    """The `kind` for an address somebody typed, which may be a web page."""
    parsed = _web_url(url)
    path = parsed.path.lower() if parsed else ""
    if path.endswith((".m3u8", ".mpd")):
        return "stream"
    name = filename_from(None, url)
    known = category(name) != "Other" or os.path.splitext(name)[1].lower() in PROGRAMS
    return "file" if known else "link"


def _web_url(url: str) -> httpx.URL | None:
    """The parsed URL if it is an http(s) address."""
    try:
        parsed = httpx.URL(url)
    except httpx.InvalidURL:
        return None
    return parsed if parsed.scheme in ("http", "https") and parsed.host else None
