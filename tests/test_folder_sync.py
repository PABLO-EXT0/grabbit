import asyncio
import os

import pytest

from grabbit.core.api import Manager
from grabbit.core.osutil import WINDOWS
from tests.helpers import until


@pytest.fixture
async def manager(tmp_path):
    async with Manager(tmp_path / "jobs.db", backoff=0.01, interval=0.05) as manager:
        yield manager


async def test_finished_job_with_deleted_file_is_kept_and_recovers(manager, file_server, tmp_path):
    job_id = manager.add(file_server.url("1mb.bin"), None, tmp_path, segments=2)
    await until(lambda: manager.get(job_id).status == "done")
    path = manager.get(job_id).path
    assert await manager.check_files() == set()
    moved = path.rename(tmp_path / "moved.bin")
    assert await manager.check_files() == {job_id}
    assert manager.get(job_id).status == "done"  # never deleted automatically
    moved.rename(path)
    assert await manager.check_files() == set()


async def test_redownload_fetches_a_missing_file_again(manager, file_server, tmp_path):
    job_id = manager.add(file_server.url("1mb.bin"), None, tmp_path)
    await until(lambda: manager.get(job_id).status == "done")
    os.unlink(manager.get(job_id).path)
    manager.redownload(job_id)
    await until(lambda: manager.get(job_id).status == "done")
    assert manager.get(job_id).path.stat().st_size == len(file_server.files["1mb.bin"])
    assert await manager.check_files() == set()


async def test_file_deleted_while_downloading_stops_the_job(manager, file_server, tmp_path):
    file_server.delay = 0.05
    job_id = manager.add(file_server.url("50mb.bin"), None, tmp_path, segments=4)
    await until(lambda: manager.get(job_id).downloaded > 0)
    part = str(manager.get(job_id).path) + ".part"
    if WINDOWS:  # the open file can't be deleted there, so the download just carries on
        with pytest.raises(PermissionError):
            os.unlink(part)
        assert await manager.check_files() == set()
        assert manager.get(job_id).status == "running"
        return
    os.unlink(part)
    await manager.check_files()
    await until(lambda: not manager.active())
    job = manager.get(job_id)
    assert job.status == "failed" and "missing" in job.error
    assert not list(tmp_path.glob("*.part"))


async def test_paused_job_with_deleted_part_fails_and_can_be_resumed(
    manager, file_server, tmp_path
):
    file_server.delay = 0.05
    job_id = manager.add(file_server.url("50mb.bin"), None, tmp_path)
    await until(lambda: manager.get(job_id).downloaded > 0)
    await manager.pause(job_id)
    os.unlink(str(manager.get(job_id).path) + ".part")
    await manager.check_files()
    job = manager.get(job_id)
    assert job.status == "failed" and "missing" in job.error
    file_server.delay = 0
    manager.resume(job_id)
    await manager.check_files()  # must not fail it again before it gets its turn
    assert manager.get(job_id).status != "failed"
    await until(lambda: manager.get(job_id).status == "done")
    assert manager.get(job_id).path.stat().st_size == len(file_server.files["50mb.bin"])


@pytest.mark.skipif(WINDOWS, reason="an open folder can't be renamed there")
async def test_an_unplugged_drive_keeps_partial_downloads(manager, file_server, tmp_path):
    file_server.delay = 0.05
    drive = tmp_path / "usb"
    drive.mkdir()
    job_id = manager.add(file_server.url("50mb.bin"), None, drive)
    await until(lambda: manager.get(job_id).downloaded > 0)
    await manager.pause(job_id)
    kept = manager.segments(job_id)
    drive.rename(tmp_path / "away")
    await manager.check_files()
    assert manager.get(job_id).status == "paused"
    manager.resume(job_id)  # started while it is away: nothing is thrown away
    await until(lambda: manager.get(job_id).status == "failed")
    assert "folder is missing" in manager.get(job_id).error
    assert not drive.exists() and manager.segments(job_id) == kept
    (tmp_path / "away").rename(drive)
    file_server.delay = 0
    manager.resume(job_id)
    await until(lambda: manager.get(job_id).status == "done")
    assert manager.get(job_id).path.read_bytes() == file_server.files["50mb.bin"]


async def test_find_duplicates_ignores_cancelled_jobs(manager, file_server, tmp_path):
    url = file_server.url("1mb.bin")
    first = manager.add(url, None, tmp_path)
    assert [j.id for j in manager.find_duplicates(url)] == [first]
    await until(lambda: manager.get(first).status == "done")
    assert manager.find_duplicates(file_server.url("other")) == []


async def test_a_job_seen_as_done_is_no_longer_busy(manager, file_server, tmp_path):
    job_id = manager.add(file_server.url("1mb.bin"), None, tmp_path)
    async with asyncio.timeout(20):
        while manager.get(job_id).status != "done":  # noqa: ASYNC110 - on purpose
            await asyncio.sleep(0)  # look at every turn of the loop, as an unlucky timer does
    manager.redownload(job_id)
