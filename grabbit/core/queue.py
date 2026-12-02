"""Run queued jobs, a limited number at a time, and publish their progress.

The database is the control channel, so another process can pause or cancel a job:
whoever runs it holds the job's lock file and stops once the status leaves 'running'.
A 'running' job whose lock is free belongs to a dead process and is queued again.
"""

import asyncio
import logging
import os
import shutil
import sqlite3
from contextlib import suppress
from dataclasses import dataclass
from functools import partial
from pathlib import Path

import httpx

from .db import Database, Job
from .errors import describe
from .osutil import replace, try_lock
from .probe import FetchError
from .segmenter import download, part_path, parts_dir, unique_path
from .streams.base import StreamError
from .streams.download import download_stream
from .streams.ytdlp import download_ytdlp, usable

DEFAULT_MAX_JOBS = 3
POLL = 0.25  # how quickly changes made by other processes are noticed
FINISHED = {"done", "cancelled"}
UNFINISHED = {"queued", "running", "paused"}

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


class JobQueue:
    def __init__(
        self, db: Database, locks: Path, *, retries: int, backoff: float, interval: float, timeout
    ):
        self.db, self.locks = db, locks
        self.retries, self.backoff, self.interval, self.timeout = (
            retries,
            backoff,
            interval,
            timeout,
        )
        self.tasks: dict[int, asyncio.Task] = {}
        self.subscribers: set[asyncio.Queue] = set()
        self._wake = asyncio.Event()
        self._scheduler: asyncio.Task | None = None

    @property
    def max_jobs(self) -> int:
        return int(self.db.setting("max_jobs", str(DEFAULT_MAX_JOBS)))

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

    async def pause(self, job_id: int) -> None:
        self._transition(job_id, "paused", {"queued", "running"})
        if not await self._stop(job_id):
            self.emit(job_id)

    def resume(self, job_id: int) -> None:
        self.recover()
        self._transition(job_id, "queued", {"queued", "paused", "failed"}, error=None)
        self.emit(job_id)
        self._wake.set()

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
        """Queue a finished job again, from scratch (its file is gone or unwanted)."""
        lock = self._lock(job_id)
        if lock is None:
            raise ValueError(f"job {job_id} is busy")
        with lock:
            fresh = dict(size=None, downloaded=0, etag=None, last_modified=None, error=None)
            self._transition(job_id, "queued", {"done"}, **fresh)
            self._discard(job_id)  # forgets the old path, so a new name is chosen
        self.emit(job_id)
        self._wake.set()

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

    async def remove(self, job_id: int) -> None:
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
            if self.db.get(job_id).status == "cancelled":  # a done job's path stays
                self._discard(job_id)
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
        for job_id, task in self.tasks.items():
            if self.db.get(job_id).status != "running" and not task.cancelling():
                task.cancel()
        self.recover()
        while claimed := self._claim():
            job, lock = claimed
            task = asyncio.create_task(self._run(job, lock))
            self.tasks[job.id] = task
            # A callback, not `finally`: it also runs for a task cancelled before it started.
            task.add_done_callback(partial(self._finished, job.id, lock))
            self.emit(job.id)

    def _claim(self):
        with self.db.transaction():
            # Counted in the database, so the limit holds across processes.
            if len(self.db.list("running")) >= self.max_jobs:
                return None
            for job in self.db.list("queued"):
                if job.id not in self.tasks and (lock := self._lock(job.id)):
                    self.db.update(job.id, status="running", error=None)
                    return job, lock
        return None

    async def _run(self, job: Job, lock) -> None:
        log.info("job %s started (%s)", job.id, job.kind)
        limits = httpx.Limits(max_connections=None, max_keepalive_connections=None)
        try:
            async with httpx.AsyncClient(timeout=self.timeout, limits=limits) as client:
                engines = {"file": download, "stream": download_stream, "ytdlp": download_ytdlp}
                engine = engines[job.kind]
                await engine(
                    self.db,
                    job,
                    client,
                    retries=self.retries,
                    backoff=self.backoff,
                    interval=self.interval,
                    report=partial(self._progress, job.id, job.kind),
                )
            self._complete(job.id)
        except Exception as error:  # whatever went wrong, the job must not stay 'running'
            expected = isinstance(error, (httpx.HTTPError, FetchError, StreamError, OSError))
            log.warning("job %s failed: %r", job.id, error, exc_info=not expected)
            current = self.db.get(job.id)  # the engine may have chosen the file by now
            folder = os.path.dirname(current.path or current.dest)
            message = describe(error, folder)
            self.db.update(job.id, only_if="running", status="failed", error=message)
        # Whoever sees 'done' or 'failed' may act on the job at once, before `_finished` runs.
        if self.db.get(job.id).status in ("done", "failed"):
            lock.close()

    def _complete(self, job_id: int) -> None:
        with self.db.transaction():
            job = self.db.get(job_id)
            if job.status != "running":  # paused or cancelled at the last moment
                return
            path = job.path
            if os.path.lexists(path):  # appeared while we were downloading
                path = unique_path(path, self.db.claimed_paths(job_id))
            replace(part_path(job.path), path)
            self.db.update(job_id, status="done", path=path)
        log.info("job %s done: %s", job_id, path)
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
        self._publish(Event(job_id, "running", done, size, speed, eta, kind=kind))

    def _publish(self, event: Event) -> None:
        for queue in self.subscribers:
            if queue.full():  # a slow subscriber loses the oldest event, never the newest
                queue.get_nowait()
            queue.put_nowait(event)


def _remove_parts(job: Job) -> None:
    # Only stream jobs own such a folder; next to a plain file it would be the user's.
    if job.kind != "file":
        shutil.rmtree(parts_dir(job.path), ignore_errors=True)
