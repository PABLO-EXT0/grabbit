import asyncio

import pytest

from grabbit.core import queue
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


async def finished(manager, server, folder, name="1mb.bin"):
    job_id = manager.add(server.url(name), None, folder)
    await drain(manager)
    return manager.get(job_id)


async def test_rename_keeps_the_type_and_never_overwrites(manager, file_server, tmp_path):
    job = await finished(manager, file_server, tmp_path)
    (tmp_path / "taken.bin").write_bytes(b"mine")
    for bad in ("taken", "taken.bin", "", "..."):
        with pytest.raises(ValueError):
            manager.rename(job.id, bad)
    assert (tmp_path / "taken.bin").read_bytes() == b"mine"
    manager.rename(job.id, "../../Holiday")  # only the last part counts
    assert manager.get(job.id).path == tmp_path / "Holiday.bin"
    assert (tmp_path / "Holiday.bin").is_file() and not job.path.exists()
    manager.rename(job.id, "again.BIN")
    assert manager.get(job.id).path.name == "again.BIN"


async def test_only_a_finished_download_can_be_renamed(manager, file_server, tmp_path):
    del file_server.files["1mb.bin"]
    job = await finished(manager, file_server, tmp_path)
    with pytest.raises(ValueError):
        manager.rename(job.id, "x")


@pytest.mark.parametrize("delete_file", [False, True])
async def test_remove_deletes_the_file_only_when_asked(manager, file_server, tmp_path, delete_file):
    job = await finished(manager, file_server, tmp_path)
    await manager.remove(job.id, delete_file=delete_file)
    assert manager.list() == []
    assert job.path.exists() != delete_file


async def test_remove_spares_a_file_another_entry_shows(manager, file_server, tmp_path):
    first = await finished(manager, file_server, tmp_path)
    first.path.unlink()
    second = await finished(manager, file_server, tmp_path)
    assert second.path == first.path
    await manager.remove(first.id, delete_file=True)
    assert second.path.is_file()


@pytest.mark.parametrize("end", ["failed", "cancelled"])
async def test_an_ended_download_can_be_started_again(manager, file_server, tmp_path, end):
    data = file_server.files.pop("1mb.bin")
    job = await finished(manager, file_server, tmp_path)
    if end == "cancelled":
        await manager.cancel(job.id)
    assert manager.get(job.id).status == end
    file_server.files["1mb.bin"] = data
    manager.redownload(job.id)
    await drain(manager)
    assert manager.get(job.id).path.read_bytes() == data


async def test_hold_stops_downloads_and_release_finishes_them(manager, file_server, tmp_path):
    file_server.delay = 0.05
    job_id = manager.add(file_server.url("50mb.bin"), None, tmp_path)
    await until(lambda: manager.get(job_id).downloaded > 0)
    manager.hold(True)
    await until(lambda: not manager.active())
    waiting = manager.add(file_server.url("1mb.bin"), None, tmp_path)
    await asyncio.sleep(0.6)
    assert statuses(manager) == ["queued", "queued"]
    file_server.delay = 0.0
    manager.hold(False)
    await drain(manager)
    assert manager.get(waiting).status == manager.get(job_id).status == "done"


async def test_page_downloads_run_two_at_a_time_and_apart(tmp_path, monkeypatch):
    starts = []

    async def engine(db, job, client, **options):
        starts.append((job.kind, asyncio.get_running_loop().time()))
        await asyncio.sleep(0.8)
        raise OSError("enough")

    monkeypatch.setattr(queue, "download_ytdlp", engine)
    monkeypatch.setattr(queue, "download", engine)
    async with Manager(tmp_path / "jobs.db", site_gap=0.3) as manager:
        manager.max_jobs = 5
        manager._queue.pacer.rng = lambda: 0.5  # no jitter: the gap is exact
        for n in range(3):
            manager.add(f"http://x/watch/{n}", kind="ytdlp")
        manager.add("http://x/file.bin")
        await drain(manager)
    pages = [at for kind, at in starts if kind == "ytdlp"]
    # The gap is enforced between claims; these times are taken when each engine task starts, and
    # coarse clocks (~16 ms on Windows) blur them, so allow a little slack.
    slack = 0.05
    assert pages[1] - pages[0] >= 0.3 - slack
    assert pages[2] - pages[0] >= 0.8 - slack  # waited for a place
    assert [kind for kind, _ in starts][1] == "file"  # which files don't need


