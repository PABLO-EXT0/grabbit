import asyncio

import pytest

from grabbit.core.api import Manager
from tests.helpers import drain, until


@pytest.fixture
async def manager(tmp_path):
    async with Manager(tmp_path / "jobs.db", backoff=0.01, interval=0.05) as manager:
        yield manager


def statuses(manager):
    return [job.status for job in manager.list()]


async def test_concurrency_limit(manager, file_server, tmp_path):
    manager.max_jobs = 2
    file_server.delay = 0.02
    for _ in range(5):
        manager.add(file_server.url("1mb.bin"), None, tmp_path, segments=1)
    peak = 0

    def done():
        nonlocal peak
        peak = max(peak, statuses(manager).count("running"))
        return statuses(manager) == ["done"] * 5

    await until(done)
    assert peak == 2
    assert file_server.peak == 2


async def test_limit_is_shared_between_managers(tmp_path, file_server):
    file_server.delay = 0.02
    db = tmp_path / "jobs.db"
    async with Manager(db) as first, Manager(db) as second:
        first.max_jobs = 1
        assert second.max_jobs == 1
        for _ in range(3):
            first.add(file_server.url("1mb.bin"), None, tmp_path, segments=1)
        await asyncio.wait_for(asyncio.gather(first.wait_idle(), second.wait_idle()), 20)
        await until(lambda: statuses(first) == ["done"] * 3)
    assert file_server.peak == 1


def test_max_jobs_must_be_positive(tmp_path):
    with pytest.raises(ValueError):
        Manager(tmp_path / "jobs.db").max_jobs = 0


async def test_control_from_another_manager(tmp_path, file_server):
    file_server.delay = 0.05
    db = tmp_path / "jobs.db"
    async with Manager(db, interval=0.05) as runner:
        job_id = runner.add(file_server.url("50mb.bin"), None, tmp_path)
        await until(lambda: runner.get(job_id).downloaded > 0)
        other = Manager(db)
        with pytest.raises(ValueError):
            other.resume(job_id)  # already running elsewhere
        await other.pause(job_id)
        await drain(runner)
        assert other.get(job_id).status == "paused"
        other.resume(job_id)
        await until(lambda: other.get(job_id).status == "running")
        await other.cancel(job_id)
        await drain(runner)
        assert other.get(job_id).status == "cancelled"
        await until(lambda: not (tmp_path / "50mb.bin.part").exists())


async def test_cancel_removes_partial_file(manager, file_server, tmp_path):
    file_server.delay = 0.05
    job_id = manager.add(file_server.url("50mb.bin"), None, tmp_path)
    await until(lambda: manager.get(job_id).downloaded > 0)
    await manager.cancel(job_id)
    job = manager.get(job_id)
    assert (job.status, job.path, job.downloaded) == ("cancelled", None, 0)
    assert not (tmp_path / "50mb.bin.part").exists()
    assert not (tmp_path / "50mb.bin").exists()


async def test_cancel_paused_job_removes_partial_file(manager, file_server, tmp_path):
    file_server.delay = 0.05
    job_id = manager.add(file_server.url("50mb.bin"), None, tmp_path)
    await until(lambda: manager.get(job_id).downloaded > 0)
    await manager.pause(job_id)
    await manager.cancel(job_id)
    assert not (tmp_path / "50mb.bin.part").exists()


async def test_invalid_transitions(manager, file_server, tmp_path):
    job_id = manager.add(file_server.url("1mb.bin"), None, tmp_path)
    await drain(manager)
    for action in (manager.pause, manager.cancel):
        with pytest.raises(ValueError):
            await action(job_id)
    with pytest.raises(ValueError):
        manager.resume(job_id)
    with pytest.raises(KeyError):
        await manager.pause(999)
    assert (tmp_path / "1mb.bin").exists()


async def test_pause_queued_job(tmp_path, file_server):
    manager = Manager(tmp_path / "jobs.db")  # not started
    job_id = manager.add(file_server.url("1mb.bin"), None, tmp_path)
    await manager.pause(job_id)
    async with manager:
        await drain(manager)
    assert manager.get(job_id).status == "paused"
    assert file_server.requests == []


