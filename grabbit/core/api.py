"""Public facade of the download engine. The GUI and the native host use only this."""

from __future__ import annotations

import asyncio
import os
import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import httpx

from . import media
from .categories import category
from .compressq import CompressEvent, CompressQueue
from .db import Database, Job, Segment
from .osutil import data_dir, find_tool
from .probe import filename_from
from .queue import Event, JobQueue, QueueEvent, quality_capable, site_of
from .rules import SiteRule, find_rule
from .schedule import is_active
from .settings import (
    COMPRESS,
    SPEED_PRESETS,
    UNLIMITED,
    Settings,
    normalize_host,
    normalize_site_order,
)
from .settings import KEY as SETTINGS_KEY
from .streams.ytdlp import BROWSERS, usable
from .torrent import Halted, Info, Video, read_magnet, read_torrent
from .watch import Stream

__all__ = [
    "CompressEvent",
    "Event",
    "HistoryPage",
    "Job",
    "Manager",
    "QueueEvent",
    "Segment",
    "Settings",
    "link_kind",
]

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


@dataclass(frozen=True)
class HistoryPage:
    items: list[Job]
    total: int  # all matches, before paging
    offset: int
    limit: int


def _clean_headers(headers: Mapping[str, str] | None) -> dict[str, str]:
    kept = {}
    for name, value in (headers or {}).items():
        if not re.fullmatch(r"[!#$%&'*+.^_`|~0-9A-Za-z-]+", name):
            raise ValueError(f"invalid header name {name!r}")
        if not value.isascii() or any(c in value for c in "\r\n\0"):
            raise ValueError(f"invalid value for header {name}")
        if name.lower() not in ENGINE_HEADERS:
            kept[name] = value
    return kept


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
        vpn=None,
        torrents=None,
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
            vpn=vpn,
            torrents=torrents,
        )
        self._queue.refresh_settings()
        self._compress = CompressQueue(self._db, self._queue._lock)
        self._queue.compress_job = self._compress.auto
        self._queue.compressing = lambda: self._compress.busy

    async def __aenter__(self):
        self.start()
        return self

    async def __aexit__(self, *exc):
        await self.close()

    def start(self) -> None:
        self._queue.start()
        self._compress.restore()  # what was waiting or running when Grabbit last stopped

    async def close(self) -> None:
        await self._compress.close()
        await self._queue.close()

    # --- compressing finished downloads later

    def compress_later(self, job_ids: list[int], preset: str) -> list[int]:
        """Queue finished videos for compression, one at a time; returns the accepted ids."""
        if preset not in COMPRESS or preset == "off":
            raise ValueError("pick a compression preset")
        return self._compress.enqueue(list(job_ids), preset)

    def set_compress_preset(self, job_ids: list[int], preset: str) -> list[int]:
        """Change the preset of queued (not running) compress jobs; returns the changed ids."""
        if preset not in COMPRESS or preset == "off":
            raise ValueError("pick a compression preset")
        return self._compress.set_preset(list(job_ids), preset)

    async def cancel_compress(self) -> None:
        """Stop the running compression (the file stays as it was) and clear the queue."""
        await self._compress.cancel()

    @property
    def compressing(self) -> bool:
        return self._compress.busy

    def subscribe_compress(self, maxsize: int = 1000) -> asyncio.Queue[CompressEvent]:
        return self._compress.subscribe(maxsize)

    def unsubscribe_compress(self, queue: asyncio.Queue) -> None:
        self._compress.unsubscribe(queue)

    async def wait_idle(self) -> None:
        """Return once all downloads and the compressions after them have ended."""
        await self._queue.wait_idle()
        while self._compress.busy:  # noqa: ASYNC110 - a short, rare wait
            await asyncio.sleep(0.02)

    def add(
        self,
        url: str,
        headers: Mapping[str, str] | None = None,
        dest: Path | str | None = None,
        *,
        segments: int | None = None,
        kind: str | None = None,
        max_height: int | None = None,
        page_url: str | None = None,
        categorize: bool = False,
        title: str | None = None,
        apply_rules: bool = True,
        dedupe: bool = False,
        needs_link: bool = False,
        size_hint: int | None = None,
    ) -> int:
        """Queue a download into `dest` (a directory or a file name) and return its id.

        A site/category rule (see `Settings.site_rules`) fills in what the caller left out:
        `dest` (default: the current folder), `segments` (default 8) and a speed profile.
        Values the caller passes always win; `apply_rules=False` ignores the rules.

        `kind` is "file", "stream" (an HLS or DASH manifest, saved as mp4), "ytdlp" (a web
        page) or "link" (find out whether it is a page or a file); by default it follows the
        URL's extension. `max_height` limits which variant is picked; 0 means audio only.
        `page_url` is the web page a stream came from, for `use_ytdlp`. With `categorize`
        the file goes into a subfolder (Video, Audio, ...) chosen by its extension.
        `title` (a page download only) names the file when yt-dlp finds no title of its own.

        With `needs_link` the URL is only the video's web page: the job waits until the browser
        extension sends the file's own link (`links_wanted`, `attach_link`).
        """
        parsed = _web_url(url)
        if parsed is None:
            raise ValueError("only http and https URLs can be downloaded")
        if needs_link:
            kind = "file"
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
        rule = (
            find_rule(self.settings.site_rules, url, filename_from(None, url))
            if apply_rules
            else None
        )
        if dest is None:
            dest = rule.folder if rule and rule.folder else "."
            if rule and rule.folder:
                dest = os.path.join(os.path.expanduser(rule.folder), "")
        if segments is None:
            segments = rule.max_segments if rule and rule.max_segments else DEFAULT_SEGMENTS
        if not 1 <= segments <= MAX_SEGMENTS:
            raise ValueError(f"segments must be between 1 and {MAX_SEGMENTS}")
        kept = _clean_headers(headers)
        folder = str(dest).endswith((os.sep, os.altsep or os.sep))  # Windows also takes "/"
        target = os.path.abspath(dest) + (os.sep if folder else "")
        job_id = self._db.add(
            url,
            kept,
            target,
            segments,
            kind,
            max_height,
            page_url,
            categorize,
            title,
            rule.profile if rule else None,
            dedupe,
            needs_link,
            size_hint if type(size_hint) is int and 0 < size_hint <= (2**53 - 1) else None,
        )
        self._queue.emit(job_id)
        return job_id

    # --- torrents

    def read_torrent(self, source: str | bytes) -> Info:
        """What a magnet link or a .torrent file's content holds, without using the network.
        A magnet link lists no files until `torrent_metadata` has asked for them."""
        if isinstance(source, bytes):
            return read_torrent(source)
        info = read_magnet(source)
        data = self._queue.torrents.store.load(info.key)
        return read_torrent(data) if data else info

    async def torrent_metadata(self, magnet: str) -> Info:
        """The files a magnet link holds, once Underpass is connected."""
        while True:
            await self._queue.vpn.refresh()
            if self._queue.vpn.connected:
                try:
                    return await self._queue.torrents.metadata(magnet)
                except Halted:
                    pass
            await asyncio.sleep(1)

    async def watch_swarm(self, source: str | bytes, report) -> None:
        """Before a torrent is added: tell `report` who has it, until cancelled. A magnet link
        needs `torrent_metadata` first; only through Underpass, like everything of a torrent."""
        data, magnet = source, ""
        if not isinstance(data, bytes):
            magnet = source.strip()
            data = self._queue.torrents.store.load(read_magnet(source).key)
        while data:
            if await self.underpass():
                try:
                    return await self._queue.torrents.look(data, magnet, report)
                except Halted:
                    pass
            await asyncio.sleep(1)

    async def underpass(self) -> bool:
        """Ask whether Underpass is connected now."""
        await self._queue.vpn.refresh()
        return self._queue.vpn.connected

    @property
    def underpass_connected(self) -> bool:
        return self._queue.vpn.connected

    def videos(self, job_id: int) -> list[Video]:
        """The videos of a torrent that can be watched, now or once more has arrived."""
        job = self._db.get(job_id)
        if job.kind != "torrent" or job.status not in ("running", "done"):
            return []
        return self._queue.torrents.videos(read_magnet(job.url).key)

    def watch(self, job_id: int) -> Stream:
        """A private address on this computer for a player; the caller closes it."""
        return Stream(self._queue.torrents, read_magnet(self._db.get(job_id).url).key)

    def add_torrent(
        self,
        source: str | bytes,
        folder: Path | str = ".",
        files: list[int] | None = None,
    ) -> int:
        """Queue a magnet link or a .torrent file's content; `files` picks some of them."""
        info = self.read_torrent(source)
        if files is not None and not files:
            raise ValueError("choose at least one file")
        for job in self._db.list():
            if job.kind == "torrent" and job.status not in ("done", "cancelled"):
                if read_magnet(job.url).key == info.key:
                    raise ValueError("that torrent is already in the list")
        if isinstance(source, bytes):
            self._queue.torrents.store.save(info.key, source)
        magnet = info.magnet if isinstance(source, bytes) else source.strip()
        target = os.path.abspath(folder) + os.sep
        job_id = self._db.add(magnet, {}, target, 1, "torrent", title=info.name)
        if files is not None:
            self._db.update(job_id, files=",".join(map(str, sorted(set(files)))))
        self._queue.emit(job_id)
        return job_id

    async def pause(self, job_id: int) -> None:
        await self._queue.pause(job_id)

    async def pause_many(self, job_ids: list[int]) -> int:
        return await self._queue.pause_many(job_ids)

    def resume(self, job_id: int) -> None:
        self._queue.resume(job_id)

    def resume_many(self, job_ids: list[int]) -> int:
        return self._queue.resume_many(job_ids)

    async def resume_only_site(self, site: str) -> tuple[int, int]:
        return await self._queue.resume_only_site(site)

    async def pause_except_site(self, site: str) -> int:
        return await self._queue.pause_except_site(site)

    def retry_failed(self) -> int:
        return self._queue.retry_failed()

    def host_pacing_snapshot(self) -> list[dict]:
        return self._queue.host_pacing_snapshot()

    async def cancel(self, job_id: int) -> None:
        """Stop the job and delete its partial file. Finished files are never touched."""
        await self._queue.cancel(job_id)

    async def remove(self, job_id: int, *, delete_file: bool = False) -> None:
        """Cancel if unfinished, then delete the job and its stored headers (cookies).

        A finished file stays, unless `delete_file` is set.
        """
        await self._compress.drop(job_id)
        await self._queue.remove(job_id, delete_file)

    def redownload(self, job_id: int) -> None:
        """Queue a done, failed or cancelled job again from scratch.

        Raises ValueError for any other. A finished file that still exists is left alone.
        """
        self._queue.redownload(job_id)

    def can_change_quality(self, job: Job) -> bool:
        """Whether `job` is an untouched queued video source with selectable quality."""
        return (
            quality_capable(job) and job.status == "queued" and not job.path and not job.downloaded
        )

    def can_redownload_quality(self, job: Job) -> bool:
        """Whether the job is a completed video with a real quality selector."""
        return quality_capable(job) and job.status == "done" and job.path is not None

    def change_quality(self, job_id: int, max_height: int | None) -> None:
        """Update a pristine queued video's quality without changing its queue position."""
        if max_height is not None and max_height <= 0:
            raise ValueError("choose a video quality")
        self._queue.change_quality(job_id, max_height)

    def can_change_segments(self, job: Job) -> bool:
        """Whether `job` is queued or paused and has not started splitting into connections."""
        return (
            job.status in {"queued", "paused"}
            and not job.path
            and not job.downloaded
            and job.kind != "torrent"
        )

    def set_segments(self, job_id: int, segments: int) -> None:
        """Set how many connections a queued or paused job splits into (1..MAX_SEGMENTS)."""
        if not 1 <= segments <= MAX_SEGMENTS:
            raise ValueError(f"segments must be between 1 and {MAX_SEGMENTS}")
        self._queue.set_segments(job_id, segments)

    def redownload_quality(self, job_id: int, max_height: int | None) -> int:
        """Add a distinct, same-destination copy of a completed video at another quality."""
        if max_height is not None and max_height <= 0:
            raise ValueError("choose a video quality")
        job = self._db.get(job_id)
        if job.status != "done" or not job.path or not quality_capable(job):
            raise ValueError("quality redownload is only available for a finished video")
        return self.add(
            job.url,
            job.headers,
            job.dest,
            segments=job.segments,
            kind=job.kind,
            max_height=max_height,
            page_url=job.page_url,
            categorize=bool(job.categorize),
            title=job.title,
            apply_rules=False,
        )

    def go_first(self, job_id: int) -> None:
        """Start this download before the others that wait (resuming it if paused or failed)."""
        self._queue.go_first(job_id)

    def shuffle(self) -> None:
        """Put the waiting downloads in a random order."""
        self._queue.shuffle()

    def line_up(self, job_ids: list[int]) -> None:
        """Make these waiting downloads the next ones, in this order."""
        self._queue.line_up(job_ids)

    def swarm(self, job_id: int):
        """Who a torrent running here is getting from (`torrent.Swarm`), else None."""
        return self._queue.torrents.swarms.get(job_id)

    def can_limit(self, job: Job) -> bool:
        """Whether this download's own speed cap works at once. yt-dlp takes its limit only
        when it starts, so its downloads don't offer one."""
        return job.kind in ("file", "stream", "torrent") and job.status not in ("done", "cancelled")

    def job_limit(self, job_id: int) -> int:
        """This download's own speed cap in bytes per second; 0 for none."""
        return self._queue.job_limit(job_id)

    def set_job_limit(self, job_id: int, limit: int) -> None:
        """Cap one download's speed, also while it runs; 0 takes the cap off."""
        self._queue.set_job_limit(job_id, max(0, int(limit)))

    def rename(self, job_id: int, name: str) -> None:
        """Rename a finished download's file. Raises ValueError or OSError."""
        self._queue.rename(job_id, name)

    def hold(self, held: bool) -> None:
        """Stop downloading while `held`, without pausing anything (metered connections)."""
        self._queue.hold(held)

    async def check_files(self) -> set[int]:
        """Mark unfinished jobs whose .part file was deleted as failed; return finished jobs
        whose file is missing. Call it every few seconds."""
        return await self._queue.check_files()

    def find_duplicates(self, url: str) -> list[Job]:
        """Jobs for exactly this URL, except cancelled ones."""
        return [j for j in self._db.by_url(url) if j.status != "cancelled"]

    def can_use_ytdlp(self, job: Job) -> bool:
        """Whether to offer yt-dlp: a stream that failed (not for DRM) and its page is known."""
        return usable(job)

    def use_ytdlp(self, job_id: int) -> None:
        """Retry that job by handing its page to yt-dlp. Raises ValueError if not offered."""
        self._queue.use_ytdlp(job_id)

    def get(self, job_id: int) -> Job:
        return self._db.get(job_id)

    def segments(self, job_id: int) -> list[Segment]:
        """The byte ranges a segmented download is made of and how far each one is (`start`,
        `stop` exclusive or None, `done`); empty before it starts and for streams."""
        return self._db.segments(job_id)

    async def thumbnail(self, job_id: int, max_width: int = 1280) -> bytes | None:
        """A PNG frame of a finished video (or a song's cover); None if there is none."""
        job = self._db.get(job_id)
        if job.status != "done" or not job.path:
            return None
        return await media.frame(job.path, max_width)

    async def duration(self, job_id: int) -> float | None:
        """A finished video's or song's length in seconds; None if it can't be told."""
        job = self._db.get(job_id)
        if job.status != "done" or not job.path:
            return None
        return await media.duration(job.path)

    def list(self) -> list[Job]:
        self._queue.recover()
        return self._db.list()

    def queued_by(self, job_id: int, browser: str) -> None:
        """Remember which browser queued a video waiting for its link."""
        self._queue.queued_by(job_id, browser)

    def links_wanted(self, browser: str = "", *, capture_ahead: bool = False) -> list[Job]:
        """Jobs the browser should find links for, optionally one ahead of full transfers."""
        return self._queue.links_wanted(browser, capture_ahead=capture_ahead)

    def browser_silence(self) -> float:
        """Seconds the extension has been silent; 0 when that can't be told."""
        try:
            return self._queue.browser_silence()
        except RuntimeError:  # no loop running
            return 0.0

    def links_waiting(self) -> int:
        """How many jobs still wait for the browser's link."""
        return self._db.count("queued", ("need", "asked"))

    def attach_link(
        self,
        job_id: int,
        url: str,
        headers: Mapping[str, str] | None = None,
        *,
        size_hint: int | None = None,
    ) -> None:
        """Give a waiting job the file's own address; it starts as soon as a slot is free."""
        if _web_url(url) is None:
            raise ValueError("only http and https URLs can be downloaded")
        if type(size_hint) is not int or not 0 < size_hint <= (2**53 - 1):
            size_hint = None
        self._queue.attach_link(job_id, url, _clean_headers(headers), size_hint=size_hint)

    def link_failed(
        self,
        job_id: int,
        error: str = "",
        *,
        rate_limited: bool = False,
        retry_after: float | None = None,
        browser: str = "",
    ) -> None:
        """The browser could not find the link: ask again, and give up after a few tries.
        A rate-limited site is not a failure: it is left alone for a while, then asked again."""
        self._queue.link_failed(
            job_id, error, rate_limited=rate_limited, retry_after=retry_after, browser=browser
        )

    def retry_link_now(self, job_id: int) -> bool:
        """Retry one browser-missing link without overriding a real site cooldown."""
        return self._queue.retry_link_now(job_id)

    def rate_limit_wait(self, job: Job) -> float:
        """Seconds a queued job waits because its site is rate-limiting (0 if it doesn't)."""
        if job.status != "queued" or not self._queue.cooling:
            return 0.0
        return self._queue.cooldown_left(site_of(job))

    def pace_wait(self, job: Job) -> float:
        """Seconds a queued job waits for the gap its site has shown it needs (0 if none)."""
        return self._queue.pace_wait(site_of(job)) if job.status == "queued" else 0.0

    def already_have(self, page_url: str | None) -> bool:
        """True if the video on this page was downloaded before or is queued or running now."""
        return self._db.is_finished(page_url) or self._db.has_page(page_url)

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

    # --- settings, speed profiles, schedule

    @property
    def settings(self) -> Settings:
        """The current settings (a copy: change it and pass it to `save_settings`)."""
        raw = self._db.setting(SETTINGS_KEY, "")
        return Settings.from_json(raw) if raw else Settings()

    def save_settings(self, settings: Settings) -> None:
        """Validate and store the settings; the queue applies them within a moment.

        Speed limits, the schedule and rules take effect without a restart, also in other
        processes sharing the database. Raises ValueError for invalid settings.
        """
        settings.validate()
        self._db.set_setting(SETTINGS_KEY, settings.to_json())
        self._queue.refresh_settings()

    async def pause_site(self, host: str) -> int:
        """Persist a site hold, stop active transfers there, and hold future jobs too."""
        target = normalize_host(host)
        if not target:
            raise ValueError("a site is required")
        settings = self.settings
        if target in settings.paused_sites:
            return 0
        active = [j.id for j in self._db.list("running") if normalize_host(site_of(j)) == target]
        settings.paused_sites.append(target)
        settings.site_paused_jobs[target] = active
        self.save_settings(settings)  # close scheduler gate first
        paused = 0
        for job_id in active:
            try:
                await self._queue.pause(job_id)
                paused += 1
            except (KeyError, ValueError):
                continue
        return paused

    def resume_site(self, host: str) -> int:
        """Clear a site hold; resume only jobs stopped by that site hold."""
        target = normalize_host(host)
        if not target:
            raise ValueError("a site is required")
        settings = self.settings
        settings.paused_sites = [h for h in settings.paused_sites if h != target]
        owned = settings.site_paused_jobs.pop(target, [])
        self.save_settings(settings)
        resumed = 0
        for job_id in owned:
            try:
                job = self._db.get(job_id)
                if job.status == "paused" and normalize_host(site_of(job)) == target:
                    self._queue.resume(job_id)
                    resumed += 1
            except (KeyError, ValueError):
                continue
        return resumed

    def set_only_site(self, host: str | None) -> None:
        """Gate new downloads and browser-link requests to one host; None allows all.

        Active transfers outside the chosen host are returned to queued state, keeping
        their partial data; explicit manual pauses and site holds remain unchanged.
        """
        target = normalize_host(host) if host else None
        if host and not target:
            raise ValueError("a site is required")
        settings = self.settings
        settings.only_site = target
        self.save_settings(settings)
        self._queue._wake.set()

    def set_active_profile(self, name: str) -> None:
        """Switch the global speed cap to the named profile, also while downloading."""
        settings = self.settings
        settings.active_profile = name
        settings.speed_limit = 0  # the profile's cap takes the place of one set by hand
        self.save_settings(settings)

    @property
    def site_order(self) -> list[str]:
        return list(self.settings.site_order)

    def set_site_order(self, hosts: list[str]) -> list[str]:
        settings = self.settings
        settings.site_order = normalize_site_order(hosts)
        self.save_settings(settings)
        return list(settings.site_order)

    def prioritize_site(self, host: str) -> list[str]:
        target = normalize_host(host)
        order = self.site_order
        if not target:
            return order
        new_order = [target, *(entry for entry in order if entry != target)]
        return self.set_site_order(new_order)

    def move_site_priority(self, host: str, delta: int) -> list[str]:
        target = normalize_host(host)
        order = self.site_order
        if not target:
            return order
        if target not in order:
            order.append(target)
        idx = order.index(target)
        new_idx = max(0, min(len(order) - 1, idx + delta))
        order.pop(idx)
        order.insert(new_idx, target)
        return self.set_site_order(order)

    @property
    def speed_preset(self) -> str:
        return self.settings.speed_preset

    def set_speed_preset(self, preset: str) -> None:
        if preset not in SPEED_PRESETS:
            raise ValueError(f"speed_preset must be one of {', '.join(SPEED_PRESETS)}")
        settings = self.settings
        settings.speed_preset = preset
        settings.speed_limit = 0  # a preset takes the place of a cap set by hand
        self.save_settings(settings)

    @property
    def speed_limit(self) -> int:
        """The cap in force for everything together, in bytes per second; 0 for none."""
        return self.settings.limit()

    def set_speed_limit(self, limit: int) -> None:
        """Cap everything together at exactly `limit` bytes per second; 0 takes every cap off.

        The preset goes back to full. An active speed profile that holds the speed lower is
        switched to Unlimited, or the cap asked for would not be the one in force; the profile
        itself stays as it is, to be picked again."""
        settings = self.settings
        settings.speed_limit, settings.speed_preset = max(0, int(limit)), "full"
        cap = settings.profile().limit
        if cap and (not limit or cap < limit):
            settings.active_profile = UNLIMITED
        self.save_settings(settings)

    @property
    def default_site_jobs(self) -> int:
        return self.settings.default_site_jobs

    def set_default_site_jobs(self, limit: int) -> None:
        if isinstance(limit, bool) or not isinstance(limit, int) or not 0 <= limit <= 10:
            raise ValueError("default_site_jobs must be between 0 and 10")
        settings = self.settings
        settings.default_site_jobs = limit
        self.save_settings(settings)

    @property
    def site_concurrency(self) -> dict[str, int]:
        return dict(self.settings.site_concurrency)

    def set_site_concurrency(self, host: str, limit: int | None) -> None:
        target = normalize_host(host)
        if not target:
            return
        settings = self.settings
        if limit is None or limit == 0:
            settings.site_concurrency.pop(target, None)
        else:
            if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 10:
                raise ValueError("site_concurrency limits must be between 1 and 10")
            settings.site_concurrency[target] = limit
        self.save_settings(settings)

    def schedule_active(self, now: datetime | None = None) -> bool:
        """Whether the schedule lets the queue run at `now` (default: right now)."""
        return is_active(self.settings.schedule, now or datetime.now())

    def rule_for(self, url: str) -> SiteRule | None:
        """The site/category rule `add` would apply to this address."""
        return find_rule(self.settings.site_rules, url, filename_from(None, url))

    def subscribe_queue_events(self, maxsize: int = 100) -> asyncio.Queue[QueueEvent]:
        """Events about the queue: "finished" (carrying the on-finish action for the GUI to
        perform), "schedule_on" and "schedule_off"."""
        queue = asyncio.Queue(maxsize)
        self._queue.queue_subscribers.add(queue)
        return queue

    def unsubscribe_queue_events(self, queue: asyncio.Queue) -> None:
        self._queue.queue_subscribers.discard(queue)

    # --- history

    def search_history(
        self,
        text: str = "",
        *,
        site: str = "",
        category: str = "",
        status: str = "",
        since: str | None = None,
        until: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> HistoryPage:
        """Finished (done or failed) jobs, newest first. `status` narrows to one of them.

        `text` matches the address, file path, title or error; `site` a host and its
        subdomains; `category` Video, Audio, Archives, Documents or Other; `since`/`until`
        are ISO dates or timestamps on the time the job was added (a bare `until` date
        includes that day).
        """
        if status and status not in ("done", "failed"):
            raise ValueError("status must be done or failed")
        items, total = self._db.search(
            text=text,
            site=site,
            category=category,
            statuses=(status,) if status else ("done", "failed"),
            since=since,
            until=until,
            limit=limit,
            offset=offset,
        )
        return HistoryPage(items, total, offset, limit)

    @property
    def cookies_from_browser(self) -> str:
        """The browser whose sign-in yt-dlp may use; empty, the default, for none."""
        return self._db.setting("cookies_from_browser", "")

    @cookies_from_browser.setter
    def cookies_from_browser(self, value: str) -> None:
        if value and value not in BROWSERS:
            raise ValueError(f"unknown browser: {value}")
        self._db.set_setting("cookies_from_browser", value)

    @property
    def cookies_file(self) -> str:
        """A cookies.txt (Netscape format) whose login cookies are sent to the sites they are
        for; empty, the default, for none. Browser-sent cookies on a job win over it."""
        return self._db.setting("cookies_file", "")

    @cookies_file.setter
    def cookies_file(self, value: str) -> None:
        value = value.strip()
        if value and not os.path.isfile(value):
            raise ValueError(f"no such file: {value}")
        self._db.set_setting("cookies_file", value)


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
