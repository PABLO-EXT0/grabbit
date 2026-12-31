"""Run queued jobs, a limited number at a time, and publish their progress.

The database is the control channel, so another process can pause or cancel a job:
whoever runs it holds the job's lock file and stops once the status leaves 'running'.
A 'running' job whose lock is free belongs to a dead process and is queued again.
"""

import asyncio
import heapq
import json
import logging
import os
import random
import re
import shutil
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from dataclasses import replace as with_fields
from datetime import datetime
from functools import lru_cache, partial
from pathlib import Path

import httpx

from .categories import category
from .cookiefile import CookieJar
from .db import Database, Job, host_name
from .errors import describe
from .osutil import replace, try_lock
from .pacing import HostPacer, jittered
from .probe import FetchError, parse_retry_after, safe_name, scoped
from .ratelimit import TokenBucket
from .rules import find_rule
from .schedule import is_active
from .segmenter import download, part_path, parts_dir, unique_path
from .settings import KEY, Settings, normalize_host
from .sitepace import SitePaces
from .streams.base import StreamError
from .streams.download import download_stream
from .streams.ytdlp import download_link, download_ytdlp, usable
from .torrent import Engine, Halted, Store, delete_files, read_magnet
from .underpass import Underpass

DEFAULT_MAX_JOBS = 3
MAX_CONNECTIONS = 32  # the most segments one file is split into
POLL = 0.25  # how quickly changes made by other processes are noticed
SITE_JOBS = 2  # page downloads (yt-dlp) at once: more soon meets a site's request limit
FINISHED = {"done", "cancelled"}
UNFINISHED = {"queued", "running", "paused"}
WAITING_LINK = ("need", "asked")  # a job's link_state while it can't start yet
LINK_ASK_TIMEOUT = 120.0  # seconds before a link nobody delivered is asked for again
LINK_TRIES = 3
LINKS_AHEAD = 3  # links found before a slot is free, so a finished download is followed at once
LINKS_AT_ONCE = 4  # asked for and not yet answered: more would only wait in the browser
LINK_SILENCE = 300.0  # seconds without the extension before an expired link is given up on
LINK_RETRY_GAP = 30.0  # before a video's second retry, doubling; the first goes behind the others
BROWSER_GONE = 90.0  # a browser not heard from this long leaves its videos to another
LINK_STRIKES = 5  # this many dead or unfound links from a site in a row: give it a break
DB_WAIT = 30.0  # seconds nothing starts after the database could not be written
EXPIRED = (401, 403, 404, 410)  # a signed link that stopped working
LIMITED = (429, 503)  # the site asks us to slow down
COOL_START = 30.0  # seconds a site is left alone after its first limit
COOL_MAX = 600.0
GENTLE_FOR = 120.0  # after a cooldown, starts are spaced this long...
GENTLE_GAP = 5.0  # ...by at least this many seconds
LIMIT_CAP = 200  # a job given up on only after this many limits in a row
REFUSED_TRIES = 60  # refused links that don't count against a video while its site refuses all
STAND_IN_SIZE = 697_654  # bytes of a short clip a site sends in place of the video asked for
STAND_IN_TRIES = 6
STAND_IN = "The site kept sending a placeholder clip instead of the video: press Resume later."


_host = lru_cache(maxsize=65536)(host_name)  # asked for every job, many times a second


def site_of(job: Job) -> str:
    """The site a job belongs to: its page's host, else its file's."""
    return _host(job.page_url or job.url)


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


