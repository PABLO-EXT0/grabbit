"""Download one job into its .part file: segmented and resumable, or a single stream."""

import asyncio
import os
import sqlite3
from collections import deque
from collections.abc import Callable
from contextlib import suppress
from dataclasses import replace
from itertools import pairwise
from pathlib import Path

import httpx

from .categories import category
from .db import Database, Job, Segment
from .osutil import BINARY, pwrite_all, sync_data
from .probe import FetchError, Info, check_status, fetch, probe
from .ratelimit import TokenBucket, acquire_all

MIN_SEGMENT = 64 * 1024
PIECE = 1024 * 1024  # longest range request of a resumed transfer, so stealing never overlaps one
SPEED_WINDOW = 3.0  # seconds of history behind the reported speed

Report = Callable[[int, int | None, float], None]  # downloaded, size, bytes/second


class SourceChanged(Exception):
    """The server no longer serves the ranges we planned for."""


def part_path(path: Path) -> Path:
    return path.with_name(path.name + ".part")


def parts_dir(path: Path) -> Path:
    """Where a stream job keeps its segments until they are muxed into `path`."""
    return path.with_name(path.name + ".parts")


def unique_path(target: Path, claimed: set[str]) -> Path:
    """`target`, or "name (n).ext", such that nothing on disk or in the queue is overwritten."""
    candidate, n = target, 0
    while (
        os.path.lexists(candidate)
        or os.path.lexists(part_path(candidate))
        or os.path.lexists(parts_dir(candidate))
        or str(candidate) in claimed
    ):
        n += 1
        candidate = target.with_name(f"{target.stem} ({n}){target.suffix}")
    return candidate


