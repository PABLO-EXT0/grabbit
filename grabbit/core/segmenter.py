"""Download one job into its .part file: segmented and resumable, or a single stream."""

import asyncio
import os
import sqlite3
from collections import deque
from collections.abc import Callable
from contextlib import aclosing, suppress
from dataclasses import replace
from itertools import pairwise
from pathlib import Path

import httpx

from .categories import category
from .db import Database, Job, Segment
from .osutil import BINARY, pwrite_all, sync_data
from .probe import (
    FetchError,
    Info,
    TransientError,
    check_status,
    fetch,
    is_web_page,
    probe,
    web_page_error,
)
from .ratelimit import TokenBucket, acquire_all

MIN_SEGMENT = 64 * 1024
PIECE = 1024 * 1024  # longest range request of a resumed transfer, so stealing never overlaps one
SPEED_WINDOW = 3.0  # seconds of history behind the reported speed
PAGE_SUFFIXES = {".html", ".htm", ".xhtml"}
# besides what has a category: names that are never a web page
BINARY_SUFFIXES = {".exe", ".msi", ".apk", ".deb", ".rpm", ".dmg", ".img", ".bin", ".jar"}
BINARY_SUFFIXES |= {".jpg", ".jpeg", ".png", ".gif", ".webp"}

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


def _asks_to_wait(error: FetchError) -> bool:
    return error.status == 429 or (error.status == 503 and error.retry_after is not None)


async def retrying(attempt, progress: Callable[[], int], retries: int, backoff: float):
    """Run `attempt` with exponential backoff; failures that made progress start over."""
    failures = 0
    while True:
        before = progress()
        try:
            return await attempt()
        except (httpx.TransportError, FetchError) as error:
            if isinstance(error, FetchError) and (not error.retryable or _asks_to_wait(error)):
                raise  # a site asking us to slow down is left to the queue, which waits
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
        info, resume = await retrying(
            lambda t=trust_ranges: _look(db, job, client, t), lambda: 0, retries, backoff
        )
        part = part_path(reserve(db, job, info.filename))
        ranged = trust_ranges and info.accept_ranges and bool(info.size)
        segments = db.segments(job.id)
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
            # With bytes on disk, only the next look may show that they are out of date.
            if not any(s.done for s in segments):
                db.save_segments(job.id, [])
                # Twice in a row means the server's Range answers can't be relied on.
                trust_ranges = restart == 0
            continue
        if info.size is None:
            db.update(job.id, size=segments[0].done)
        return
    raise FetchError("the file keeps changing on the server")


async def _look(db: Database, job: Job, client, trust_ranges: bool) -> tuple[Info, bool]:
    """Ask the server about the file, and say whether what is on disk can be continued.

    Bytes already downloaded are only given up when the server successfully offers a file
    (not a web page) with another size or validator; otherwise this raises and keeps them."""
    info = await probe(client, job.url, job.headers)
    part = part_path(job.path) if job.path else None
    segments = db.segments(job.id)
    held = bool(part) and part.exists() and any(s.done for s in segments)
    if info.web_page and not _page_expected(job, info, held):
        raise web_page_error()
    if not (segments and part and part.exists()):
        return info, False
    old = (job.size, job.etag, job.last_modified)
    new = (info.size, info.etag, info.last_modified)
    pairs = list(zip(old, new, strict=True))
    changed = any(a is not None and b is not None and a != b for a, b in pairs)
    proven = old == new or any(a is not None and a == b for a, b in pairs[1:])
    ranged = trust_ranges and info.accept_ranges and bool(info.size)
    whole = part.stat().st_size == job.size  # preallocated: it was downloaded in ranges
    if ranged and whole and not changed and info.size == job.size and proven:
        return info, True
    if held and whole and not changed:
        raise TransientError(
            "The server can't resume this download right now; the part already downloaded is kept"
        )
    return info, False


def _page_expected(job: Job, info: Info, held: bool) -> bool:
    """Whether a web page can be what this job is downloading."""
    names = [httpx.URL(u).path.rstrip("/") for u in (job.url, info.url)]
    if job.path:
        names.append(job.path.name)
    elif not job.dest.endswith(os.sep) and not os.path.isdir(job.dest):
        names.append(job.dest)
    suffixes = {os.path.splitext(name)[1].lower() for name in names}
    if suffixes & PAGE_SUFFIXES:
        return True
    return (
        not held
        and not suffixes & BINARY_SUFFIXES
        and all(category(name) == "Other" for name in names)
    )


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
        self.changed = False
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
                raise group_error.exceptions[0] from None
            if self.changed:
                raise SourceChanged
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
            try:
                await retrying(
                    lambda s=segment: self._range(s), lambda s=segment: s.done, retries, backoff
                )
            except SourceChanged:
                # The next probe reuses this pool. Let peers finish closing their
                # responses: cancelling them here can strand every slot in httpcore.
                self.changed = True
                return
            if self.changed:
                return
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
        while not self.changed and not segment.complete:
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
            if is_web_page(r) and not self.info.web_page:
                check_status(r)
                raise web_page_error()
            if r.status_code in (200, 416):
                raise SourceChanged
            check_status(r)
            if self.changed:
                return
            got = r.headers.get("Content-Range", "")
            if not (got.startswith(f"bytes {offset}-") and got.endswith(f"/{self.info.size}")):
                raise SourceChanged
            # Exit right to left: close the response while its nested httpcore
            # iterators are still alive. Under qasync, dropping them first on a
            # break or cancellation can interrupt pool cleanup at its first await.
            async with aclosing(r.aiter_bytes()) as chunks, aclosing(r):
                async for chunk in chunks:
                    if self.changed:
                        return
                    # A worker may take over this range's tail; never write past the new stop.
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
        async with fetch(self.client, "GET", self.info.url, self.info.headers) as (r, _):
            check_status(r)
            if r.status_code != 200:
                raise FetchError(f"unexpected HTTP {r.status_code}", r.status_code)
            if is_web_page(r) and not self.info.web_page:
                raise web_page_error()
            segment.done = 0
            os.ftruncate(self.fd, 0)
            async with aclosing(r.aiter_bytes()) as chunks, aclosing(r):
                async for chunk in chunks:
                    pwrite_all(self.fd, chunk, segment.done)
                    segment.done += len(chunk)
                    await acquire_all(self.limiters, len(chunk))
        if self.info.size is not None:
            if segment.done < self.info.size:
                raise httpx.RemoteProtocolError("connection closed early")
            if segment.done > self.info.size:
                raise SourceChanged
