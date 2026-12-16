import os

import pytest

from grabbit.core.api import Manager
from grabbit.core.segmenter import reserve


@pytest.fixture
async def manager(tmp_path):
    async with Manager(tmp_path / "jobs.db") as manager:
        manager.hold(True)
        yield manager


async def test_change_quality_keeps_queued_job_and_rejects_nonvideo_or_started(manager, tmp_path):
    job_id = manager.add("https://media.test/live.m3u8", {}, str(tmp_path) + os.sep)
    original = manager.get(job_id)
    assert manager.can_change_quality(original)

    manager.change_quality(job_id, 720)
    changed = manager.get(job_id)
    assert changed.id == job_id
    assert changed.status == "queued"
    assert changed.max_height == 720
    assert changed.path is None and changed.downloaded == 0

    file_id = manager.add("https://media.test/movie.mp4", {}, str(tmp_path) + os.sep)
    assert not manager.can_change_quality(manager.get(file_id))
    with pytest.raises(ValueError, match="queued video"):
        manager.change_quality(file_id, 480)

    with manager._db.transaction():
        manager._db.update(job_id, path=tmp_path / "partial.mp4", downloaded=1)
    assert not manager.can_change_quality(manager.get(job_id))
    with pytest.raises(ValueError, match="started"):
        manager.change_quality(job_id, 1080)


async def test_change_quality_cannot_race_a_scheduler_claim(manager):
    job_id = manager.add("https://media.test/live.m3u8", {}, "")
    lock = manager._queue._lock(job_id)
    try:
        with manager._db.transaction():
            manager._db.update(job_id, status="running")
        with pytest.raises(ValueError):
            manager.change_quality(job_id, 720)
    finally:
        lock.close()


async def test_finished_quality_redownload_reserves_distinct_file_and_keeps_original(
    manager, tmp_path
):
    job_id = manager.add("https://media.test/live.m3u8", {}, str(tmp_path) + os.sep)
    original_file = tmp_path / "live.mp4"
    original_file.write_bytes(b"original recording")
    with manager._db.transaction():
        manager._db.update(job_id, status="done", path=original_file, size=18, downloaded=18)

    source = manager.get(job_id)
    assert manager.can_redownload_quality(source)
    next_id = manager.redownload_quality(job_id, 720)
    new_job = manager.get(next_id)
    assert next_id != job_id
    assert new_job.status == "queued" and new_job.max_height == 720
    assert new_job.dest == source.dest
    allocated = reserve(manager._db, new_job, "live.mp4", suffix=".mp4")
    assert allocated == tmp_path / "live (1).mp4"
    assert original_file.read_bytes() == b"original recording"


async def test_finished_direct_file_has_no_quality_redownload(manager, tmp_path):
    job_id = manager.add("https://media.test/movie.mp4", {}, str(tmp_path) + os.sep)
    file = tmp_path / "movie.mp4"
    file.write_bytes(b"original")
    with manager._db.transaction():
        manager._db.update(job_id, status="done", path=file)
    assert not manager.can_redownload_quality(manager.get(job_id))
    with pytest.raises(ValueError, match="finished video"):
        manager.redownload_quality(job_id, 480)
    assert file.read_bytes() == b"original"
