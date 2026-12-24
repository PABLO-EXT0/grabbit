"""Regression tests for the queue's side of the backend review (D6 to D32)."""

import asyncio
import errno
import json
import shutil
import sqlite3
import sys
from pathlib import Path

import pytest

from grabbit.app.service import AppService
from grabbit.app.service import Settings as GuiSettings
from grabbit.core import queue
from grabbit.core.api import Manager
from grabbit.core.db import Database, page_key
from grabbit.core.rules import SiteRule
from grabbit.core.streams import ytdlp
from tests.helpers import drain, until

from .media import AAC, AUDIO, ffmpeg

needs_ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg")


@pytest.fixture
async def manager(tmp_path):
    async with Manager(tmp_path / "jobs.db", backoff=0.01, interval=0.05, site_gap=0) as manager:
        yield manager


@pytest.fixture
def idle(tmp_path):
    """A manager whose queue does not run."""
    return Manager(tmp_path / "jobs.db")


async def test_one_job_that_cannot_start_does_not_stop_the_queue(manager, file_server, tmp_path):
    real = manager._queue._lock

    def lock(job_id):
        if job_id == 1:
            raise OSError(errno.ENOSPC, "No space left on device")
        return real(job_id)

    manager._queue._lock = lock
    bad = manager.add(file_server.url("1mb.bin"), None, tmp_path)
    good = manager.add(file_server.url("1mb.bin"), None, tmp_path)
    await until(lambda: manager.get(good).status == "done")
    assert manager.get(bad).status == "queued"
    manager._queue._lock = real
    await until(lambda: manager.get(bad).status == "done")


async def test_an_unexpected_error_does_not_end_the_scheduler(manager, file_server, tmp_path):
    real, failed = manager._queue.refresh_settings, []

    def once():
        if not failed:
            failed.append(True)
            raise RuntimeError("anything")
        real()

    manager._queue.refresh_settings = once
    job_id = manager.add(file_server.url("1mb.bin"), None, tmp_path)
    await until(lambda: manager.get(job_id).status == "done")
    assert failed


def test_unreadable_headers_do_not_take_the_list_down(idle, tmp_path):
    job_id = idle.add("http://a.test/1.bin", None, tmp_path)
    idle._db.update(job_id, headers="not json")
    assert [job.headers for job in idle.list()] == [{}]


async def test_a_429_is_left_to_the_queue(manager, file_server, tmp_path):
    file_server.errors, file_server.error_status = 100, 429
    job_id = manager.add(file_server.url("1mb.bin"), None, tmp_path, segments=1)
    await until(lambda: manager.rate_limit_wait(manager.get(job_id)) > 0)
    await asyncio.sleep(0.5)
    assert sum(method == "GET" for method, _, _ in file_server.requests) == 1
    assert manager.get(job_id).status == "queued"


async def test_an_expired_link_nobody_replaces_fails(manager, file_server, tmp_path, monkeypatch):
    monkeypatch.setattr(queue, "LINK_SILENCE", 0.6)
    job_id = manager.add(
        file_server.url("gone.mp4"), None, tmp_path, page_url=file_server.url("watch")
    )
    listed = manager.add("http://a.test/watch", None, tmp_path, needs_link=True)
    await until(lambda: manager.get(job_id).link_state == "need")
    for _ in range(5):  # while the extension asks, the job waits for it
        manager._queue._contact = asyncio.get_running_loop().time()
        await asyncio.sleep(0.2)
    assert manager.get(job_id).status == "queued"
    await until(lambda: manager.get(job_id).status == "failed")
    assert "404" in manager.get(job_id).error
    assert manager.get(listed).status == "queued"  # never had a link: waits as long as it takes


async def test_a_failure_that_cannot_be_saved_holds_the_queue(
    manager, file_server, tmp_path, monkeypatch
):
    monkeypatch.setattr(queue, "DB_WAIT", 0.5)
    events = manager.subscribe_queue_events()
    real, full = manager._db.update, [True]

    def update(job_id, **fields):
        if full and fields.get("status") in ("failed", "done", "queued"):
            raise sqlite3.OperationalError("database or disk is full")
        real(job_id, **fields)

    manager._db.update = update
    job_id = manager.add(file_server.url("1mb.bin"), None, tmp_path, segments=1)
    event = await asyncio.wait_for(events.get(), 10)
    assert event.kind == "database_error" and "full" in event.message
    sent = len(file_server.requests)
    await asyncio.sleep(1)
    assert len(file_server.requests) == sent  # no restarting in a loop
    full.clear()
    await until(lambda: manager.get(job_id).status == "failed")
    assert "Disk full" in manager.get(job_id).error


