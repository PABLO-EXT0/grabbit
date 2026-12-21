"""Run queued jobs, a limited number at a time, and publish their progress.

The database is the control channel, so another process can pause or cancel a job:
whoever runs it holds the job's lock file and stops once the status leaves 'running'.
A 'running' job whose lock is free belongs to a dead process and is queued again.
"""

import asyncio
import json
import logging
import os
import re
import shutil
import sqlite3
from contextlib import suppress
from dataclasses import dataclass
from dataclasses import replace as with_fields
from datetime import datetime
from functools import partial
from pathlib import Path
from urllib.parse import urlsplit

import httpx

from .categories import category
from .compress import compress_video, output_suffix
from .cookiefile import CookieJar
from .db import Database, Job
from .errors import describe
from .osutil import find_tool, replace, try_lock
from .pacing import HostPacer, jittered
from .probe import FetchError, parse_retry_after, safe_name
from .ratelimit import TokenBucket
from .rules import find_rule
from .schedule import is_active
from .segmenter import download, part_path, parts_dir, unique_path
from .settings import KEY, SPEED_PRESET_LIMITS, Settings, normalize_host
from .streams.base import StreamError
from .streams.download import download_stream
from .streams.ytdlp import download_link, download_ytdlp, usable

DEFAULT_MAX_JOBS = 3
MAX_CONNECTIONS = 32  # the most segments one file is split into
POLL = 0.25  # how quickly changes made by other processes are noticed
SITE_JOBS = 2  # page downloads (yt-dlp) at once: more soon meets a site's request limit
FINISHED = {"done", "cancelled"}
UNFINISHED = {"queued", "running", "paused"}
WAITING_LINK = ("need", "asked")  # a job's link_state while it can't start yet
LINK_ASK_TIMEOUT = 120.0  # seconds before a link nobody delivered is asked for again
LINK_TRIES = 3
EXPIRED = (401, 403, 404, 410)  # a signed link that stopped working
LIMITED = (429, 503)  # the site asks us to slow down
COMPRESS_FAILED = "Auto-compress failed, kept the original: "  # shown on a done job
COOL_START = 30.0  # seconds a site is left alone after its first limit
COOL_MAX = 600.0
GENTLE_FOR = 120.0  # after a cooldown, starts are spaced this long...
GENTLE_GAP = 5.0  # ...by at least this many seconds
LIMIT_CAP = 200  # a job given up on only after this many limits in a row


def site_of(job: Job) -> str:
    """The site a job belongs to: its page's host, else its file's."""
    return (urlsplit(job.page_url or job.url).hostname or "").lower()


def site_rank(site: str, order: list[str]) -> int:
    """Priority rank of a site given an ordered list of preferred hosts."""
    target = normalize_host(site)
    if target:
        for idx, entry in enumerate(order):
            if normalize_host(entry) == target:
                return idx
    return len(order) + 1000


def _has_page(job: Job) -> bool:
    """A job whose link the browser never sent but whose page it can open again for a new one."""
    return (
        job.link_state == ""
        and job.kind in ("file", "stream")
        and bool(job.page_url)
        and job.page_url != job.url
    )


def rate_limit_of(error: Exception) -> tuple[bool, float | None]:
    """Whether this error is the site asking us to slow down, and its Retry-After if any."""
    status = getattr(error, "status", None)
    retry = getattr(error, "retry_after", None)
    challenge = getattr(error, "challenge", False)
    if isinstance(error, httpx.HTTPStatusError):
        status = error.response.status_code
        retry = parse_retry_after(error.response.headers.get("retry-after"))
        challenge = status == 403 and bool(retry)
    if status in LIMITED or (status == 403 and challenge):
        return True, retry
    if isinstance(error, StreamError) and status is None:
        text = str(error)
        if "HTTP Error 429" in text or "Too Many Requests" in text:
            return True, None
    return False, None


def quality_capable(job: Job) -> bool:
    """Whether the source is a video format whose downloader honors max_height."""
    if job.max_height == 0:
        return False
    if job.kind == "stream":
        return job.url.lower().split("?", 1)[0].endswith((".m3u8", ".mpd"))
    if job.kind == "ytdlp":
        return bool(job.page_url) and category(job.path.name if job.path else job.dest) != "Audio"
    return False


log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Event:
    job_id: int
    status: str
    downloaded: int
    size: int | None
    speed: float = 0.0  # bytes per second
    eta: float | None = None  # seconds
    error: str | None = None
    kind: str = "file"  # for streams, downloaded and size count segments


@dataclass(frozen=True)
class QueueEvent:
    """Something about the queue as a whole, for `subscribe_queue_events`.

    `kind` is "finished" (everything this process ran is done; `action` is the user's
    on-finish choice, which the GUI carries out), "schedule_off" or "schedule_on".
    """

    kind: str
    action: str = "none"