async def test_no_finished_event_when_the_run_only_failed(tmp_path, file_server):
    async with Manager(tmp_path / "jobs.db", backoff=0.01, interval=0.05) as manager:
        events = manager.subscribe_queue_events()
        job_id = manager.add(file_server.url("missing.bin"), None, tmp_path, segments=1)
        await until(lambda: manager.get(job_id).status == "failed")
        await asyncio.sleep(0.4)
        assert all(e.kind != "finished" for e in drain_events(events))


async def test_no_finished_event_while_a_job_is_paused(tmp_path, file_server):
    async with Manager(tmp_path / "jobs.db", interval=0.05) as manager:
        events = manager.subscribe_queue_events()
        manager.hold(True)
        waiting = manager.add(file_server.url("1mb.bin"), None, tmp_path, segments=1)
        await manager.pause(waiting)
        manager.hold(False)
        other = manager.add(file_server.url("1mb.bin"), None, tmp_path, segments=1)
        await until(lambda: manager.get(other).status == "done")
        await asyncio.sleep(0.4)
        assert manager.get(waiting).status == "paused"
        assert all(e.kind != "finished" for e in drain_events(events))


def drain_events(events):
    found = []
    while not events.empty():
        found.append(events.get_nowait())
    return found


def test_finished_log_keys_and_migration(tmp_path):
    import sqlite3

    from grabbit.core.db import Database, page_key

    assert page_key("https://Site.test/videos/x/#t") == page_key("http://site.test/videos/x")
    assert page_key("https://s.test/?video=abc&utm=1") == "s.test?video=abc"
    old = tmp_path / "old.db"
    con = sqlite3.connect(old)
    con.execute(
        "CREATE TABLE jobs (id INTEGER PRIMARY KEY AUTOINCREMENT, url TEXT NOT NULL,"
        " headers TEXT NOT NULL DEFAULT '{}', dest TEXT NOT NULL, segments INTEGER NOT NULL,"
        " status TEXT NOT NULL DEFAULT 'queued', path TEXT, size INTEGER,"
        " downloaded INTEGER NOT NULL DEFAULT 0, etag TEXT, last_modified TEXT, error TEXT,"
        " created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)"
    )
    con.commit()
    con.close()
    db = Database(old)
    assert not db.is_finished("https://s.test/videos/x/")
    db.mark_finished("https://s.test/videos/x/")
    db.close()
    assert Database(old).is_finished("https://s.test/videos/x")


def test_page_key_keeps_the_query_without_video_param():
    from grabbit.core.db import page_key

    assert page_key("https://s.test/watch?id=7") != page_key("https://s.test/watch?id=8")
    assert page_key("https://s.test/watch/?id=7#x") == "s.test/watch?id=7"


def test_finished_log_backfills_done_jobs_once(tmp_path):
    import sqlite3

    from grabbit.core.db import Database

    old = tmp_path / "old2.db"
    con = sqlite3.connect(old)
    con.execute(
        "CREATE TABLE jobs (id INTEGER PRIMARY KEY AUTOINCREMENT, url TEXT NOT NULL,"
        " headers TEXT NOT NULL DEFAULT '{}', dest TEXT NOT NULL, segments INTEGER NOT NULL,"
        " status TEXT NOT NULL DEFAULT 'queued', path TEXT, size INTEGER,"
        " downloaded INTEGER NOT NULL DEFAULT 0, etag TEXT, last_modified TEXT, error TEXT,"
        " created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, page_url TEXT)"
    )
    con.execute(
        "INSERT INTO jobs (url, dest, segments, status, page_url) VALUES ('http://x/a','d',1,'done','https://s.test/videos/a/')"
    )
    con.execute(
        "INSERT INTO jobs (url, dest, segments, status, page_url) VALUES ('http://x/b','d',1,'queued','https://s.test/videos/b/')"
    )
    con.commit()
    con.close()
    db = Database(old)
    assert db.is_finished("https://s.test/videos/a")
    assert not db.is_finished("https://s.test/videos/b")
    db.close()
    Database(old).close()  # reopening is harmless
