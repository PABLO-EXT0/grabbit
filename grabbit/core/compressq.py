"""Compress finished downloads later, one at a time (the Compress tab's engine)."""

from __future__ import annotations

import asyncio
import logging
import os
import sqlite3
from collections import deque
from collections.abc import Callable
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path

from .compress import (
    BACKUP_SUFFIX,
    TMP_SUFFIX,
    compress_video,
    output_suffix,
    remove_stale_tmp,
)
from .db import Database, Job
from .osutil import find_tool, replace
from .segmenter import unique_path
from .toolbox import toolbox

log = logging.getLogger(__name__)
AUTO_FAILED = "Auto-compress failed, kept the original: "  # shown on a done job


@dataclass(frozen=True)
class CompressEvent:
    job_id: int
    state: str  # queued, compressing, compressed, skipped, failed or cancelled
    pct: int = 0  # while compressing
    before: int = 0
    after: int = 0
    reason: str = ""


class CompressQueue:
    """Event-loop thread only. `lock` takes a job's lock (None when someone else holds it)."""

    def __init__(self, db: Database, lock: Callable[[int], object | None]):
        self.db = db
        self._lock = lock
        self.subscribers: set[asyncio.Queue[CompressEvent]] = set()
        self._pending: deque[int] = deque()
        self._worker: asyncio.Task | None = None
        self._current: int | None = None
        self._job: asyncio.Task | None = None  # the current job's own task, so it can be dropped
        self.sweep()

    def sweep(self) -> None:
        """Clean up after a compression that was killed: put a stranded original back and
        delete half-written copies. Jobs another process is working on are left alone."""
        listings: dict[Path, set[str]] = {}

        def names(folder: Path) -> set[str]:
            if folder not in listings:
                try:
                    listings[folder] = set(os.listdir(folder))
                except OSError:  # gone, or a drive that is not there
                    listings[folder] = set()
            return listings[folder]

        try:
            jobs = self.db.list()
        except sqlite3.Error as error:
            log.warning("could not look for leftovers of compression: %r", error)
            return
        for job in jobs:
            if not job.path:
                continue
            found = names(job.path.parent)
            name = job.path.name
            leftovers = {name + TMP_SUFFIX, name + ".part" + TMP_SUFFIX, name + BACKUP_SUFFIX}
            # ".bak" alone is what older versions made; it is only used when the file is missing
            stranded = job.status == "done" and name not in found and name + ".bak" in found
            if not stranded and not leftovers & found:
                continue
            lock = self._lock(job.id)
            if lock is None:
                continue
            try:
                self._tidy(job.id)
            except (OSError, KeyError, sqlite3.Error) as error:
                log.warning("job %s: could not clean up after compression: %r", job.id, error)
            finally:
                lock.close()  # type: ignore[attr-defined]

    def _tidy(self, job_id: int) -> None:
        job = self.db.get(job_id)  # read again, now that no one else is changing it
        path = job.path
        if not path:
            return
        backup = path.with_name(path.name + BACKUP_SUFFIX)
        old_backup = path.with_name(path.name + ".bak")
        if job.status == "done" and not os.path.lexists(path):
            for candidate in (backup, old_backup):
                if candidate.is_file():
                    replace(candidate, path)
                    log.info("job %s: restored the original after an interrupted swap", job_id)
                    break
        elif job.status == "done" and backup.is_file():
            # The new file stays only if the database already describes it.
            if job.kind == "file" and job.compressed_from and job.size == path.stat().st_size:
                backup.unlink()
            else:
                replace(backup, path)
        for part in (path, path.with_name(path.name + ".part")):
            remove_stale_tmp(part)

    def subscribe(self, maxsize: int = 1000) -> asyncio.Queue[CompressEvent]:
        queue: asyncio.Queue[CompressEvent] = asyncio.Queue(maxsize)
        self.subscribers.add(queue)
        return queue

    def unsubscribe(self, queue: asyncio.Queue) -> None:
        self.subscribers.discard(queue)

    def _emit(self, job_id: int, state: str, **fields) -> None:
        event = CompressEvent(job_id, state, **fields)
        for queue in self.subscribers:
            with suppress(asyncio.QueueFull):
                queue.put_nowait(event)

    @property
    def busy(self) -> bool:
        return self._current is not None or bool(self._pending)

    def enqueue(self, job_ids: list[int], preset: str) -> list[int]:
        """Queue finished jobs whose file exists; returns the ids that were accepted."""
        accepted = []
        waiting = set(self._pending) | {self._current}
        for job_id in job_ids:
            try:
                job = self.db.get(job_id)
            except KeyError:
                continue
            if job.status != "done" or not job.path or not job.path.is_file():
                continue
            if job_id == self._current:
                continue  # running: keeps the preset it started with
            if job_id in waiting:
                self.set_preset([job_id], preset)  # queued again: the new preset wins
                accepted.append(job_id)
                continue
            self.db.update(job_id, compress_preset=preset, compress_queued=1)
            self._add(job_id)
            accepted.append(job_id)
        self._start()
        return accepted

    def auto(self, job_id: int) -> None:
        """Take on a finished download that the database already marks for compression."""
        if job_id != self._current and job_id not in self._pending:
            self._add(job_id)
            self._start()

    def restore(self) -> None:
        """Queue again what was waiting or running when the app last stopped."""
        for job in self.db.list():
            if job.compress_queued and job.status == "done":
                self.auto(job.id)

    def _add(self, job_id: int) -> None:
        self._pending.append(job_id)
        self._emit(job_id, "queued")

    def _start(self) -> None:
        if self._pending and (self._worker is None or self._worker.done()):
            self._worker = asyncio.get_running_loop().create_task(self._work())

    def _forget(self, job_id: int) -> None:
        with suppress(sqlite3.Error):
            self.db.update(job_id, compress_queued=0)

    async def drop(self, job_id: int) -> None:
        """Forget one job, stopping its compression (the file stays as it was)."""
        if job_id in self._pending:
            self._pending.remove(job_id)
            self._forget(job_id)
            self._emit(job_id, "cancelled")
        elif job_id == self._current and self._job:
            self._forget(job_id)
            self._job.cancel()
            await asyncio.wait([self._job])

    def set_preset(self, job_ids: list[int], preset: str) -> list[int]:
        """Change the preset of jobs still waiting; a running or unqueued job is left alone."""
        changed = []
        for job_id in job_ids:
            if job_id in self._pending and job_id != self._current:
                self.db.update(job_id, compress_preset=preset)
                changed.append(job_id)
        return changed

    async def cancel(self) -> None:
        """Stop the running compression (the original stays) and forget the waiting ones."""
        for job_id in self._pending:
            self._forget(job_id)
            self._emit(job_id, "cancelled")
        self._pending.clear()
        if self._current is not None:
            self._forget(self._current)
        await self._stop_worker()

    async def close(self) -> None:
        self._pending.clear()
        await self._stop_worker()

    async def _stop_worker(self) -> None:
        worker, self._worker = self._worker, None
        if worker and not worker.done():
            worker.cancel()
            await asyncio.wait([worker])

    async def _work(self) -> None:
        while self._pending:
            job_id = self._pending.popleft()
            self._current = job_id
            self._job = asyncio.create_task(self._one(job_id))
            try:
                await asyncio.wait([self._job])
                if self._job.cancelled():  # dropped; the others go on
                    self._emit(job_id, "cancelled")
                elif error := self._job.exception():
                    log.warning("compress job %s: %r", job_id, error, exc_info=error)
                    with suppress(sqlite3.Error, KeyError):
                        self._failed(self.db.get(job_id), repr(error)[:200])
                    self._forget(job_id)
            except asyncio.CancelledError:  # cancel() or close(); a closed one stays marked
                self._job.cancel()
                await asyncio.wait([self._job])
                self._emit(job_id, "cancelled")
                raise
            finally:
                self._current = self._job = None

    async def _one(self, job_id: int) -> None:
        lock = self._lock(job_id)
        if lock is None:
            self._emit(job_id, "skipped", reason="in use")
            return
        try:
            job = self.db.get(job_id)
            if job.status != "done" or not job.path or not job.path.is_file():
                self._forget(job_id)
                self._emit(job_id, "skipped", reason="file is gone")
                return
            preset = job.compress_preset or "balanced"  # read now, not when it was queued
            await toolbox.ensure("ffmpeg")
            ffmpeg = find_tool(os.environ.get("GRABBIT_FFMPEG", "ffmpeg"))
            if not ffmpeg:
                self._failed(job, "ffmpeg is not installed")
                self._forget(job_id)
                return
            try:
                seen = job.path.stat()
            except OSError:
                self._forget(job_id)
                self._emit(job_id, "skipped", reason="file is gone")
                return
            fingerprint = (seen.st_size, seen.st_mtime_ns)
            self._emit(job_id, "compressing", pct=0)
            last = -1

            def progress(fraction: float) -> None:
                nonlocal last
                pct = int(fraction * 100)
                if pct != last:
                    last = pct
                    self._emit(job_id, "compressing", pct=pct)

            try:
                result = await compress_video(job.path, preset, ffmpeg, on_progress=progress)
            except asyncio.CancelledError:
                remove_stale_tmp(job.path)
                raise
            if result.status != "compressed" or result.output is None:
                if result.status == "failed":
                    self._failed(job, result.reason, before=result.before, after=result.after)
                    self._forget(job_id)
                    return
                self._forget(job_id)
                self._emit(
                    job_id,
                    result.status,
                    reason=result.reason,
                    before=result.before,
                    after=result.after,
                )
                return
            try:
                after = await self._swap(job_id, result.output, result.before, fingerprint)
            except Exception:
                with suppress(OSError):
                    result.output.unlink()
                raise
            self._forget(job_id)
            if after is None:
                with suppress(OSError):
                    result.output.unlink()
                self._emit(job_id, "skipped", reason="file changed")
            else:
                self._emit(job_id, "compressed", before=result.before, after=after)
        finally:
            lock.close()  # type: ignore[attr-defined]

    def _failed(self, job: Job, reason: str, **sizes) -> None:
        if job.compress_queued == 2:  # nobody is watching: say it on the job's own line
            self.db.update(job.id, only_if="done", error=AUTO_FAILED + reason)
        self._emit(job.id, "failed", reason=reason, **sizes)

    async def _swap(
        self, job_id: int, tmp: Path, before: int, fingerprint: tuple[int, int]
    ) -> int | None:
        """Put `tmp` in place of the original; the original survives every failure."""
        job = self.db.get(job_id)
        if job.status != "done" or not job.path:
            return None
        old = job.path
        try:
            seen = old.stat()
        except OSError:
            return None
        if (seen.st_size, seen.st_mtime_ns) != fingerprint:
            return None
        suffix = output_suffix(old)
        target = old
        if old.suffix.lower() != suffix:
            target = unique_path(old.with_suffix(suffix), self.db.claimed_paths(job_id))
        backup = old.with_name(old.name + BACKUP_SUFFIX) if target == old else None
        after = await asyncio.to_thread(_put, tmp, old, target, backup)
        fields: dict = {"compressed_from": job.compressed_from or before}
        if job.kind == "file":
            fields.update(size=after, downloaded=after)
        if target != old:
            fields["path"] = target
        try:
            with self.db.transaction():
                self.db.update(job_id, **fields)
        except BaseException:
            await asyncio.shield(asyncio.to_thread(_undo, old, target, backup))
            raise
        if backup:
            with suppress(OSError):
                backup.unlink()
        elif target != old:
            with suppress(OSError):
                old.unlink()  # only now that the database points at the new file
        return after


def _put(tmp: Path, old: Path, target: Path, backup: Path | None) -> int:
    if backup:
        replace(old, backup)
    try:
        replace(tmp, target)
    except BaseException:
        if backup:
            replace(backup, old)
        raise
    return target.stat().st_size


def _undo(old: Path, target: Path, backup: Path | None) -> None:
    if backup:
        replace(backup, old)
    else:
        with suppress(OSError):
            target.unlink()