class JobQueue:
    def __init__(
        self,
        db: Database,
        locks: Path,
        *,
        retries: int,
        backoff: float,
        interval: float,
        timeout,
        site_gap: float,
        pacer: HostPacer | None = None,
    ):
        self.db, self.locks = db, locks
        self.retries, self.backoff, self.interval, self.timeout = (
            retries,
            backoff,
            interval,
            timeout,
        )
        self.site_gap = site_gap
        self.pacer = pacer or HostPacer()  # per-host gap, jitter and backoff
        self.cookie_jar = CookieJar()
        self.held = False
        self.now = datetime.now  # replaceable in tests
        self.settings = Settings()
        self._compressed: dict[int, Path] = {}  # finished compress temp files awaiting the swap
        self._raw: str | None = None
        self.bucket = TokenBucket()  # the active profile's cap, for every job
        self.profile_buckets: dict[str, TokenBucket] = {}  # caps a site rule gave some jobs
        self._on_schedule = True
        self._ran = False
        self.queue_subscribers: set[asyncio.Queue] = set()
        self._site_started: dict[str, float] = {}  # site -> loop time its last page download began
        self._site_wait: dict[str, float] = {}  # site -> the jittered gap before its next one
        self._first_reply: dict[int, tuple[str, float]] = {}  # job -> (site, start time)
        self.tasks: dict[int, asyncio.Task] = {}
        self._asked_at: dict[int, float] = {}
        self._cool_until: dict[str, float] = {}  # site -> loop time its cooldown ends
        self._cool_delay: dict[str, float] = {}  # site -> the next cooldown's length
        self._gentle_until: dict[str, float] = {}  # site -> until when starts are spaced out
        self._site_last: dict[str, float] = {}  # site -> loop time of its last start
        self._limited: dict[int, int] = {}  # job -> limits met in a row
        self.subscribers: set[asyncio.Queue] = set()
        self._wake = asyncio.Event()
        self._scheduler: asyncio.Task | None = None

    @property
    def max_jobs(self) -> int:
        return int(self.db.setting("max_jobs", str(DEFAULT_MAX_JOBS)))

    # --- settings, schedule

    def refresh_settings(self) -> None:
        """Pick up settings saved by this or another process and apply the speed caps."""
        raw = self.db.setting(KEY, "")
        if raw == self._raw:
            return
        self._raw = raw
        self.settings = Settings.from_json(raw) if raw else Settings()
        limit = self.settings.profile().limit
        preset_limit = SPEED_PRESET_LIMITS.get(self.settings.speed_preset, 0)
        if preset_limit > 0:
            limit = min(limit, preset_limit) if limit > 0 else preset_limit
        self.bucket.set_rate(limit)
        for profile in self.settings.profiles:
            bucket = self.profile_buckets.setdefault(profile.name, TokenBucket())
            bucket.set_rate(profile.limit)

    def limiters(self, job: Job) -> tuple[TokenBucket, ...]:
        extra = self.profile_buckets.get(job.speed_profile or "")
        return (self.bucket, extra) if extra else (self.bucket,)

    @property
    def blocked(self) -> bool:
        """Nothing may start: held by the user, or outside the schedule."""
        return self.held or not self._on_schedule

    def _check_schedule(self) -> None:
        active = is_active(self.settings.schedule, self.now())
        if active != self._on_schedule:
            self._on_schedule = active
            self._publish_queue(QueueEvent("schedule_on" if active else "schedule_off"))

    def _check_finished(self) -> None:
        if (
            self._ran
            and not self.tasks
            and not self.db.list("queued")
            and not self.db.list("paused")
        ):
            self._ran = False
            self._publish_queue(QueueEvent("finished", self.settings.on_queue_finish))

    # --- lifecycle

    def start(self) -> None:
        self._scheduler = self._scheduler or asyncio.create_task(self._schedule())

    async def close(self) -> None:
        """Stop; jobs that were running go back to 'queued' for the next start."""
        if self._scheduler:
            self._scheduler.cancel()
            await asyncio.wait([self._scheduler])
            self._scheduler = None
        for job_id in list(self.tasks):
            await self._stop(job_id)

    async def wait_idle(self) -> None:
        """Return once nothing runs here and nothing is waiting to run."""
        while self.tasks or self.db.list("queued"):
            if self._scheduler is None or self._scheduler.done():
                raise RuntimeError("the queue is not running")
            await asyncio.sleep(0.02)

    # --- control

    def hold(self, held: bool) -> None:
        """While held, nothing downloads: running jobs go back to waiting in the queue."""
        self.held = held
        self._wake.set()

    async def pause(self, job_id: int) -> None:
        self._transition(job_id, "paused", {"queued", "running"})
        if not await self._stop(job_id):
            self.emit(job_id)

    async def pause_many(self, job_ids: list[int]) -> int:
        paused = 0
        for job_id in dict.fromkeys(job_ids):
            try:
                job = self.db.get(job_id)
            except KeyError:
                continue
            if job.status not in {"queued", "running"}:
                continue
            try:
                await self.pause(job_id)
                paused += 1
            except (ValueError, KeyError):
                continue
        return paused

    def resume(self, job_id: int) -> None:
        self.recover()
        self._transition(job_id, "queued", {"queued", "paused", "failed"}, error=None)
        self.emit(job_id)
        self._wake.set()

    def resume_many(self, job_ids: list[int]) -> int:
        self.recover()
        resumed = 0
        for job_id in dict.fromkeys(job_ids):
            try:
                job = self.db.get(job_id)
            except KeyError:
                continue
            if job.status not in {"paused", "failed"}:
                continue
            try:
                self.resume(job_id)
                resumed += 1
            except (ValueError, KeyError):
                continue
        return resumed

    async def resume_only_site(self, site: str) -> tuple[int, int]:
        target = normalize_host(site)
        resumed = 0
        paused = 0
        for job in self.db.list():
            job_host = normalize_host(site_of(job))
            if job_host == target and job.status == "paused":
                try:
                    self.resume(job.id)
                    resumed += 1
                except (ValueError, KeyError):
                    continue
            elif job_host != target and job.status in {"queued", "running"}:
                try:
                    await self.pause(job.id)
                    paused += 1
                except (ValueError, KeyError):
                    continue
        return resumed, paused

    async def pause_except_site(self, site: str) -> int:
        target = normalize_host(site)
        paused = 0
        for job in self.db.list():
            if normalize_host(site_of(job)) != target and job.status in {"queued", "running"}:
                try:
                    await self.pause(job.id)
                    paused += 1
                except (ValueError, KeyError):
                    continue
        return paused

    def retry_failed(self) -> int:
        self.recover()
        retried = 0
        for job in self.db.list("failed"):
            try:
                self.resume(job.id)
                retried += 1
            except (ValueError, KeyError):
                continue
        return retried

    def site_limit(self, site: str) -> int | None:
        """Per-site concurrency limit: override, matching SiteRule, default_site_jobs, or None."""
        norm = normalize_host(site)
        if not norm:
            return self.settings.default_site_jobs or None
        if norm in self.settings.site_concurrency:
            return self.settings.site_concurrency[norm]
        rule = find_rule(self.settings.site_rules, f"https://{norm}/")
        if rule is not None and rule.max_concurrent is not None:
            return rule.max_concurrent
        return self.settings.default_site_jobs or None

    def host_pacing_snapshot(self) -> list[dict]:
        order = [normalize_host(h) for h in self.settings.site_order if normalize_host(h)]
        priority_map = {host: idx for idx, host in enumerate(order)}
        buckets: dict[str, dict] = {}
        raw_sites: dict[str, set[str]] = {}

        def ensure(host: str) -> dict:
            if host not in buckets:
                buckets[host] = {
                    "host": host,
                    "cooldown_left": 0.0,
                    "active": 0,
                    "queued": 0,
                    "paused": 0,
                    "failed": 0,
                    "priority": priority_map.get(host),
                    "max_concurrent": self.site_limit(host),
                }
                raw_sites[host] = set()
            return buckets[host]

        status_key = {
            "running": "active",
            "queued": "queued",
            "paused": "paused",
            "failed": "failed",
        }
        for job in self.db.list():
            key = status_key.get(job.status)
            if key is None:
                continue
            raw = site_of(job)
            host = normalize_host(raw)
            if not host:
                continue
            ensure(host)[key] += 1
            if raw:
                raw_sites[host].add(raw)

        for raw in list(self._cool_until):
            cd = self.cooldown_left(raw)
            if cd > 0:
                host = normalize_host(raw)
                if not host:
                    continue
                ensure(host)
                raw_sites[host].add(raw)

        for host, entry in buckets.items():
            candidates = raw_sites[host] | {host}
            entry["cooldown_left"] = max((self.cooldown_left(s) for s in candidates), default=0.0)

        return sorted(buckets.values(), key=lambda e: (site_rank(e["host"], order), e["host"]))

    def use_ytdlp(self, job_id: int) -> None:
        """Queue a failed stream again, this time for yt-dlp to fetch from its web page."""
        lock = self._lock(job_id)
        if lock is None:
            raise ValueError(f"job {job_id} is busy")
        with lock:
            if not usable(self.db.get(job_id)):
                raise ValueError(f"yt-dlp can't be used for job {job_id}")
            self._transition(
                job_id, "queued", {"failed"}, kind="ytdlp", error=None, size=None, downloaded=0
            )
            self._discard(job_id)
        self.emit(job_id)
        self._wake.set()

    async def cancel(self, job_id: int, error: str | None = None) -> None:
        extra = {"error": error} if error else {}
        self._transition(job_id, "cancelled", {"queued", "running", "paused", "failed"}, **extra)
        if await self._stop(job_id):
            return
        if lock := self._lock(job_id):  # else its runner cleans up when it notices
            with lock:
                self._discard(job_id)
        self.emit(job_id)

    def redownload(self, job_id: int) -> None:
        """Queue an ended job again, from scratch."""
        lock = self._lock(job_id)
        if lock is None:
            raise ValueError(f"job {job_id} is busy")
        with lock:
            fresh = dict(size=None, downloaded=0, etag=None, last_modified=None, error=None)
            self._transition(job_id, "queued", {"done", "failed", "cancelled"}, **fresh)
            self._discard(job_id)  # forgets the old path, so a new name is chosen
        self.emit(job_id)
        self._wake.set()

    def change_quality(self, job_id: int, max_height: int | None) -> None:
        """Change quality only on a pristine queued stream/page job.

        The per-job lock is shared with the scheduler, so a queue claim and this update
        cannot pass each other. The transaction rechecks the state before changing it.
        """
        lock = self._lock(job_id)
        if lock is None:
            raise ValueError(f"job {job_id} is busy")
        with lock, self.db.transaction():
            job = self.db.get(job_id)
            if not quality_capable(job):
                raise ValueError("quality can only be changed for a queued video source")
            if job.status != "queued" or job.path or job.downloaded or self.db.segments(job_id):
                raise ValueError("quality can't be changed after this job has started")
            self.db.update(job_id, max_height=max_height)
        self.emit(job_id)
        self._wake.set()

    def set_segments(self, job_id: int, segments: int) -> None:
        """Change the connection count of a queued or paused job that has not started.

        Same guard as change_quality: once any byte, file or split exists, the count is fixed.
        """
        lock = self._lock(job_id)
        if lock is None:
            raise ValueError(f"job {job_id} is busy")
        with lock, self.db.transaction():
            job = self.db.get(job_id)
            if job.status not in {"queued", "paused"} or job.path or job.downloaded:
                raise ValueError("connections can't be changed after this job has started")
            if self.db.segments(job_id):
                raise ValueError("connections can't be changed after this job has started")
            self.db.update(job_id, segments=max(1, min(int(segments), MAX_CONNECTIONS)))
        self.emit(job_id)
        self._wake.set()

    def rename(self, job_id: int, name: str) -> None:
        """Give a finished download's file a new name in the same folder, keeping its type."""
        job = self.db.get(job_id)
        if job.status != "done" or not job.path:
            raise ValueError("only a finished download can be renamed")
        name = safe_name(name)
        if not name:
            raise ValueError("that name can't be used")
        if not name.lower().endswith(job.path.suffix.lower()):
            name = safe_name(name + job.path.suffix)
        target = job.path.with_name(name)
        if target == job.path:
            return
        if os.path.lexists(target) or str(target) in self.db.claimed_paths(job_id):
            raise ValueError(f"{target.name} already exists")
        if self._shared(job):
            raise ValueError("another download in the list uses this file")
        os.rename(job.path, target)
        self.db.update(job_id, path=target)
        self.emit(job_id)

    def _shared(self, job: Job) -> bool:
        return any(other.id != job.id and other.path == job.path for other in self.db.list())

    async def check_files(self) -> set[int]:
        """Compare the jobs with the disk; return the finished jobs whose file is gone.

        An unfinished job whose .part file was deleted is cancelled (on Linux its writer would
        otherwise go on filling the unlinked file). A finished job is kept, since an unplugged
        drive looks the same; the caller decides what to show, and it clears itself on return.
        """
        jobs = [j for j in self.db.list() if j.path and j.status in {"done", *UNFINISHED}]
        wanted = [(j.id, j.path if j.status == "done" else part_path(j.path)) for j in jobs]
        gone = await asyncio.to_thread(lambda: {i for i, p in wanted if not os.path.lexists(p)})
        missing = set()
        for job in jobs:
            if job.id not in gone:
                continue
            if job.status == "done":
                missing.add(job.id)
                continue
            try:
                await self.cancel(job.id, "file deleted")
            except ValueError:  # it finished or was cancelled in the meantime
                continue
            log.info("job %s cancelled: its file was deleted", job.id)
        return missing

    async def remove(self, job_id: int, delete_file: bool = False) -> None:
        if self.db.get(job_id).status not in FINISHED:
            try:
                await self.cancel(job_id)
            except ValueError:  # it may have finished in the meantime
                if self.db.get(job_id).status not in FINISHED:
                    raise
        for _ in range(40):  # another process lets go once it notices the cancellation
            if lock := self._lock(job_id):
                break
            await asyncio.sleep(POLL)
        else:
            raise ValueError(f"job {job_id} is busy")
        with lock:
            job = self.db.get(job_id)
            if job.status == "cancelled":  # a done job's path stays
                self._discard(job_id)
            elif delete_file and job.status == "done" and job.path and not self._shared(job):
                job.path.unlink(missing_ok=True)  # if it can't be deleted, the entry stays
            self.db.delete(job_id)
        log.info("job %s removed", job_id)

    def _transition(self, job_id: int, status: str, allowed: set[str], **fields) -> None:
        with self.db.transaction():
            current = self.db.get(job_id).status
            if current not in allowed:
                raise ValueError(f"job {job_id} is {current}")
            self.db.update(job_id, status=status, **fields)

    async def _stop(self, job_id: int) -> bool:
        task = self.tasks.get(job_id)
        if not task:
            return False
        task.cancel()
        await asyncio.wait([task])
        return True

    def _discard(self, job_id: int) -> None:
        job = self.db.get(job_id)
        if job.path:
            part_path(job.path).unlink(missing_ok=True)
            _remove_parts(job)
        self.db.save_segments(job_id, [])
        self.db.update(job_id, path=None)

    # --- scheduling

    def recover(self) -> None:
        """Queue again the 'running' jobs that no live process is working on."""
        for job in self.db.list("running"):
            if job.id not in self.tasks and (lock := self._lock(job.id)):
                with lock:
                    self.db.update(job.id, only_if="running", status="queued")

    def _lock(self, job_id: int):
        return try_lock(self.locks / f"{job_id}.lock")

    async def _schedule(self) -> None:
        while True:
            self._wake.clear()
            try:
                self._tick()
            except sqlite3.OperationalError:  # e.g. database busy; try again shortly
                log.warning("queue tick failed", exc_info=True)
            with suppress(TimeoutError):
                await asyncio.wait_for(self._wake.wait(), POLL)

    def _tick(self) -> None:
        self.refresh_settings()
        self._check_schedule()
        for job_id, task in self.tasks.items():
            if (self.blocked or self.db.get(job_id).status != "running") and not task.cancelling():
                task.cancel()
        self.recover()
        while claimed := self._claim():
            job, lock = claimed
            task = asyncio.create_task(self._run(job, lock))
            self.tasks[job.id] = task
            # A callback, not `finally`: it also runs for a task cancelled before it started.
            task.add_done_callback(partial(self._finished, job.id, lock))
            self.emit(job.id)
        if not self.blocked:
            self._check_finished()

    def _claim(self):
        if self.blocked:
            return None
        now = asyncio.get_running_loop().time()
        with self.db.transaction():
            # Counted in the database, so the limits hold across processes.
            running = self.db.list("running")
            if len(running) >= self.max_jobs:
                return None
            self.pacer.base_gap = self._pace_gap()
            per_site: dict[str, int] = {}
            per_host: dict[str, int] = {}
            page_sites: dict[str, int] = {}
            for other in running:
                other_site = site_of(other)
                per_site[other_site] = per_site.get(other_site, 0) + 1
                other_host = normalize_host(other_site)
                per_host[other_host] = per_host.get(other_host, 0) + 1
                if other.kind == "ytdlp":
                    page_sites[other_site] = page_sites.get(other_site, 0) + 1
            queued = sorted(
                self.db.list("queued"),
                key=lambda j: (site_rank(site_of(j), self.settings.site_order), j.id),
            )
            for job in queued:
                if job.link_state in WAITING_LINK:
                    continue
                site = site_of(job)
                if (limit := self.site_limit(site)) is not None and per_host.get(
                    normalize_host(site), 0
                ) >= limit:
                    continue
                if job.kind == "ytdlp" and not self._page_site_free(site, page_sites, now):
                    continue
                if (cap := self.pacer.cap(site)) and per_site.get(site, 0) >= cap:
                    continue  # a site being backed off gets one transfer at a time
                if not self._site_ready(site, now):
                    continue
                if job.id not in self.tasks and (lock := self._lock(job.id)):
                    self.db.update(job.id, status="running", error=None)
                    self._site_last[site] = now
                    self.pacer.started(site, now)
                    self._first_reply[job.id] = (site, now)
                    if job.kind == "ytdlp":
                        self._site_started[site] = now
                        self._site_wait[site] = jittered(self.site_gap, self.pacer.rng)
                    return job, lock
        return None

    def _pace_gap(self) -> float:
        try:
            return max(0.0, float(self.db.setting("pace_gap", "0")))
        except ValueError:
            return 0.0

    def _page_site_free(self, site: str, running: dict[str, int], now: float) -> bool:
        """Page downloads (yt-dlp) are limited per site, not across all sites."""
        limit = self.site_limit(site)
        if limit is not None and running.get(site, 0) >= limit:
            return False
        gap = self._site_wait.get(site, self.site_gap)
        return now - self._site_started.get(site, float("-inf")) >= gap

    def cookie_file(self) -> str:
        return self.db.setting("cookies_file", "")

    def _with_cookies(self, job: Job) -> Job:
        """The job with the login cookies of the cookies.txt that match its address, if the
        browser sent none. They reach only the job's own host: probe.scoped drops them elsewhere."""
        path = self.cookie_file()
        if not path or any(k.lower() == "cookie" for k in job.headers):
            return job
        header = self.cookie_jar.header(path, job.url)
        return with_fields(job, headers={**job.headers, "Cookie": header}) if header else job

    def _replied(self, site: str, seconds: float) -> None:
        if self.pacer.reply(site, seconds):
            log.info("site %s answers slowly: pacing requests", site)

    # --- sites that ask us to slow down

    @staticmethod
    def _time() -> float:
        return asyncio.get_running_loop().time()

    def cooldown_left(self, site: str) -> float:
        """Seconds until this site may be asked for anything again (0 when it isn't cooling)."""
        try:
            return max(0.0, self._cool_until.get(site, 0.0) - self._time())
        except RuntimeError:  # no loop running
            return 0.0

    def site_limited(self, site: str, retry_after: float | None = None) -> float:
        """The site said to slow down: wait Retry-After, else 30 s doubling to 10 min."""
        now = self._time()
        delay = self._cool_delay.get(site, COOL_START)
        wait = min(max(retry_after, 1.0), COOL_MAX * 6) if retry_after else delay
        self._cool_until[site] = max(self._cool_until.get(site, 0.0), now + wait)
        self._cool_delay[site] = min(max(delay, wait) * 2, COOL_MAX)
        self._gentle_until[site] = self._cool_until[site] + GENTLE_FOR
        self.pacer.limited(site, now, retry_after)
        log.warning("site %s is rate-limiting: pausing %.0f s", site, wait)
        return wait

    def site_ok(self, site: str) -> None:
        """A download from this site worked: the next limit starts from the short wait again."""
        self._cool_delay.pop(site, None)

    def _site_ready(self, site: str, now: float) -> bool:
        if now < self._cool_until.get(site, 0.0):
            return False
        if not self.pacer.ready(site, now):
            return False
        if now < self._gentle_until.get(site, 0.0):
            return now - self._site_last.get(site, float("-inf")) >= GENTLE_GAP
        return True

    # --- links the browser finds at download time

    def links_wanted(self) -> list[Job]:
        """The waiting jobs the browser is to find a link for: the ones already asked and as many
        more as there are free slots (running + asked + linked-but-not-started <= max_jobs)."""
        if self.blocked:
            return []
        now = asyncio.get_running_loop().time()
        with self.db.transaction():
            queued = self.db.list("queued")
            running = len(self.db.list("running"))
            asked = []
            for job in queued:
                if job.link_state != "asked":
                    continue
                if self.cooldown_left(site_of(job)):  # leave the site alone; ask again later
                    self.db.update(job.id, link_state="need")
                    self._asked_at.pop(job.id, None)
                    continue
                if now - self._asked_at.get(job.id, float("-inf")) > LINK_ASK_TIMEOUT:
                    self.db.update(job.id, status="queued", link_state="need")
                    self._asked_at.pop(job.id, None)
                    job.link_state = "need"
                else:
                    asked.append(job)
            ready = sum(j.link_state == "have" and j.id not in self.tasks for j in queued)
            free = self.max_jobs - running - len(asked) - ready
            busy: dict[str, int] = {}
            for j in [*asked, *(j for j in queued if j.link_state == "have")]:
                busy[site_of(j)] = busy.get(site_of(j), 0) + 1
            for j in self.db.list("running"):
                busy[site_of(j)] = busy.get(site_of(j), 0) + 1
            need = [
                j for j in queued if j.link_state == "need" and self._site_ready(site_of(j), now)
            ]
            for job in need:
                if free <= 0:
                    break
                site = site_of(job)
                if (cap := self.pacer.cap(site)) and busy.get(site, 0) >= cap:
                    continue  # a backed-off site is asked for one link at a time
                busy[site] = busy.get(site, 0) + 1
                free -= 1
                self.db.update(job.id, link_state="asked")
                self._asked_at[job.id] = now
                asked.append(job)
        for job in asked:
            self.emit(job.id)
        return asked

    def attach_link(self, job_id: int, url: str, headers: dict[str, str]) -> None:
        with self.db.transaction():
            job = self.db.get(job_id)
            if job.link_state not in WAITING_LINK:
                raise ValueError(f"job {job_id} is not waiting for a link")
            self.db.update(
                job_id, url=url, headers=json.dumps({**job.headers, **headers}), link_state="have"
            )
            if (asked := self._asked_at.pop(job_id, None)) is not None:
                self._replied(site_of(job), self._time() - asked)  # how long the site made us wait
        self.emit(job_id)
        self._wake.set()

    def link_failed(
        self,
        job_id: int,
        error: str,
        *,
        rate_limited: bool = False,
        retry_after: float | None = None,
    ) -> None:
        with self.db.transaction():
            job = self.db.get(job_id)
            if job.link_state not in WAITING_LINK:
                return
            if rate_limited:  # the site is busy, not the link bad: wait, don't count a failure
                self._asked_at.pop(job_id, None)
                self.site_limited(site_of(job), retry_after)
                self.db.update(job_id, link_state="need")
                self.emit(job_id)
                return
            tries = job.link_tries + 1
            self._asked_at.pop(job_id, None)
            if tries >= LINK_TRIES:
                message = describe_link(error)
                self.db.update(
                    job_id, link_state="", link_tries=tries, status="failed", error=message
                )
            else:
                self.db.update(job_id, link_state="need", link_tries=tries)
        self.emit(job_id)

    def _link_expired(self, job: Job, error: Exception) -> bool:
        """Put a browser-linked job back to waiting when its link stopped working."""
        text = str(error).lower()
        if rate_limit_of(error)[0] or any(
            word in text for word in ("not a bot", "sign in", "log in", "captcha", "challenge")
        ):
            return False  # a bot check is never cured by asking the browser again
        status = getattr(error, "status", None)
        if isinstance(error, httpx.HTTPStatusError):
            status = error.response.status_code
        if status is None and isinstance(error, StreamError):  # a stream tool names it in words
            found = re.search(r"HTTP(?: Error)? (\d{3})", str(error))
            status = int(found.group(1)) if found else None
        if status not in EXPIRED or job.link_tries >= LINK_TRIES:
            return False
        if job.link_state != "have" and not _has_page(job):
            return False
        self.db.update(
            job.id,
            only_if="running",
            status="queued",
            link_state="need",
            link_tries=job.link_tries + 1,
            error=None,
        )
        log.info("job %s: link expired (HTTP %s), asking the browser again", job.id, status)
        return True

    def _requeue_limited(self, job: Job, error: Exception) -> bool:
        """The site is rate-limiting: queue the job again after a cooldown instead of failing it."""
        limited, retry = rate_limit_of(error)
        if not limited:
            return False
        count = self._limited.get(job.id, 0) + 1
        if count > LIMIT_CAP:
            return False
        self._limited[job.id] = count
        self.site_limited(site_of(job), retry)
        fields = {"link_state": "need"} if job.link_state == "have" else {}
        self.db.update(job.id, only_if="running", status="queued", error=None, **fields)
        return True

    async def _run(self, job: Job, lock) -> None:
        log.info("job %s started (%s)", job.id, job.kind)
        job = self._with_cookies(job)
        limits = httpx.Limits(max_connections=None, max_keepalive_connections=None)
        try:
            async with httpx.AsyncClient(timeout=self.timeout, limits=limits) as client:
                engines = {
                    "file": download,
                    "stream": download_stream,
                    "ytdlp": download_ytdlp,
                    "link": download_link,
                }
                engine = engines[job.kind]
                extra = {"limiters": self.limiters(job)} if job.kind == "file" else {}
                await engine(
                    self.db,
                    job,
                    client,
                    retries=self.retries,
                    backoff=self.backoff,
                    interval=self.interval,
                    report=partial(self._progress, job.id, job.kind),
                    **extra,
                )
            note = await self._compress(job.id)
            self._complete(job.id)
            if note:  # shown in the job's status line, like any other job message
                self.db.update(job.id, only_if="done", error=note)
        except Exception as error:
            self._drop_compressed(job.id)  # whatever went wrong, the job must not stay 'running'
            expected = isinstance(error, (httpx.HTTPError, FetchError, StreamError, OSError))
            log.warning("job %s failed: %r", job.id, error, exc_info=not expected)
            current = self.db.get(job.id)  # the engine may have chosen the file by now
            if self._requeue_limited(current, error):
                self.emit(job.id)
                return
            if self._link_expired(current, error):
                self.emit(job.id)
                return
            folder = os.path.dirname(current.path or current.dest)
            message = describe(error, folder)
            self.db.update(job.id, only_if="running", status="failed", error=message)
        # Whoever sees 'done' or 'failed' may act on the job at once, before `_finished` runs.
        if self.db.get(job.id).status in ("done", "failed"):
            lock.close()

    async def _compress(self, job_id: int) -> str:
        """Shrink the finished file before it is renamed; never fails the download.

        Returns a message for the user when compression failed (the original is kept), else "".
        """
        preset = self.settings.compress
        if preset == "off" or not self.settings.compress_after_download:
            return ""
        try:
            job = self.db.get(job_id)
            if job.status != "running" or not job.path:
                return ""
            ffmpeg = find_tool(os.environ.get("GRABBIT_FFMPEG", "ffmpeg"))
            if not ffmpeg:
                log.warning("job %s: compression failed, ffmpeg is not installed", job_id)
                return COMPRESS_FAILED + "ffmpeg is not installed"
            src = part_path(job.path)
            if not src.is_file():
                return ""
            log.info("job %s compressing (%s): %s", job_id, preset, job.path)
            result = await compress_video(src, preset, ffmpeg)
            if result.status == "failed":
                log.warning(
                    "job %s: compression failed, kept the original: %s", job_id, result.reason
                )
                return COMPRESS_FAILED + result.reason
            log.info("job %s compression %s: %s", job_id, result.status, result)
            if result.output:
                self._compressed[job_id] = result.output
            return ""
        except asyncio.CancelledError:
            raise
        except Exception as error:
            log.warning("job %s: compression error, kept the original: %r", job_id, error)
            return COMPRESS_FAILED + repr(error)[:200]

    def _drop_compressed(self, job_id: int) -> None:
        smaller = self._compressed.pop(job_id, None)
        if smaller:
            with suppress(OSError):
                smaller.unlink()

    def _complete(self, job_id: int) -> None:
        with self.db.transaction():
            job = self.db.get(job_id)
            if job.status != "running":  # paused or cancelled at the last moment
                return
            path = job.path
            if os.path.lexists(path):  # appeared while we were downloading
                path = unique_path(path, self.db.claimed_paths(job_id))
            part = part_path(job.path)
            smaller = self._compressed.pop(job_id, None)
            if smaller and smaller.is_file():
                suffix = output_suffix(path)  # the data is MP4 or MKV, never the source's format
                if path.suffix.lower() != suffix:
                    path = unique_path(
                        path.with_suffix(suffix), self.db.claimed_paths(job_id) | {str(path)}
                    )
                replace(smaller, part)  # the swap: the original is untouched until here
                if job.kind == "file":  # streams count segments, not bytes
                    size = part.stat().st_size
                    self.db.update(job_id, size=size, downloaded=size)
            replace(part, path)
            self.db.update(job_id, status="done", path=path)
            if job.dedupe:  # only jobs added with dedupe are remembered as finished
                self.db.mark_finished(job.page_url)
        log.info("job %s done: %s", job_id, path)
        self.site_ok(site_of(job))
        self._first_reply.pop(job_id, None)
        self._limited.pop(job_id, None)
        self._ran = True
        _remove_parts(job)

    def _finished(self, job_id: int, lock, task: asyncio.Task) -> None:
        try:
            status = self.db.get(job_id).status
            if status == "running":  # interrupted by close()
                self.db.update(job_id, status="queued")
            elif status == "cancelled":
                self._discard(job_id)
            self.emit(job_id)
        finally:
            self._first_reply.pop(job_id, None)
            self._drop_compressed(job_id)
            lock.close()
            del self.tasks[job_id]
            self._wake.set()

    # --- events

    def emit(self, job_id: int) -> None:
        if self.subscribers:
            job = self.db.get(job_id)
            self._publish(
                Event(
                    job.id,
                    job.status,
                    job.downloaded,
                    job.size,
                    error=job.error,
                    kind=job.kind,
                )
            )

    def _progress(
        self,
        job_id: int,
        kind: str,
        done: int,
        size: int | None,
        speed: float,
        eta: float | None = None,
    ) -> None:
        if eta is None and kind != "stream" and size is not None and speed > 0:
            eta = (size - done) / speed
        if done > 0 and (first := self._first_reply.pop(job_id, None)):
            self._replied(first[0], self._time() - first[1])  # time to the first byte
        self._publish(Event(job_id, "running", done, size, speed, eta, kind=kind))

    def _publish_queue(self, event: QueueEvent) -> None:
        for queue in self.queue_subscribers:
            if queue.full():
                queue.get_nowait()
            queue.put_nowait(event)

    def _publish(self, event: Event) -> None:
        for queue in self.subscribers:
            if queue.full():  # a slow subscriber loses the oldest event, never the newest
                queue.get_nowait()
            queue.put_nowait(event)


def _remove_parts(job: Job) -> None:
    # Only stream jobs own such a folder; next to a plain file it would be the user's.
    if job.kind != "file":
        shutil.rmtree(parts_dir(job.path), ignore_errors=True)


def describe_link(error: str) -> str:
    return ("The browser could not get this video's link" + (f": {error}" if error else ""))[:300]