FILE_MISSING = "The partial file is missing: press Resume to download it again."
FOLDER_MISSING = (
    "The download folder is missing (a drive or share that is away?). "
    "Bring it back and press Resume."
)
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
    on-finish choice, which the GUI carries out), "schedule_off", "schedule_on" or
    "database_error" (`message` says what; the queue waits until it can save again).
    """

    kind: str
    action: str = "none"
    message: str = ""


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
        vpn: Underpass | None = None,
        torrents: Engine | None = None,
    ):
        self.db, self.locks = db, locks
        self.retries, self.backoff, self.interval, self.timeout = (
            retries,
            backoff,
            interval,
            timeout,
        )
        self.site_gap = site_gap
        self.vpn = vpn or Underpass()
        self.torrents = torrents or Engine(Store(locks.with_suffix(".torrents")), self.vpn.device)
        self._torrent_jobs: set[int] = set()  # running ones
        self._torrent_mode = False
        self.pacer = pacer or HostPacer()  # per-host gap, jitter and backoff
        self.paces = SitePaces(db)  # the gap each refusing site has put up with, kept
        self._refusals: dict[str, int] = {}  # site -> 403s in a row
        self._refused_tries: dict[int, int] = {}  # job -> refusals not counted against it
        self._stand_ins: dict[int, int] = {}  # job -> placeholder clips received for it
        self.cookie_jar = CookieJar()
        self.held = False
        self.now = datetime.now  # replaceable in tests
        self.settings = Settings()
        # Set by the manager: compress a finished job, and whether that is still going on.
        self.compress_job = None
        self.compressing = lambda: False
        self._unsaved: dict[int, str] = {}  # job -> a failure the database could not take
        self._db_wait = 0.0  # loop time until which nothing starts after such a failure
        self._contact = float("-inf")  # loop time the browser extension was last heard from
        self._listening: float | None = None  # loop time its silence was first asked about
        self._waiting_since: dict[int, float] = {}  # job -> waiting for a fresh link since
        self._link_errors: dict[int, str] = {}  # job -> why its link stopped working
        # Several browsers (or profiles) can have the extension: each gets its own videos.
        self._queued_by: dict[int, str] = {}  # job -> the browser that queued it
        self._asked_of: dict[int, str] = {}  # job -> the browser now finding its link
        self._seen: dict[str, float] = {}  # browser -> loop time it last asked for work
        self._retry_at: dict[int, float] = {}  # job -> loop time before which it isn't asked again
        self._troubled: set[int] = set()  # asked for in vain: the others are asked for first
        self._misses: dict[str, int] = {}  # site -> links in a row the browser could not find
        self._expiries: dict[str, int] = {}  # site -> links in a row that did not work
        self._raw: str | None = None
        self.bucket = TokenBucket()  # the active profile's cap, for every job
        self.profile_buckets: dict[str, TokenBucket] = {}  # caps a site rule gave some jobs
        self.job_buckets: dict[int, TokenBucket] = {}  # each job's own cap, changed live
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
        # A refused page read stops more page reads only, never the downloads that have a link.
        self._page_cool: dict[str, float] = {}  # site -> loop time its pages may be read again
        self._page_delay: dict[str, float] = {}  # site -> the next such break's length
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
        self.bucket.set_rate(self.settings.limit())
        for profile in self.settings.profiles:
            bucket = self.profile_buckets.setdefault(profile.name, TokenBucket())
            bucket.set_rate(profile.limit)

    def limiters(self, job: Job) -> tuple[TokenBucket, ...]:
        extra = self.profile_buckets.get(job.speed_profile or "")
        own = self.job_buckets.setdefault(job.id, TokenBucket())
        return (self.bucket, extra, own) if extra else (self.bucket, own)

    def job_limit(self, job_id: int) -> int:
        bucket = self.job_buckets.get(job_id)
        return bucket.rate if bucket else 0

    def set_job_limit(self, job_id: int, limit: int) -> None:
        """Cap one download's speed (0: no cap of its own), also while it runs. It holds
        until the download ends or Grabbit is closed."""
        job = self.db.get(job_id)
        if job.status in FINISHED:
            raise ValueError(f"job {job_id} is {job.status}")
        self.job_buckets.setdefault(job_id, TokenBucket()).set_rate(limit)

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
            and not self.compressing()
            and not self.db.exists("queued", "paused")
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
        while self.tasks or self.db.exists("queued"):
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
        # The waiting ones are written down together and before anything is awaited: pausing
        # hundreds one by one kept the window still, and the queue must not start the next one.
        paused = []
        with self.db.transaction():
            for job_id in dict.fromkeys(job_ids):
                try:
                    job = self.db.get(job_id)
                except KeyError:
                    continue
                if job.status in {"queued", "running"}:
                    self.db.update(job_id, status="paused")
                    paused.append(job_id)
        for job_id in paused:
            if not await self._stop(job_id):
                with suppress(KeyError):
                    self.emit(job_id)
        return len(paused)

    def resume(self, job_id: int) -> None:
        self.recover()
        job = self.db.get(job_id)
        fresh = self._fresh_link(job) if job.status == "failed" else {}
        self._transition(job_id, "queued", {"queued", "paused", "failed"}, error=None, **fresh)
        self._forget_trouble(job_id)
        self._replace_part(job_id)
        self.emit(job_id)
        self._wake.set()

    def _replace_part(self, job_id: int) -> None:
        """The user asked to go on although the .part was deleted: start it from nothing, or
        check_files would fail the job again before it gets its turn."""
        job = self.db.get(job_id)
        path = job.path
        if not path or not path.parent.is_dir() or os.path.lexists(part_path(path)):
            return
        if _saved(job) or not (lock := self._lock(job_id)):
            return
        with lock:
            if job.kind == "torrent":
                part_path(path).mkdir()
                return
            part_path(path).touch()
            if job.kind == "file":
                self.db.save_segments(job_id, [])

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

    def move(self, job_ids: list[int], where: str, among: list[int] | None = None) -> None:
        """Change when waiting and paused downloads get their turn.

        `where` is "up", "down", "top" or "bottom". `among` is what the user sees: the moved
        ones change places only with those, so a list filtered to one site reorders that site."""
        if where not in ("up", "down", "top", "bottom"):
            raise ValueError(f"can't move {where!r}")
        self.refresh_settings()
        order = self.settings.site_order

        def turn(job: Job) -> tuple[int, int]:  # among equal priorities
            return site_rank(site_of(job), order), job.id

        picked = set(job_ids)
        with self.db.transaction():
            line = [j for j in self.db.list() if j.status in ("queued", "paused")]
            line.sort(key=lambda j: (-j.priority, *turn(j)))
            seen = None if among is None else set(among)
            slots = [i for i, j in enumerate(line) if seen is None or j.id in seen]
            part = [line[i] for i in slots]
            if where in ("top", "bottom"):
                part.sort(key=lambda j: (j.id in picked) == (where == "bottom"))
            else:
                step = 1 if where == "up" else -1
                for i in range(len(part))[::step]:
                    other = i - step
                    if not 0 <= other < len(part):
                        continue
                    if part[i].id in picked and part[other].id not in picked:
                        part[i], part[other] = part[other], part[i]
            for slot, job in zip(slots, part, strict=True):
                line[slot] = job
            # As few different priorities as give this order: the queue looks at the first
            # job of each priority and site, and new downloads (priority 0) stay at the end.
            priority, later = 0, None
            for job in reversed(line):
                if later is not None and turn(job) > later:
                    priority += 1
                later = turn(job)
                if job.priority != priority:
                    self.db.update(job.id, priority=priority)
        self._wake.set()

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
            fresh.update(compress_queued=0, **self._fresh_link(self.db.get(job_id)))
            self._forget_trouble(job_id)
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

    def go_first(self, job_id: int) -> None:
        """Start this download before every other waiting one; a paused or failed one is
        resumed. Running downloads are not interrupted."""
        status = self.db.get(job_id).status
        if status in FINISHED:
            raise ValueError(f"job {job_id} is {status}")
        if status in ("paused", "failed"):
            self.resume(job_id)
        self._forget_trouble(job_id)
        with self.db.transaction():
            self.db.update(job_id, priority=self.db.top_priority() + 1)
        self.emit(job_id)
        self._wake.set()

    def line_up(self, job_ids: list[int]) -> None:
        """Put these waiting downloads in front of the others that wait, in this order.
        Whatever stopped waiting in the meantime is left alone."""
        with self.db.transaction():
            top = self.db.top_priority()
            for place, job_id in enumerate(reversed(job_ids), 1):
                self.db.update(job_id, only_if="queued", priority=top + place)
        for job_id in job_ids[:1]:
            with suppress(KeyError):
                self.emit(job_id)
        self._wake.set()

    def shuffle(self) -> None:
        """Put the waiting downloads in a random order."""
        ids = [job.id for job in self.db.list("queued")]
        random.shuffle(ids)
        self.line_up(ids)

    @staticmethod
    def _fresh_link(job: Job) -> dict:
        """What to change so that a job whose link stopped working, or was never found, asks
        the browser for one again instead of trying the dead address."""
        if not job.page_url or job.kind not in ("file", "stream"):
            return {}
        # a link the browser sent, or a storage link, is signed for a while only
        signed = job.link_state == "have" or (_has_page(job) and "/remote_control.php" in job.url)
        if job.link_tries or signed:
            return {"link_state": "need", "link_tries": 0}
        return {}

    def _forget_trouble(self, job_id: int) -> None:
        self._refused_tries.pop(job_id, None)
        self._stand_ins.pop(job_id, None)
        self._retry_at.pop(job_id, None)
        self._troubled.discard(job_id)

    def _held_back(self, job_id: int, tries: int) -> None:
        """Ask for the others first, and leave a longer gap each time this one fails again."""
        self._troubled.add(job_id)
        if tries > 1:
            self._retry_at[job_id] = self._time() + LINK_RETRY_GAP * 2 ** (tries - 2)

    def _strike(
        self, strikes: dict[str, int], site: str, most: int = LINK_STRIKES, refusal: bool = True
    ) -> None:
        """Link after link from one site going wrong: stop asking it for a while."""
        strikes[site] = strikes.get(site, 0) + 1
        if strikes[site] >= most:
            del strikes[site]
            if refusal:
                self.site_limited(site)
            else:  # a short pause, without teaching a slower pace
                self._cool_until[site] = self._time() + COOL_START

    def rename(self, job_id: int, name: str) -> None:
        """Give a finished download's file a new name in the same folder, keeping its type."""
        job = self.db.get(job_id)
        if job.status != "done" or not job.path:
            raise ValueError("only a finished download can be renamed")
        name = safe_name(name)
        if not name:
            raise ValueError("that name can't be used")
        if not job.path.is_dir() and not name.lower().endswith(job.path.suffix.lower()):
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
        return self.db.shares_path(job.id, job.path)

    async def check_files(self) -> set[int]:
        """Compare the jobs with the disk; return the finished jobs whose file is gone.

        An unfinished job whose .part file was deleted is stopped and marked failed (on Linux its
        writer would otherwise go on filling the unlinked file). Nothing is discarded, and when
        the whole folder is missing (an unplugged drive, a lost share) nothing is touched at all.
        A finished job is kept, and clears itself when its file returns.
        """
        jobs = [j for j in self.db.list() if j.path and j.status in {"done", *UNFINISHED}]

        def look() -> tuple[set[int], set[int]]:
            gone, lost = set(), set()
            for job in jobs:
                if job.status == "done":
                    if not os.path.lexists(job.path):
                        gone.add(job.id)
                elif not os.path.lexists(part_path(job.path)):
                    if os.path.isdir(job.path.parent) and not _saved(job):
                        lost.add(job.id)
            return gone, lost

        gone, lost = await asyncio.to_thread(look)
        for job_id in lost:
            try:
                current = self.db.get(job_id)
                if current.status not in UNFINISHED or os.path.lexists(part_path(current.path)):  # noqa: ASYNC240
                    continue  # it finished or was cancelled in the meantime
                self._transition(job_id, "failed", UNFINISHED, error=FILE_MISSING)
            except (ValueError, KeyError):
                continue
            log.info("job %s failed: its file is missing", job_id)
            if not await self._stop(job_id):
                self.emit(job_id)
        return gone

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
                if job.kind == "torrent":
                    delete_files(job.path, self.torrents.store.load(read_magnet(job.url).key))
                else:
                    job.path.unlink(missing_ok=True)  # if it can't be deleted, the entry stays
            self.db.delete(job_id)
        if job.kind == "torrent" and not self.db.by_url(job.url):
            self.torrents.store.forget(read_magnet(job.url).key)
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
        if job.path and job.kind == "torrent":
            shutil.rmtree(part_path(job.path), ignore_errors=True)
        elif job.path:
            part_path(job.path).unlink(missing_ok=True)
            _remove_parts(job)
        self.db.save_segments(job_id, [])
        self.db.update(job_id, path=None)

    # --- scheduling

    def recover(self) -> None:
        """Queue again the 'running' jobs that no live process is working on."""
        for job in self.db.list("running"):
            if job.id in self.tasks or job.id in self._unsaved:
                continue
            with self._isolated(job.id):
                if lock := self._lock(job.id):
                    with lock:
                        self.db.update(job.id, only_if="running", status="queued")

    def _lock(self, job_id: int):
        return try_lock(self.locks / f"{job_id}.lock")

    async def _schedule(self) -> None:
        while True:
            self._wake.clear()
            try:
                if self.torrents.busy or self.db.has_kind("torrent", "queued", "running"):
                    await self.vpn.refresh()
                self._tick()
            except Exception:  # nothing may end the queue; try again shortly
                log.warning("queue tick failed", exc_info=True)
            with suppress(TimeoutError):
                await asyncio.wait_for(self._wake.wait(), POLL)

    def _tick(self) -> None:
        self.refresh_settings()
        self._check_schedule()
        cut = self.torrents.busy and not self.vpn.connected
        if cut:
            self.torrents.halt()  # before anything else: no more traffic
        for job_id, task in self.tasks.items():
            with self._isolated(job_id):
                stop = self.blocked or self.db.get(job_id).status != "running"
                if (stop or (cut and job_id in self._torrent_jobs)) and not task.cancelling():
                    task.cancel()
        if not self._save_failures():
            return
        self.recover()
        self._give_up_links()
        while claimed := self._claim():
            job, lock = claimed
            task = asyncio.create_task(self._run(job, lock))
            self.tasks[job.id] = task
            # A callback, not `finally`: it also runs for a task cancelled before it started.
            task.add_done_callback(partial(self._finished, job.id, lock))
            if job.kind == "torrent":
                self._torrent_jobs.add(job.id)
            self.emit(job.id)
        self._torrent_notice()
        if not self.blocked:
            self._check_finished()

    def _torrent_notice(self) -> None:
        """Say when torrents start moving through Underpass, and when they stop."""
        running = bool(self._torrent_jobs)
        if running == self._torrent_mode:
            return
        self._torrent_mode = running
        if running:
            kind = "torrent_on"
        elif not self.vpn.connected and self.db.has_kind("torrent", "queued"):
            kind = "torrent_paused"
        else:
            kind = "torrent_off"
        self._publish_queue(QueueEvent(kind))

    @staticmethod
    @contextmanager
    def _isolated(job_id: int):
        """One job's trouble must not keep the others from running."""
        try:
            yield
        except Exception:
            log.warning("job %s: the queue could not handle it", job_id, exc_info=True)

    def _claim(self):
        if self.blocked:
            return None
        now = asyncio.get_running_loop().time()
        with self.db.transaction():
            # Counted in the database, so the limits hold across processes.
            running = self.db.list("running")
            if len(running) >= self.max_jobs:
                return None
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

            def place(job_id, site, kind, priority):
                rank = site_rank(site, self.settings.site_order)
                return (-priority, rank, job_id, site, kind)

            waiting = [place(*group) for group in self.db.waiting_groups()]
            heapq.heapify(waiting)
            while waiting:
                priority, _, job_id, site, kind = heapq.heappop(waiting)
                priority = -priority
                if kind == "torrent" and not self.vpn.connected:
                    continue
                if (limit := self.site_limit(site)) is not None and per_host.get(
                    normalize_host(site), 0
                ) >= limit:
                    continue
                if kind == "ytdlp" and not self._page_site_free(site, page_sites, now):
                    continue
                if (cap := self._cap(site, now)) and per_site.get(site, 0) >= cap:
                    continue  # a site being backed off gets one transfer at a time
                if not self._site_ready(site, now):
                    continue
                if claimed := self._take(job_id, site, kind, now):
                    return claimed
                if (after := self.db.next_waiting(job_id, site, kind, priority)) is not None:
                    heapq.heappush(waiting, place(after, site, kind, priority))
        return None

    def _take(self, job_id: int, site: str, kind: str, now: float):
        """Mark one waiting job running; None when it can't be."""
        lock = None
        try:
            if job_id in self.tasks or not (lock := self._lock(job_id)):
                return None
            job = self.db.get(job_id)
            self.db.update(job_id, status="running", error=None)
        except Exception as error:
            if lock:
                lock.close()
            log.warning("job %s could not be started", job_id, exc_info=True)
            with suppress(Exception):
                self.db.update(job_id, error=f"Could not start it: {error}"[:300])
            return None
        self._site_last[site] = now
        self.pacer.started(site, now)
        self._first_reply[job_id] = (site, now)
        if kind == "ytdlp":
            self._site_started[site] = now
            self._site_wait[site] = jittered(self.site_gap, self.pacer.rng)
        return job, lock

    def _give_up_links(self) -> None:
        """A link that stopped working is asked for again, but only the extension can bring a
        new one: after a long silence the job fails and says why."""
        now = asyncio.get_running_loop().time()
        waiting = self.db.stale_links()
        self._waiting_since = {i: self._waiting_since.get(i, now) for i in waiting}
        for job_id, since in self._waiting_since.items():
            if self.blocked or now - max(since, self._contact) < LINK_SILENCE:
                continue
            reason = self._link_errors.pop(job_id, "The download link stopped working")
            message = (
                f"{reason}, and the browser extension sent no new one. "
                "Open the page again and send it to Grabbit once more."
            )
            self.db.update(job_id, only_if="queued", status="failed", link_state="", error=message)
            self.emit(job_id)

    def _save_failures(self) -> bool:
        """Write down the failures the database could not take; False while it still can't."""
        if not self._unsaved:
            return True
        if asyncio.get_running_loop().time() < self._db_wait:
            return False
        for job_id, message in list(self._unsaved.items()):
            try:
                if job_id in self.tasks:
                    return False
                with self.db.transaction():
                    for status in ("running", "queued"):
                        self.db.update(job_id, only_if=status, status="failed", error=message)
            except Exception:
                log.warning("job %s: still can't save its failure", job_id, exc_info=True)
                self._db_wait = asyncio.get_running_loop().time() + DB_WAIT
                return False
            del self._unsaved[job_id]
            self.emit(job_id)
        return True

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

    @property
    def cooling(self) -> bool:
        """Whether any site was ever told to slow down (a quick check for long lists)."""
        return bool(self._cool_until or self._page_cool)

    def cooldown_left(self, site: str) -> float:
        """Seconds until this site may be asked for anything again (0 when it isn't cooling)."""
        try:
            return max(0.0, self._cool_until.get(site, 0.0) - self._time())
        except RuntimeError:  # no loop running
            return 0.0

    def _cap(self, site: str, now: float) -> int | None:
        """One download at a time, but only around a refused download: during the break and
        the gentle time after it. After that the number the user set counts again."""
        return self.pacer.cap(site) if now < self._gentle_until.get(site, 0.0) else None

    def reading_wait(self, site: str) -> float:
        """Seconds until this site's pages may be opened for links again."""
        try:
            left = self._page_cool.get(site, 0.0) - self._time()
        except RuntimeError:  # no loop running
            return 0.0
        return max(0.0, left, self.cooldown_left(site))

    def _page_limited(self, site: str, retry_after: float | None) -> None:
        delay = self._page_delay.get(site, COOL_START)
        wait = min(max(retry_after, 1.0), COOL_MAX * 6) if retry_after else delay
        self._page_cool[site] = max(self._page_cool.get(site, 0.0), self._time() + wait)
        self._page_delay[site] = min(max(delay, wait) * 2, COOL_MAX)
        log.warning("site %s refuses to show pages: no new links for %.0f s", site, wait)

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
        self._slow_down(site)
        return wait

    def _slow_down(self, site: str) -> None:
        if (gap := self.paces.refused(site)) is not None:
            log.info("site %s: from now on %.0f s between downloads", site, gap)

    def pace_wait(self, site: str) -> float:
        """Seconds until the learned gap lets this site's next download start."""
        gap = self.paces.gap(site)
        last = self._site_last.get(site)
        return max(0.0, last + gap - self._time()) if gap and last is not None else 0.0

    def site_ok(self, site: str) -> None:
        """A download from this site worked: the next limit starts from the short wait again."""
        self._cool_delay.pop(site, None)

    def _site_ready(self, site: str, now: float) -> bool:
        if now < self._cool_until.get(site, 0.0):
            return False
        if now - self._site_last.get(site, float("-inf")) < self.paces.gap(site):
            return False
        if not self.pacer.ready(site, now):
            return False
        if now < self._gentle_until.get(site, 0.0):
            return now - self._site_last.get(site, float("-inf")) >= GENTLE_GAP
        return True

    # --- links the browser finds at download time

    def browser_silence(self) -> float:
        """Seconds since the extension last asked for or delivered a link, counted from the
        first call when it has not been heard from yet."""
        now = self._time()
        if self._listening is None:
            self._listening = now
        return now - max(self._contact, self._listening)

    def queued_by(self, job_id: int, browser: str) -> None:
        """Remember which browser queued a video: it is the one signed in to see that page."""
        if browser:
            self._queued_by[job_id] = browser
            self._seen[browser] = self._time()

    def links_wanted(self, browser: str = "") -> list[Job]:
        """The waiting jobs this browser is to find a link for: the ones it was already asked
        for and as many more as there are free slots, plus LINKS_AHEAD so the next ones are
        ready when a slot frees. Links expire, so no further ahead than that. No video is given
        to two browsers: the site's newer link can end the older one."""
        now = asyncio.get_running_loop().time()
        self._contact = self._seen[browser] = now
        if self.blocked:
            return []
        with self.db.transaction():
            running = self.db.list("running")
            asked = []
            for job in self.db.linking("asked"):
                if self.reading_wait(site_of(job)):  # leave the site alone; ask again later
                    self.db.update(job.id, link_state="need")
                    self._asked_at.pop(job.id, None)
                    continue
                if now - self._asked_at.get(job.id, float("-inf")) > LINK_ASK_TIMEOUT:
                    self.db.update(job.id, status="queued", link_state="need")
                    self._asked_at.pop(job.id, None)
                    self._troubled.add(job.id)
                    self._asked_of.pop(job.id, None)
                else:
                    asked.append(job)
            linked = self.db.linking("have")
            # a linked video of a resting site holds no slot: other sites go on
            ready = sum(
                j.id not in self.tasks and not self.cooldown_left(site_of(j)) for j in linked
            )
            free = min(
                self.max_jobs + LINKS_AHEAD - len(running) - len(asked) - ready,
                LINKS_AT_ONCE - len(asked),
            )
            busy: dict[str, int] = {}
            for j in [*asked, *linked, *running]:
                host = normalize_host(site_of(j))
                busy[host] = busy.get(host, 0) + 1
            wanted = self.db.needing_links() if free > 0 else []
            wanted.sort(key=lambda found: found[0] in self._troubled)  # stable: order is kept
            for job_id, site in wanted:
                if free <= 0:
                    break
                # opening a page is what browsing does: only a break the site asked for stops it,
                # not the spacing between downloads
                if now < self._retry_at.get(job_id, 0.0) or self.reading_wait(site):
                    continue
                owner = self._queued_by.get(job_id, browser)
                if owner != browser and now - self._seen.get(owner, float("-inf")) < BROWSER_GONE:
                    continue  # its own browser is around: leave it to that one
                host = normalize_host(site)
                if (cap := self._cap(site, now)) and busy.get(host, 0) >= cap:
                    continue  # a backed-off site is asked for one link at a time
                # a link that has to wait for its turn goes stale: ask only for what can start
                limit = self.site_limit(site)
                if limit is not None and busy.get(host, 0) >= limit + LINKS_AHEAD:
                    continue
                busy[host] = busy.get(host, 0) + 1
                free -= 1
                self.db.update(job_id, link_state="asked")
                self._asked_at[job_id] = now
                self._asked_of[job_id] = browser
                asked.append(self.db.get(job_id))
        asked = [job for job in asked if self._asked_of.get(job.id, browser) == browser]
        for job in asked:
            self.emit(job.id)
        return asked

    def attach_link(self, job_id: int, url: str, headers: dict[str, str]) -> None:
        self._contact = self._time()
        with self.db.transaction():
            job = self.db.get(job_id)
            if job.link_state not in WAITING_LINK:
                raise ValueError(f"job {job_id} is not waiting for a link")
            link = httpx.URL(url)
            # Fetched as a video, the page's own address is refused by the site's bot check,
            # which then read as the site rate-limiting and stopped the whole queue.
            if job.page_url and url.split("#")[0] == job.page_url.split("#")[0]:
                log.warning("job %s: the browser sent the page itself, not a video link", job_id)
                raise ValueError("The browser sent the page's address instead of a video link.")
            # no query: it holds the link's sign-in token
            log.info("job %s: link from the browser: %s%s", job_id, link.host, link.path[:60])
            # Cookies and sign-ins captured for the old address don't follow it to another host.
            try:
                kept = scoped(job.headers, httpx.URL(job.url), httpx.URL(url))
            except httpx.InvalidURL:
                kept = {}
            self.db.update(
                job_id, url=url, headers=json.dumps({**kept, **headers}), link_state="have"
            )
            # Not a measure of how fast the site answers: it is the browser reading a page, after
            # its turn behind the other videos. The extension paces those page reads itself.
            self._asked_at.pop(job_id, None)
        self._misses.pop(site_of(job), None)
        self._page_delay.pop(site_of(job), None)
        self._link_errors.pop(job_id, None)
        self.emit(job_id)
        self._wake.set()

    def link_failed(
        self,
        job_id: int,
        error: str,
        *,
        rate_limited: bool = False,
        retry_after: float | None = None,
        browser: str = "",
    ) -> None:
        self._contact = self._time()
        if self._asked_of.get(job_id, browser) != browser:
            return  # a late answer about a video another browser has taken over
        with self.db.transaction():
            job = self.db.get(job_id)
            if job.link_state not in WAITING_LINK:
                return
            log.info("job %s: the browser has no link: %s", job_id, str(error)[:200])
            if rate_limited:  # the page is refused, not the link bad: wait, don't count a failure
                self._asked_at.pop(job_id, None)
                # an answer about something asked before the break began is the same refusal
                if retry_after or not self.reading_wait(site_of(job)):
                    self._page_limited(site_of(job), retry_after)
                self.db.update(job_id, link_state="need")
                self.emit(job_id)
                return
            tries = job.link_tries + 1
            self._asked_at.pop(job_id, None)
            self._held_back(job_id, tries)
            # dead videos among working ones say nothing about the site
            if not self.paces.worked_lately(site_of(job)):
                self._strike(self._misses, site_of(job), refusal=False)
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
        if status not in EXPIRED:
            return False
        if job.link_state != "have" and not _has_page(job):
            return False
        site = site_of(job)
        refusing = False
        if status == 403:
            # One 403 is a stale link. Another before anything worked is the site refusing.
            self._refusals[site] = self._refusals.get(site, 0) + 1
            if self._refusals[site] >= 2:
                self._slow_down(site)
                tried = self._refused_tries.get(job.id, 0)
                refusing = self.paces.worked_lately(site) and tried < REFUSED_TRIES
        if not refusing and job.link_tries >= LINK_TRIES:
            return False
        if refusing:  # the site's doing, not this video's: it keeps its tries
            self._refused_tries[job.id] = tried + 1
        tries = job.link_tries if refusing else job.link_tries + 1
        tries = max(tries, 1)
        self.db.update(
            job.id,
            only_if="running",
            status="queued",
            link_state="need",
            link_tries=tries,
            error=None,
        )
        self._link_errors[job.id] = f"The download link stopped working (HTTP {status})"
        self._held_back(job.id, tries)
        # Still refused after a break: two more are enough to take the next one.
        again = refusing and site in self._cool_delay
        self._strike(self._expiries, site, 2 if again else LINK_STRIKES)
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
        if retry or not self.cooldown_left(site_of(job)):  # else counted already
            self.site_limited(site_of(job), retry)
        fields = {"link_state": "need"} if job.link_state == "have" else {}
        self.db.update(job.id, only_if="running", status="queued", error=None, **fields)
        return True

    async def _run(self, job: Job, lock) -> None:
        log.info("job %s started (%s)", job.id, job.kind)
        limits = httpx.Limits(max_connections=None, max_keepalive_connections=None)
        try:
            job = self._with_cookies(job)
            if not _saved(job):  # else a crash hit between the last rename and saying so
                _check_folder(job)
                async with httpx.AsyncClient(timeout=self.timeout, limits=limits) as client:
                    engines = {
                        "file": download,
                        "stream": download_stream,
                        "ytdlp": download_ytdlp,
                        "link": download_link,
                        "torrent": self.torrents.download,
                    }
                    await engines[job.kind](
                        self.db,
                        job,
                        client,
                        retries=self.retries,
                        backoff=self.backoff,
                        interval=self.interval,
                        report=partial(self._progress, job.id, job.kind),
                        limiters=self.limiters(job),
                    )
            if self._stand_in(job.id):
                self.emit(job.id)
                return
            self._complete(job.id)
        except Exception as error:
            expected = isinstance(error, (httpx.HTTPError, FetchError, StreamError, OSError))
            log.warning("job %s failed: %r", job.id, error, exc_info=not expected)
            try:
                if self._record_failure(job, error):
                    return
            except Exception as unsaved:  # the database itself: hold back rather than spin
                self._hold_for_database(job, error, unsaved)
                return
        # Whoever sees 'done' or 'failed' may act on the job at once, before `_finished` runs.
        with self._isolated(job.id):
            if self.db.get(job.id).status in ("done", "failed"):
                lock.close()

    def _stand_in(self, job_id: int) -> bool:
        """A page's video that came as the site's placeholder clip was refused: throw it away
        and try later. Only that exact size from a page counts; other small videos are kept."""
        job = self.db.get(job_id)
        if job.status != "running" or job.kind != "file" or job.size != STAND_IN_SIZE:
            return False
        if not job.page_url or job.page_url == job.url:  # a file the user linked to directly
            return False
        part = part_path(job.path)
        if not part.is_file() or part.stat().st_size != STAND_IN_SIZE:
            return False
        self._discard(job_id)
        count = self._stand_ins[job_id] = self._stand_ins.get(job_id, 0) + 1
        fields = dict(size=None, downloaded=0, etag=None, last_modified=None)
        if count >= STAND_IN_TRIES:
            self.db.update(job_id, only_if="running", status="failed", error=STAND_IN, **fields)
        else:
            if job.link_state == "have" or _has_page(job):
                fields["link_state"] = "need"
            self.db.update(job_id, only_if="running", status="queued", error=None, **fields)
        log.warning("job %s: got a placeholder clip instead of the video", job_id)
        self.site_limited(site_of(job))
        return True

    def _record_failure(self, job: Job, error: Exception) -> bool:
        """Save what became of a job that stopped with `error`; True if it waits to run again."""
        current = self.db.get(job.id)  # the engine may have chosen the file by now
        if isinstance(error, Halted):  # the tunnel dropped: wait for it, this is no failure
            self.db.update(job.id, only_if="running", status="queued", error=None)
            return True
        if self._requeue_limited(current, error) or self._link_expired(current, error):
            self.emit(job.id)
            return True
        folder = os.path.dirname(current.path or current.dest)
        message = describe(error, folder)
        self.db.update(job.id, only_if="running", status="failed", error=message)
        return False

    def _hold_for_database(self, job: Job, error: Exception, unsaved: Exception) -> None:
        folder = os.path.dirname(job.path or job.dest)
        message = describe(error, folder)
        log.error("job %s: its failure could not be saved: %r", job.id, unsaved)
        self._unsaved[job.id] = message
        self._db_wait = self._time() + DB_WAIT
        report = f"Downloads are waiting: Grabbit can't save its list ({unsaved}). {message}"
        self._publish_queue(QueueEvent("database_error", message=report))
        self._publish(
            Event(job.id, "failed", job.downloaded, job.size, error=message, kind=job.kind)
        )

    def _complete(self, job_id: int) -> None:
        with self.db.transaction():
            job = self.db.get(job_id)
            if job.status != "running":  # paused or cancelled at the last moment
                return
            path = job.path
            part = part_path(path)
            if job.kind == "torrent":  # the engine put it in place
                if not os.path.lexists(path):
                    raise FileNotFoundError(path)
            elif os.path.lexists(part) or not path.is_file():  # else: renamed before a crash
                if os.path.lexists(path):  # appeared while we were downloading
                    path = unique_path(path, self.db.claimed_paths(job_id))
                replace(part, path)
            settings = self.settings
            compress = settings.compress_after_download and settings.compress != "off"
            compress = compress and job.kind != "torrent"
            fields = dict(status="done", path=path, priority=0)
            if compress:  # in one step with 'done', so that a restart does not forget it
                fields.update(compress_queued=2, compress_preset=settings.compress)
            self.db.update(job_id, **fields)
            if job.dedupe:  # only jobs added with dedupe are remembered as finished
                self.db.mark_finished(job.page_url)
        log.info("job %s done: %s", job_id, path)
        site = site_of(job)
        self.site_ok(site)
        self._expiries.pop(site, None)
        self._refusals.pop(site, None)
        self.paces.good(site)
        self._forget_trouble(job_id)
        if self._first_reply.pop(job_id, None):  # done before any progress report
            self.pacer.success(site)
        self._limited.pop(job_id, None)
        self._ran = True
        _remove_parts(job)
        if compress and self.compress_job:
            self.compress_job(job_id)

    def _finished(self, job_id: int, lock, task: asyncio.Task) -> None:
        try:
            status = self.db.get(job_id).status
            if status == "running" and job_id not in self._unsaved:  # interrupted by close()
                self.db.update(job_id, status="queued")
            elif status == "cancelled":
                self._discard(job_id)
            if status in FINISHED:
                self.job_buckets.pop(job_id, None)
            self.emit(job_id)
        finally:
            self._first_reply.pop(job_id, None)
            lock.close()
            del self.tasks[job_id]
            self._torrent_jobs.discard(job_id)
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


def _saved(job: Job) -> bool:
    """Whether the whole download already stands under its final name (no .part is left)."""
    path = job.path
    if not path or not job.size or job.downloaded != job.size:
        return False
    if job.kind == "torrent":  # a file or a folder
        return not os.path.lexists(part_path(path)) and path.exists()
    if os.path.lexists(part_path(path)) or not path.is_file():
        return False
    return job.kind == "stream" or path.stat().st_size == job.size


def _check_folder(job: Job) -> None:
    """With bytes on disk, a missing folder means a drive or share that is away: starting over
    would only fill a new folder where it was mounted."""
    if job.path and job.downloaded and not job.path.parent.is_dir():
        raise StreamError(FOLDER_MISSING)


def _remove_parts(job: Job) -> None:
    # Only stream jobs own such a folder; next to a plain file it would be the user's.
    if job.kind not in ("file", "torrent"):
        shutil.rmtree(parts_dir(job.path), ignore_errors=True)


def describe_link(error: str) -> str:
    return ("The browser could not get this video's link" + (f": {error}" if error else ""))[:300]
