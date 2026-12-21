import pytest

from grabbit.core.api import Manager
from tests.helpers import drain, until


@pytest.fixture
async def manager(tmp_path):
    async with Manager(tmp_path / "jobs.db", backoff=0.01, interval=0.05) as manager:
        yield manager


async def test_connections_change_on_a_queued_job_and_are_saved(tmp_path, file_server):
    db = tmp_path / "jobs.db"
    queued = Manager(db)  # not started: the job stays queued
    job_id = queued.add(file_server.url("1mb.bin"), None, tmp_path, segments=8)
    queued.set_segments(job_id, 16)
    assert queued.get(job_id).segments == 16
    assert Manager(db).get(job_id).segments == 16  # saved, not just cached in memory
    assert file_server.requests == []


async def test_connections_are_clamped_and_validated(tmp_path, file_server):
    manager = Manager(tmp_path / "jobs.db")  # not started: the job stays queued
    job_id = manager.add(file_server.url("1mb.bin"), None, tmp_path, segments=8)
    with pytest.raises(ValueError):
        manager.set_segments(job_id, 0)
    with pytest.raises(ValueError):
        manager.set_segments(job_id, 33)
    manager.set_segments(job_id, 32)
    assert manager.get(job_id).segments == 32


async def test_a_paused_unstarted_job_takes_new_connections(tmp_path, file_server):
    manager = Manager(tmp_path / "jobs.db")  # not started
    job_id = manager.add(file_server.url("1mb.bin"), None, tmp_path, segments=8)
    await manager.pause(job_id)
    assert manager.can_change_segments(manager.get(job_id))
    manager.set_segments(job_id, 4)
    assert manager.get(job_id).segments == 4
    assert manager.get(job_id).status == "paused"


async def test_connections_stay_fixed_once_the_file_is_split(manager, file_server, tmp_path):
    file_server.delay = 0.05
    job_id = manager.add(file_server.url("50mb.bin"), None, tmp_path, segments=4)
    await until(lambda: manager.get(job_id).downloaded > 0)
    with pytest.raises(ValueError):
        manager.set_segments(job_id, 16)  # running: the runner owns the split
    assert manager.get(job_id).segments == 4
    await manager.pause(job_id)
    await drain(manager)
    assert manager.get(job_id).status == "paused"
    assert not manager.can_change_segments(manager.get(job_id))
    with pytest.raises(ValueError):
        manager.set_segments(job_id, 16)  # paused, but already split into segments
    assert manager.get(job_id).segments == 4


async def test_connections_refused_on_a_finished_job(manager, file_server, tmp_path):
    job_id = manager.add(file_server.url("1mb.bin"), None, tmp_path, segments=2)
    await drain(manager)
    assert manager.get(job_id).status == "done"
    with pytest.raises(ValueError):
        manager.set_segments(job_id, 8)
    assert manager.get(job_id).segments == 2
