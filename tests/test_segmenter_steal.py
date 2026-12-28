"""Finished segments take over the slowest segment's unfinished tail."""

import asyncio
import contextvars
import os

import pytest

from grabbit.core import segmenter
from grabbit.core.api import Manager
from grabbit.core.db import Segment
from grabbit.core.segmenter import MIN_SEGMENT, _Transfer
from tests.helpers import drain, sha256, until

MB = 1024 * 1024


@pytest.fixture
async def manager(tmp_path):
    async with Manager(tmp_path / "jobs.db", backoff=0.01, interval=0.05) as manager:
        yield manager


@pytest.fixture
def out(tmp_path):
    path = tmp_path / "out"
    path.mkdir()
    return path


def throttle(monkeypatch, below: int, delay: float):
    """Make every chunk of the ranges that start below `below` wait `delay` seconds, asynchronously.

    A context variable is set inside each range's own task, so only that range is slowed."""
    slow = contextvars.ContextVar("slow", default=False)
    original_range = _Transfer._range
    original_acquire = segmenter.acquire_all

    async def tagged_range(self, segment):
        slow.set(segment.start < below)
        await original_range(self, segment)

    async def throttled_acquire(buckets, size):
        if slow.get():
            await asyncio.sleep(delay)
        await original_acquire(buckets, size)

    monkeypatch.setattr(_Transfer, "_range", tagged_range)
    monkeypatch.setattr(segmenter, "acquire_all", throttled_acquire)


def make_transfer(segments):
    return _Transfer(None, 1, None, None, None, segments)


def test_steal_cuts_second_half_of_slowest_tail():
    segments = [Segment(0, 4 * MB, done=MB), Segment(4 * MB, 5 * MB, done=MB)]
    transfer = make_transfer(segments)
    stolen = transfer._steal()
    # Victim had 3 MiB left, so the second 1.5 MiB goes to a new segment after it.
    assert stolen == Segment(int(2.5 * MB), 4 * MB)
    assert transfer.segments == [
        Segment(0, int(2.5 * MB), done=MB),
        stolen,
        Segment(4 * MB, 5 * MB, done=MB),
    ]


def test_steal_refuses_when_stolen_half_is_too_small():
    segments = [Segment(0, 2 * MIN_SEGMENT - 2, done=0), Segment(2 * MIN_SEGMENT, 3 * MIN_SEGMENT)]
    transfer = make_transfer(segments)
    assert transfer._steal() is None
    assert transfer.segments == segments


def test_steal_ignores_finished_segments():
    segments = [Segment(0, MB, done=MB), Segment(MB, 2 * MB, done=MB)]
    assert make_transfer(segments)._steal() is None


async def test_finished_segment_takes_over_slow_range(manager, file_server, out, monkeypatch):
    data = os.urandom(8 * MB)
    file_server.files["8mb.bin"] = data
    throttle(monkeypatch, below=2 * MB, delay=0.02)  # the first of four segments is slow
    job_id = manager.add(file_server.url("8mb.bin"), None, out, segments=4)
    await drain(manager)
    job = manager.get(job_id)
    assert (job.status, job.error) == ("done", None)
    assert sha256(job.path) == sha256(data)
    # Four initial ranges; any more distinct ranges were stolen from the slow one.
    assert len(set(range_headers(file_server))) > 4
    assert os.listdir(out) == ["8mb.bin"]


async def test_pause_and_resume_mid_steal_yields_same_file(manager, file_server, out, monkeypatch):
    data = os.urandom(16 * MB)
    file_server.files["16mb.bin"] = data
    throttle(monkeypatch, below=4 * MB, delay=0.02)
    job_id = manager.add(file_server.url("16mb.bin"), None, out, segments=4)
    await until(lambda: len(set(range_headers(file_server))) > 4)
    await manager.pause(job_id)
    assert manager.get(job_id).status == "paused"

    monkeypatch.undo()  # full speed again, and the patches are gone before the resume
    manager.resume(job_id)
    await drain(manager)
    job = manager.get(job_id)
    assert (job.status, job.error) == ("done", None)
    assert sha256(job.path) == sha256(data)


def range_headers(server):
    return [h["range"] for m, _, h in server.requests if m == "GET" and "range" in h]