def split(size: int, count: int) -> list[Segment]:
    count = max(1, min(count, size // MIN_SEGMENT))
    bounds = [size * i // count for i in range(count + 1)]
    return [Segment(start, stop) for start, stop in pairwise(bounds)]


async def retrying(attempt, progress: Callable[[], int], retries: int, backoff: float):
    """Run `attempt` with exponential backoff; failures that made progress start over."""
    failures = 0
    while True:
        before = progress()
        try:
            return await attempt()
        except (httpx.TransportError, FetchError) as error:
            if isinstance(error, FetchError) and not error.retryable:
                raise
            failures = 1 if progress() > before else failures + 1
            if failures > retries:
                raise
            await asyncio.sleep(min(backoff * 2 ** (failures - 1), 60))


async def download(
    db: Database,
    job: Job,
    client: httpx.AsyncClient,
    *,
    retries: int,
    backoff: float,
    interval: float,
    report: Report,
    limiters: tuple[TokenBucket, ...] = (),
) -> None:
    """Fill the job's .part file completely. Progress is persisted, so this can be re-run.

    Every bucket in `limiters` caps the speed of all transfers that share it."""
    trust_ranges = True
    for restart in range(3):
        info = await retrying(
            lambda: probe(client, job.url, job.headers), lambda: 0, retries, backoff
        )
        part = part_path(reserve(db, job, info.filename))
        ranged = trust_ranges and info.accept_ranges and bool(info.size)
        segments = db.segments(job.id)
        resume = (
            ranged
            and segments
            and part.exists()
            and part.stat().st_size == info.size
            and (info.size, info.etag, info.last_modified)
            == (job.size, job.etag, job.last_modified)
        )
        if not resume:
            # Order matters: stale offsets must be gone before the file is emptied.
            db.save_segments(job.id, [])
            part.touch()
            os.truncate(part, 0)
            os.truncate(part, info.size if ranged else 0)
            segments = split(info.size, job.segments) if ranged else [Segment(0, info.size)]
        job.size, job.etag, job.last_modified = info.size, info.etag, info.last_modified
        db.update(job.id, size=job.size, etag=job.etag, last_modified=job.last_modified)
        db.save_segments(job.id, segments)

        transfer = _Transfer(
            db, job.id, client, info, part, segments, limiters, PIECE if resume else None
        )
        try:
            await transfer.run(ranged, retries, backoff, interval, report)
        except SourceChanged:
            db.save_segments(job.id, [])
            # Twice in a row means the server's Range answers can't be relied on.
            trust_ranges = restart == 0
            continue
        if info.size is None:
            db.update(job.id, size=segments[0].done)
        return
    raise FetchError("the file keeps changing on the server")


def reserve(db: Database, job: Job, filename: str, suffix: str | None = None) -> Path:
    """Pick the destination file once and create its .part so nothing else takes the name."""
    if job.path:
        job.path.parent.mkdir(parents=True, exist_ok=True)
        return job.path
    target = Path(job.dest)
    if job.dest.endswith(os.sep) or target.is_dir():
        target /= filename
    if suffix and target.suffix.lower() != suffix:
        target = target.with_name(target.name + suffix)
    if job.categorize:
        target = target.parent / category(target.name) / target.name
    target.parent.mkdir(parents=True, exist_ok=True)
    with db.transaction():
        job.path = unique_path(target, db.claimed_paths(job.id))
        part_path(job.path).touch(exist_ok=False)
        db.update(job.id, path=job.path)
    return job.path


class _Transfer:
    def __init__(
        self,
        db,
        job_id,
        client,
        info: Info,
        part: Path,
        segments: list[Segment],
        limiters=(),
        piece: int | None = None,
    ):
        self.db, self.job_id, self.client, self.info = db, job_id, client, info
        self.part, self.segments, self.limiters = part, segments, limiters
        self.piece = piece
        self.fence: dict[int, int] = {}  # id(segment) -> end offset of its in-flight request

    async def run(self, ranged, retries, backoff, interval, report: Report) -> None:
        self.fd = os.open(self.part, os.O_WRONLY | BINARY)
        ticker = asyncio.create_task(self._tick(interval, report))
        try:
            if not ranged:
                # Starts from zero every time, so partial progress doesn't reset the retries.
                await retrying(self._whole, lambda: 0, retries, backoff)
                return
            try:
                async with asyncio.TaskGroup() as group:
                    for segment in self.segments:
                        if not segment.complete:
                            group.create_task(self._worker(segment, retries, backoff))
            except BaseExceptionGroup as group_error:
                errors = group_error.exceptions
                changed = [e for e in errors if isinstance(e, SourceChanged)]
                raise (changed or errors)[0] from None
        finally:
            ticker.cancel()
            try:
                sync_data(self.fd)
                self.db.save_segments(self.job_id, self.segments)
            finally:
                os.close(self.fd)

    async def _worker(self, segment: Segment, retries: int, backoff: float) -> None:
        """Fill `segment`, then keep taking over the slowest remaining work while there is some."""
        while True:
            await retrying(
                lambda s=segment: self._range(s), lambda s=segment: s.done, retries, backoff
            )
            stolen = self._steal()
            if stolen is None:
                return
            segment = stolen

    def _steal(self) -> Segment | None:
        """Cut the second half of the unfinished part of the slowest segment into a new segment.

        The victim keeps the first half and stops at the split point. Bytes covered by a
        request already in flight are never taken, so no range is fetched twice. Nothing is
        taken unless the stolen half is at least MIN_SEGMENT bytes."""
        victim_index, victim, most_left = None, None, 0
        for index, segment in enumerate(self.segments):
            if segment.stop is None:
                continue
            free_from = max(segment.start + segment.done, self.fence.get(id(segment), 0))
            left = segment.stop - free_from
            if left > most_left:
                victim_index, victim, most_left = index, segment, left
        if victim is None:
            return None
        half = most_left // 2
        if half < MIN_SEGMENT:
            return None
        split_at = victim.stop - half
        stolen = Segment(split_at, victim.stop)
        victim.stop = split_at
        self.segments.insert(victim_index + 1, stolen)
        return stolen

    async def _tick(self, interval: float, report: Report) -> None:
        loop = asyncio.get_running_loop()
        samples = deque([(loop.time(), sum(s.done for s in self.segments))])
        while True:
            await asyncio.sleep(interval)
            snapshot = [replace(s) for s in self.segments]
            # Data reaches the disk before the offsets that claim it, even on power loss.
            # A lasting fault resurfaces in the final checkpoint.
            with suppress(OSError, sqlite3.OperationalError):
                await asyncio.to_thread(sync_data, self.fd)
                self.db.save_segments(self.job_id, snapshot)
            now, done = loop.time(), sum(s.done for s in self.segments)
            samples.append((now, done))
            while len(samples) > 2 and now - samples[0][0] > SPEED_WINDOW:
                samples.popleft()
            elapsed = now - samples[0][0]
            speed = max(0.0, (done - samples[0][1]) / elapsed) if elapsed else 0.0
            report(done, self.info.size, speed)

    async def _range(self, segment: Segment) -> None:
        while not segment.complete:
            await self._piece(segment)

    async def _piece(self, segment: Segment) -> None:
        offset = segment.start + segment.done
        end = segment.stop if self.piece is None else min(segment.stop, offset + self.piece)
        if self.piece is not None:
            self.fence[id(segment)] = end
        extra = {"Range": f"bytes={offset}-{end - 1}"}
        etag = self.info.etag
        # If-Range makes the server answer 200 if the file changed; weak ETags aren't allowed.
        if validator := (etag if etag and not etag.startswith("W/") else self.info.last_modified):
            extra["If-Range"] = validator
        async with fetch(self.client, "GET", self.info.url, self.info.headers, extra) as (r, _):
            if r.status_code in (200, 416):
                raise SourceChanged
            check_status(r)
            got = r.headers.get("Content-Range", "")
            if not (got.startswith(f"bytes {offset}-") and got.endswith(f"/{self.info.size}")):
                raise SourceChanged
            async for chunk in r.aiter_bytes():
                # Another worker may have taken over the tail of this range; never write past it.
                chunk = chunk[: min(end, segment.stop) - segment.start - segment.done]
                if not chunk:
                    break
                pwrite_all(self.fd, chunk, segment.start + segment.done)
                segment.done += len(chunk)
                await acquire_all(self.limiters, len(chunk))
                if segment.start + segment.done >= min(end, segment.stop):
                    break
        if segment.start + segment.done < min(end, segment.stop):
            raise httpx.RemoteProtocolError("connection closed early")

    async def _whole(self) -> None:
        segment = self.segments[0]
        segment.done = 0
        os.ftruncate(self.fd, 0)
        async with fetch(self.client, "GET", self.info.url, self.info.headers) as (r, _):
            check_status(r)
            if r.status_code != 200:
                raise FetchError(f"unexpected HTTP {r.status_code}", r.status_code)
            async for chunk in r.aiter_bytes():
                pwrite_all(self.fd, chunk, segment.done)
                segment.done += len(chunk)
                await acquire_all(self.limiters, len(chunk))
        if self.info.size is not None:
            if segment.done < self.info.size:
                raise httpx.RemoteProtocolError("connection closed early")
            if segment.done > self.info.size:
                raise SourceChanged