def test_a_download_done_before_any_progress_counts_as_a_good_reply(idle, tmp_path):
    job_id = idle.add("http://a.test/1.bin", None, tmp_path)
    part = tmp_path / "1.bin.part"
    part.write_bytes(b"x")
    idle._db.update(job_id, status="running", path=tmp_path / "1.bin")
    idle._queue.pacer.limited("a.test", 0)
    for _ in range(5):
        idle._queue._first_reply[job_id] = ("a.test", 0.0)
        part.write_bytes(b"x")
        idle._db.update(job_id, status="running")
        idle._queue._complete(job_id)
    assert idle._queue.pacer.gap("a.test") < 2.0


async def test_a_crash_after_the_last_rename_does_not_download_again(idle, file_server, tmp_path):
    data = file_server.files["1mb.bin"]
    job_id = idle.add(file_server.url("1mb.bin"), None, tmp_path)
    path = tmp_path / "1mb.bin"
    path.write_bytes(data)  # renamed, but the database never heard of it
    idle._db.update(job_id, status="queued", path=path, size=len(data), downloaded=len(data))
    await idle.check_files()
    assert idle.get(job_id).status == "queued"
    async with idle:
        await drain(idle)
    assert (idle.get(job_id).status, idle.get(job_id).path) == ("done", path)
    assert not file_server.requests and [p.name for p in tmp_path.glob("1mb*")] == ["1mb.bin"]


def test_a_link_to_another_host_leaves_the_old_cookies_behind(idle, tmp_path):
    job_id = idle.add(
        "http://cdn.a.test/v.mp4", {"Cookie": "s=1", "Referer": "http://a.test/"}, tmp_path
    )

    async def attach():
        idle._db.update(job_id, link_state="need")
        idle.attach_link(job_id, "http://other.test/v.mp4")

    asyncio.run(attach())
    assert idle.get(job_id).headers == {"Referer": "http://a.test/"}


def test_site_rules_apply_to_what_the_app_adds(idle, tmp_path):
    settings = idle.settings
    ruled = tmp_path / "ruled"
    settings.site_rules = [SiteRule("a.test", folder=str(ruled), max_segments=2)]
    idle.save_settings(settings)
    gui = GuiSettings(tmp_path / "ui.ini")
    gui.folder = tmp_path / "dl"
    service = AppService(idle, gui)
    for extra in ({}, {"folder": gui.folder, "segments": gui.segments}):  # what dialogs pass
        job = idle.get(service.add_download("http://a.test/v.mp4", **extra))
        assert (Path(job.dest), job.segments) == (ruled, 2)
    chosen = service.add_download("http://a.test/v.mp4", folder=tmp_path / "x", segments=5)
    assert (Path(idle.get(chosen).dest), idle.get(chosen).segments) == (tmp_path / "x", 5)
    other = idle.get(service.add_download("http://b.test/v.mp4"))
    assert (Path(other.dest), other.segments) == (gui.folder, gui.segments)


@needs_ffmpeg
@pytest.mark.parametrize("kind", ["stream", "link"])
async def test_the_speed_limit_reaches_every_engine(manager, tmp_path, monkeypatch, kind):
    seen = []

    async def engine(db, job, client, *, limiters, **options):
        seen.append(limiters)
        raise ytdlp.StreamError("seen")

    monkeypatch.setattr(queue, "download_stream" if kind == "stream" else "download_link", engine)
    job_id = manager.add("http://a.test/x", None, tmp_path, kind=kind)
    await until(lambda: manager.get(job_id).status == "failed")
    [limiters] = seen  # the one for everything, then the download's own
    assert limiters == (manager._queue.bucket, manager._queue.job_buckets[job_id])


@needs_ffmpeg
async def test_ytdlp_is_told_the_speed_limit(manager, file_server, tmp_path, monkeypatch):
    seen = tmp_path / "args"
    script = tmp_path / "yt-dlp"
    script.write_text(
        "import sys, json, pathlib\n"
        f"pathlib.Path({str(seen)!r}).write_text(json.dumps(sys.argv))\n"
        "print('ERROR: nope', file=sys.stderr); sys.exit(1)\n"
    )
    run = ytdlp._run  # Windows can't start a script by itself
    monkeypatch.setattr(ytdlp, "_run", lambda command, *a: run([sys.executable, *command], *a))
    real = shutil.which
    monkeypatch.setattr(
        shutil, "which", lambda n, *a: str(script) if n == "yt-dlp" else real(n, *a)
    )
    manager.set_speed_preset("half")
    page = file_server.url("watch")
    job_id = manager.add(page, None, tmp_path, kind="ytdlp", page_url=page)
    await until(lambda: manager.get(job_id).status == "failed")
    args = json.loads(seen.read_text())
    assert args[args.index("--limit-rate") + 1] == str(5 * 1024 * 1024)