async def test_close_leaves_jobs_queued_for_next_start(tmp_path, file_server):
    file_server.delay = 0.02
    db = tmp_path / "jobs.db"
    async with Manager(db, interval=0.05) as manager:
        job_id = manager.add(file_server.url("50mb.bin"), None, tmp_path)
        await until(lambda: manager.get(job_id).downloaded > 0)
    job = manager.get(job_id)
    assert job.status == "queued"
    assert job.downloaded > 0
    file_server.delay = 0
    async with Manager(db) as manager:
        await drain(manager)
        assert manager.get(job_id).status == "done"


async def test_a_paused_job_survives_a_restart_and_resumes(tmp_path, file_server, test_files):
    file_server.delay = 0.02
    db = tmp_path / "jobs.db"
    async with Manager(db, interval=0.05) as manager:
        job_id = manager.add(file_server.url("50mb.bin"), None, tmp_path)
        await until(lambda: manager.get(job_id).downloaded > 0)
        await manager.pause(job_id)
    file_server.delay = 0
    async with Manager(db) as manager:
        job = manager.get(job_id)
        assert job.status == "paused" and 0 < job.downloaded < job.size
        manager.resume(job_id)
        await drain(manager)
        assert manager.get(job_id).status == "done"
    assert (tmp_path / "50mb.bin").read_bytes() == test_files["50mb.bin"]


async def test_progress_events(manager, file_server, tmp_path):
    events = manager.subscribe()
    # slow enough for several progress reports, small enough that a slow machine stays in time
    file_server.delay = 0.05
    job_id = manager.add(file_server.url("1mb.bin"), None, tmp_path, segments=2)
    await drain(manager)
    seen = [events.get_nowait() for _ in range(events.qsize())]
    assert all(e.job_id == job_id for e in seen)
    assert seen[0].status == "queued"
    assert (seen[-1].status, seen[-1].downloaded) == ("done", seen[-1].size)
    moving = [e for e in seen if e.status == "running" and e.speed > 0]
    assert moving
    assert any(e.eta is not None and e.eta > 0 for e in moving)
    manager.unsubscribe(events)
    manager.add(file_server.url("1mb.bin"), None, tmp_path)
    assert events.empty()


async def test_slow_subscriber_keeps_latest_events(manager, file_server, tmp_path):
    events = manager.subscribe(maxsize=2)
    manager.add(file_server.url("1mb.bin"), None, tmp_path)
    await drain(manager)
    assert events.qsize() == 2
    events.get_nowait()
    assert events.get_nowait().status == "done"


async def test_remove_forgets_the_job_and_its_cookies(manager, file_server, tmp_path):
    secret = "session=s3cretc00kie"
    job_id = manager.add(file_server.url("1mb.bin"), {"Cookie": secret}, tmp_path)
    await drain(manager)
    await manager.remove(job_id)
    assert manager.list() == []
    with pytest.raises(KeyError):
        manager.get(job_id)
    assert (tmp_path / "1mb.bin").exists()
    # gone from the files too, not only from the table
    for file in tmp_path.glob("jobs.db*"):
        if file.is_file():
            assert secret.encode() not in file.read_bytes(), file.name


async def test_remove_running_job_deletes_its_partial_file(manager, file_server, tmp_path):
    file_server.delay = 0.05
    job_id = manager.add(file_server.url("50mb.bin"), None, tmp_path)
    await until(lambda: manager.get(job_id).downloaded > 0)
    await manager.remove(job_id)
    assert manager.list() == []
    assert not list(tmp_path.glob("50mb.bin*"))


async def test_remove_job_run_by_another_manager(tmp_path, file_server):
    file_server.delay = 0.05
    db = tmp_path / "jobs.db"
    async with Manager(db, interval=0.05) as runner:
        job_id = runner.add(file_server.url("50mb.bin"), None, tmp_path)
        await until(lambda: runner.get(job_id).downloaded > 0)
        await Manager(db).remove(job_id)
        await drain(runner)
        assert runner.list() == []
        assert not list(tmp_path.glob("50mb.bin*"))