async def test_go_first(idle, file_server, tmp_path):
    ids = [idle.add(file_server.url("1mb.bin"), None, tmp_path, segments=1) for _ in range(4)]
    idle.max_jobs = 1
    await idle.pause(ids[3])
    idle.go_first(ids[2])
    idle.go_first(ids[3])
    assert idle.get(ids[3]).status == "queued"
    order, events = [], idle.subscribe()
    async with idle:
        await drain(idle)
    while not events.empty():
        event = events.get_nowait()
        if event.status == "done" and event.job_id not in order:
            order.append(event.job_id)
    assert order == [ids[3], ids[2], ids[0], ids[1]]
    with pytest.raises(ValueError):
        idle.go_first(ids[0])


async def test_segment_progress_is_public(manager, file_server, tmp_path):
    job_id = manager.add(file_server.url("1mb.bin"), None, tmp_path, segments=2)
    await drain(manager)
    segments = manager.segments(job_id)
    assert sum(s.done for s in segments) == 1024 * 1024 and segments[0].start == 0


@needs_ffmpeg
async def test_the_core_makes_thumbnails_and_tells_the_length(idle, tmp_path):
    video = tmp_path / "v.mp4"
    ffmpeg(
        tmp_path,
        *("-f", "lavfi", "-i", "testsrc2=size=320x240:rate=15:duration=2"),
        *AUDIO,
        *("-c:v", "libx264", "-pix_fmt", "yuv420p"),
        *AAC,
        "-shortest",
        str(video),
    )
    job_id = idle.add("http://a.test/v.mp4", None, tmp_path)
    assert await idle.thumbnail(job_id) is None and await idle.duration(job_id) is None
    idle._db.update(job_id, status="done", path=video)
    assert (await idle.thumbnail(job_id, 160)).startswith(b"\x89PNG")
    assert 1.5 < await idle.duration(job_id) < 2.5


def test_an_older_database_keeps_its_rows(tmp_path):
    path = tmp_path / "old.db"
    old = sqlite3.connect(path)
    old.executescript(
        "CREATE TABLE jobs (id INTEGER PRIMARY KEY AUTOINCREMENT, url TEXT NOT NULL,"
        " headers TEXT NOT NULL, dest TEXT NOT NULL, segments INTEGER NOT NULL,"
        " status TEXT NOT NULL DEFAULT 'queued', path TEXT, size INTEGER,"
        " downloaded INTEGER NOT NULL DEFAULT 0, etag TEXT, last_modified TEXT, error TEXT,"
        " created_at TEXT NOT NULL DEFAULT '2024-01-01T00:00:00Z', page_url TEXT);"
        "INSERT INTO jobs (url, headers, dest, segments, page_url)"
        " VALUES ('http://cdn.test/v.mp4', '{}', '/tmp/', 8, 'http://WWW.a.test/watch/1#x');"
    )
    old.commit()
    old.close()
    db = Database(path)
    [job] = db.list()
    assert (job.url, job.site, job.priority) == ("http://cdn.test/v.mp4", "www.a.test", 0)
    assert job.page_key == page_key(job.page_url) and db.has_page("https://www.a.test/watch/1")


def test_the_list_follows_changes_from_here_and_elsewhere(idle, tmp_path):
    job_id = idle.add("http://a.test/1.bin", None, tmp_path)
    first = idle.list()[0]
    assert idle.list()[0] is first  # unchanged rows are not parsed again
    other = Manager(tmp_path / "jobs.db")
    other._db.update(job_id, downloaded=5)
    assert idle.list()[0].downloaded == 5
    idle._db.update(job_id, downloaded=6)
    assert idle.list()[0].downloaded == 6


async def test_the_compress_page_shows_what_waits_by_itself(idle, tmp_path):
    from PySide6.QtWidgets import QApplication

    from grabbit.app.compress_page import CompressPage

    app = QApplication.instance() or QApplication([])
    video = tmp_path / "v.mp4"
    video.write_bytes(b"x")
    job_id = idle.add("http://a.test/v.mp4", None, tmp_path)
    idle._db.update(job_id, status="done", path=video, compress_queued=2, compress_preset="small")
    page = CompressPage(AppService(idle, GuiSettings(tmp_path / "ui.ini")))
    page.reload()
    assert page._states == {job_id: "queued"} and page._listener
    page._listener.cancel()
    await page.pictures.close()
    page.deleteLater()
    app.processEvents()
