import asyncio
import json
import os
import shutil
import sys
from contextlib import suppress

import pytest

from grabbit.core import compress, osutil
from grabbit.core.api import Manager
from grabbit.core.settings import Settings
from tests.helpers import until

from .media import AAC, AUDIO, ffmpeg

needs_ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg")


def test_thread_args(monkeypatch):
    monkeypatch.setattr(os, "cpu_count", lambda: 8)
    assert compress.thread_count() == 4
    assert compress.encoder_threads(False) == ["-threads", "4"]
    assert compress.encoder_threads(True) == [
        "-x265-params", "pools=4:frame-threads=1", "-threads", "4",
    ]  # fmt: skip
    monkeypatch.setattr(os, "cpu_count", lambda: None)
    assert compress.thread_count() == 1


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX nice")
def test_priority_helper():
    import subprocess

    child = subprocess.Popen(["sleep", "5"])
    try:
        osutil.lower_priority(child.pid)
        assert os.getpriority(os.PRIO_PROCESS, child.pid) >= 15
    finally:
        child.kill()
        child.wait()
    osutil.lower_priority(2**22)  # no such process: ignored


def test_windows_priority_flag(monkeypatch):
    monkeypatch.setattr(osutil, "WINDOWS", True)
    monkeypatch.setattr(osutil.subprocess, "CREATE_NO_WINDOW", 0x08000000, raising=False)
    assert osutil.low_priority()["creationflags"] & 0x00004000


def test_old_settings_json_keeps_everything():
    old = json.dumps({"theme": "dark", "compress": "balanced"})
    settings = Settings.from_json(old)
    # "dark" was written for everybody while there was only one look, so it is no choice.
    assert (settings.theme, settings.compress) == ("auto", "balanced")
    kept = Settings.from_json(json.dumps({"theme": "light", "compress": "balanced"}))
    assert (kept.theme, kept.compress) == ("light", "balanced")
    assert settings.compress_after_download is False
    assert Settings.from_json('{"compress_after_download": "yes"}') == Settings()


async def test_no_auto_compress_when_flag_off(tmp_path, file_server, monkeypatch):
    seen = _fake_compress(monkeypatch, compress.Result("skipped", "test"))
    async with Manager(tmp_path / "j.db") as manager:
        settings = manager.settings
        settings.compress = "balanced"
        manager.save_settings(settings)
        await _download(manager, file_server, tmp_path)
        assert not seen
        settings.compress_after_download = True
        manager.save_settings(settings)
        await _download(manager, file_server, tmp_path)
    assert [preset for _, preset in seen] == ["balanced"]


def _fake_compress(monkeypatch, result, gate=None):
    seen = []

    async def fake(src, preset, *args, **kwargs):
        seen.append((src.name, preset))
        if gate:
            await gate.wait()
        return result

    monkeypatch.setattr("grabbit.core.compressq.compress_video", fake)
    monkeypatch.setenv("GRABBIT_FFMPEG", sys.executable)  # any existing executable
    return seen


def _auto_on(manager, preset="balanced"):
    settings = manager.settings
    settings.compress, settings.compress_after_download = preset, True
    manager.save_settings(settings)


async def _download(manager, file_server, tmp_path):
    job_id = manager.add(file_server.url("1mb.bin"), None, tmp_path)
    await asyncio.wait_for(manager.wait_idle(), 30)
    return job_id


def _done_video(manager, tmp_path, name="clip.mp4"):
    out = tmp_path / name
    ffmpeg(
        tmp_path,
        *("-f", "lavfi", "-i", "testsrc2=size=320x240:rate=15:duration=3"),
        *AUDIO,
        *("-c:v", "libx264", "-preset", "ultrafast", "-b:v", "3M", "-pix_fmt", "yuv420p"),
        *AAC,
        str(out),
    )
    job_id = manager.add(f"http://127.0.0.1:1/{name}", dest=tmp_path)
    manager._db.update(job_id, status="done", path=str(out), size=out.stat().st_size)
    return job_id, out


async def _wait_idle(manager):
    for _ in range(600):
        if not manager.compressing:
            return
        await asyncio.sleep(0.05)
    raise AssertionError("compression never finished")


@needs_ffmpeg
async def test_compress_later_swaps(tmp_path):
    async with Manager(tmp_path / "j.db") as manager:
        manager.hold(True)
        job_id, out = _done_video(manager, tmp_path)
        before = out.stat().st_size
        events = manager.subscribe_compress()
        assert manager.compress_later([job_id, 9999], "balanced") == [job_id]
        await _wait_idle(manager)
        job = manager._db.get(job_id)
        assert job.compressed_from == before
        assert out.stat().st_size < before == job.compressed_from
        assert job.size == out.stat().st_size
        assert not list(tmp_path.glob("*.tmp"))
        states = []
        while not events.empty():
            states.append(events.get_nowait().state)
        assert states[0] == "queued" and states[-1] == "compressed"


@needs_ffmpeg
async def test_other_container_gets_mp4_suffix(tmp_path):
    async with Manager(tmp_path / "j.db") as manager:
        manager.hold(True)
        job_id, out = _done_video(manager, tmp_path, "clip.avi")
        before = out.stat().st_size
        manager.compress_later([job_id], "balanced")
        await _wait_idle(manager)
        job = manager._db.get(job_id)
        assert job.path == tmp_path / "clip.mp4"
        assert job.path.is_file() and not out.exists()
        assert job.compressed_from == before and job.size == job.path.stat().st_size
        assert job.path.read_bytes()[4:8] == b"ftyp"


@needs_ffmpeg
async def test_changed_file_is_not_replaced(tmp_path, monkeypatch):
    from grabbit.core import compressq

    async with Manager(tmp_path / "j.db") as manager:
        manager.hold(True)
        job_id, out = _done_video(manager, tmp_path)
        real = compressq.compress_video

        async def touch_then_compress(*args, **kwargs):
            result = await real(*args, **kwargs)
            out.write_bytes(out.read_bytes() + b"x")  # edited while encoding
            return result

        monkeypatch.setattr(compressq, "compress_video", touch_then_compress)
        events = manager.subscribe_compress()
        manager.compress_later([job_id], "balanced")
        await _wait_idle(manager)
        states = []
        while not events.empty():
            event = events.get_nowait()
            states.append((event.state, event.reason))
        assert states[-1] == ("skipped", "file changed")
        assert out.read_bytes().endswith(b"x")
        assert not manager._db.get(job_id).compressed_from
        assert not list(tmp_path.glob("*.tmp"))


@needs_ffmpeg
async def test_db_failure_keeps_original(tmp_path, monkeypatch):
    async with Manager(tmp_path / "j.db") as manager:
        manager.hold(True)
        job_id, out = _done_video(manager, tmp_path, "clip.mov")
        data = out.read_bytes()

        def boom(*args, **kwargs):
            raise RuntimeError("db down")

        events = manager.subscribe_compress()
        manager.compress_later([job_id], "balanced")
        monkeypatch.setattr(manager._db, "update", boom)  # the worker has not started yet
        await _wait_idle(manager)
        monkeypatch.undo()
        assert out.read_bytes() == data
        assert not (tmp_path / "clip.mp4").exists()
        assert not list(tmp_path.glob("*.tmp"))
        assert events.get_nowait().state == "queued"


@needs_ffmpeg
async def test_cancel_keeps_original(tmp_path):
    async with Manager(tmp_path / "j.db") as manager:
        manager.hold(True)
        job_id, out = _done_video(manager, tmp_path)
        data = out.read_bytes()
        manager.compress_later([job_id], "small")
        await asyncio.sleep(0)
        await manager.cancel_compress()
        assert not manager.compressing
        with suppress(OSError):
            await asyncio.sleep(0.1)
        assert out.read_bytes() == data
        assert not list(tmp_path.glob("*.tmp"))
        assert not manager._db.get(job_id).compressed_from


async def test_only_done_jobs_with_files(tmp_path):
    async with Manager(tmp_path / "j.db") as manager:
        manager.hold(True)
        queued = manager.add("http://127.0.0.1:1/a.mp4", dest=tmp_path)
        gone = manager.add("http://127.0.0.1:1/b.mp4", dest=tmp_path)
        manager._db.update(gone, status="done", path=str(tmp_path / "missing.mp4"))
        assert manager.compress_later([queued, gone], "light") == []
        with pytest.raises(ValueError):
            manager.compress_later([queued], "off")


@pytest.mark.parametrize(
    ("result", "note"),
    [
        (compress.Result("failed", "ffmpeg exited 1"), "Auto-compress failed"),
        (compress.Result("skipped", "no smaller"), None),
    ],
)
async def test_auto_compress_says_only_that_it_failed(
    tmp_path, file_server, monkeypatch, result, note
):
    _fake_compress(monkeypatch, result)
    async with Manager(tmp_path / "j.db") as manager:
        _auto_on(manager)
        job = manager.get(await _download(manager, file_server, tmp_path))
        assert job.status == "done" and not job.compress_queued
        assert (job.error or "").startswith(note) if note else job.error is None


async def test_missing_ffmpeg_returns_message(tmp_path, file_server, monkeypatch):
    async with Manager(tmp_path / "j.db") as manager:
        _auto_on(manager)
        monkeypatch.setenv("GRABBIT_FFMPEG", str(tmp_path / "no-such-ffmpeg"))
        error = manager.get(await _download(manager, file_server, tmp_path)).error
        assert error.startswith("Auto-compress failed") and "ffmpeg" in error


async def test_compressing_holds_no_download_slot_and_survives_a_restart(
    tmp_path, file_server, monkeypatch
):
    gate = asyncio.Event()  # the first compression never ends by itself
    seen = _fake_compress(monkeypatch, compress.Result("skipped", "test"), gate)
    async with Manager(tmp_path / "j.db") as manager:
        manager.max_jobs = 1
        _auto_on(manager)
        first = manager.add(file_server.url("1mb.bin"), None, tmp_path)
        second = manager.add(file_server.url("1mb.bin"), None, tmp_path)
        await until(lambda: manager.get(second).status == "done")
        assert len(seen) == 1 and manager.get(first).status == "done"  # one at a time
    gate.set()
    async with Manager(tmp_path / "j.db") as manager:
        await asyncio.wait_for(manager.wait_idle(), 30)
        assert not any(job.compress_queued for job in manager.list())
    assert len(seen) == 3  # the interrupted one again, then the one that waited


async def test_removing_a_job_being_compressed_stops_that_one_only(
    tmp_path, file_server, monkeypatch
):
    gate = asyncio.Event()
    seen = _fake_compress(monkeypatch, compress.Result("skipped", "test"), gate)
    async with Manager(tmp_path / "j.db") as manager:
        manager.max_jobs = 1  # so that the first one added is the first to be compressed
        _auto_on(manager)
        first = manager.add(file_server.url("1mb.bin"), None, tmp_path)
        second = manager.add(file_server.url("1mb.bin"), None, tmp_path)
        await until(lambda: manager.get(second).status == "done" and len(seen) == 1)
        await asyncio.wait_for(manager.remove(first), 5)
        await until(lambda: len(seen) == 2)
        gate.set()
        await asyncio.wait_for(manager.wait_idle(), 30)


def test_compress_tab_preset_is_independent():
    s = Settings(compress="small")
    assert s.tab_preset() == "small"  # unset: follows the Settings preset
    s.compress_tab = "light"
    s.validate()
    assert (s.compress, s.tab_preset()) == ("small", "light")
    assert Settings.from_json(s.to_json()).compress_tab == "light"
    assert Settings.from_json('{"compress": "small"}').tab_preset() == "small"
    assert Settings.from_json('{"compress_tab": "bogus"}') == Settings()


async def test_auto_compress_uses_settings_preset_not_tab(tmp_path, file_server, monkeypatch):
    seen = _fake_compress(monkeypatch, compress.Result("skipped", "test"))
    async with Manager(tmp_path / "j.db") as manager:
        settings = manager.settings
        settings.compress, settings.compress_tab = "small", "light"
        settings.compress_after_download = True
        manager.save_settings(settings)
        await _download(manager, file_server, tmp_path)
    assert [preset for _, preset in seen] == ["small"]


async def test_queued_preset_is_read_at_run_time(tmp_path, monkeypatch):
    from grabbit.core import compressq

    seen = []

    async def fake(src, preset, *args, **kwargs):
        seen.append((src.name, preset))
        await asyncio.sleep(0.05)
        return compress.Result("skipped", "test")

    monkeypatch.setattr(compressq, "compress_video", fake)
    monkeypatch.setattr(compressq, "find_tool", lambda name: "/bin/true")
    async with Manager(tmp_path / "j.db") as manager:
        manager.hold(True)
        ids = []
        for name in ("a.mp4", "b.mp4"):
            path = tmp_path / name
            path.write_bytes(b"x")
            job_id = manager.add(f"http://127.0.0.1:1/{name}", dest=tmp_path)
            manager._db.update(job_id, status="done", path=str(path), size=1)
            ids.append(job_id)
        first, second = ids
        assert manager.compress_later(ids, "light") == ids
        await asyncio.sleep(0)  # the worker starts the first job
        assert manager.set_compress_preset([first, second], "small") == [second]  # first is running
        assert manager.compress_later([first], "balanced") == []  # running: left alone
        assert manager.compress_later([second], "balanced") == [second]  # re-queue updates it
        assert manager._db.get(second).compress_preset == "balanced"
        assert manager.set_compress_preset([second], "small") == [second]
        await _wait_idle(manager)
        assert seen == [("a.mp4", "light"), ("b.mp4", "small")]
        assert manager.set_compress_preset([second], "light") == []  # no longer queued
        with pytest.raises(ValueError):
            manager.set_compress_preset([second], "off")


def test_old_database_gains_preset_column(tmp_path):
    import sqlite3

    from grabbit.core.db import Database

    path = tmp_path / "old.db"
    con = sqlite3.connect(path)
    con.execute(
        "CREATE TABLE jobs (id INTEGER PRIMARY KEY AUTOINCREMENT, url TEXT NOT NULL,"
        " headers TEXT NOT NULL, dest TEXT NOT NULL, segments INTEGER NOT NULL,"
        " status TEXT NOT NULL DEFAULT 'queued', path TEXT, size INTEGER,"
        " downloaded INTEGER NOT NULL DEFAULT 0, etag TEXT, last_modified TEXT,"
        " error TEXT, created_at TEXT NOT NULL DEFAULT '')"
    )
    con.execute("INSERT INTO jobs (url, headers, dest, segments) VALUES ('u', '{}', 'd', 1)")
    con.commit()
    con.close()
    db = Database(path)
    assert db.get(1).compress_preset is None and db.get(1).url == "u"


def test_compress_page_populates_on_init_and_navigation(tmp_path):
    from PySide6.QtWidgets import QApplication

    from grabbit.app.service import AppService
    from grabbit.app.service import Settings as AppSettings
    from grabbit.app.window import MainWindow

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    _app = QApplication.instance() or QApplication([])
    video = tmp_path / "ready.mp4"
    video.write_bytes(b"0" * 16)
    manager = Manager(tmp_path / "j.db")
    manager.hold(True)
    settings = manager.settings
    settings.compress = "off"
    settings.compress_after_download = False
    manager.save_settings(settings)
    job_id = manager.add("http://127.0.0.1:1/ready.mp4", dest=tmp_path)
    manager._db.update(job_id, status="done", path=str(video), size=16)

    app_settings = AppSettings(tmp_path / "gui.ini")
    app_settings.folder = tmp_path
    service = AppService(manager, app_settings)
    window = MainWindow(service)
    try:
        assert len(window.compress_page.grid.tiles) == 1
        assert window.compress_page.count_label.text() == "1 video ready"
        assert window.compress_page.grid.tiles[0].title == "ready"

        second = tmp_path / "second.mp4"
        second.write_bytes(b"1" * 32)
        second_id = manager.add("http://127.0.0.1:1/second.mp4", dest=tmp_path)
        manager._db.update(second_id, status="done", path=str(second), size=32)

        window.show_page("compress")
        assert len(window.compress_page.grid.tiles) == 2
        assert window.compress_page.count_label.text() == "2 videos ready"
    finally:
        window.close()


def test_compress_page_banner_savings_and_inline_preset(tmp_path):
    from PySide6.QtWidgets import QApplication

    from grabbit.app.dialogs import COMPRESS_LABELS
    from grabbit.app.pages import CompressPage
    from grabbit.app.service import AppService
    from grabbit.app.service import Settings as AppSettings
    from grabbit.core.compressq import CompressEvent

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    _app = QApplication.instance() or QApplication([])

    video = tmp_path / "sample.mp4"
    video.write_bytes(b"0" * 68)
    manager = Manager(tmp_path / "j.db")
    manager.hold(True)
    settings = manager.settings
    settings.compress = "off"
    manager.save_settings(settings)
    job_id = manager.add("http://127.0.0.1:1/sample.mp4", dest=tmp_path)
    manager._db.update(job_id, status="done", path=str(video), size=68, compressed_from=120)

    app_settings = AppSettings(tmp_path / "gui.ini")
    app_settings.folder = tmp_path
    service = AppService(manager, app_settings)
    page = CompressPage(service)
    try:
        # 1. Auto-compress banner reflects Off and updates on reload()
        assert page.mode_banner.text() == "Auto-compress on download: Off (compress here manually)"
        settings.compress = "balanced"
        manager.save_settings(settings)
        page.reload()
        assert (
            page.mode_banner.text() == f"Auto-compress on download: {COMPRESS_LABELS['balanced']}"
        )

        # 2. Live progress bar hidden when idle
        assert page.active_label.text() == "No videos yet"
        assert page.active_bar.isHidden()

        def tile():
            [only] = page.grid.tiles
            return only

        # 3. What was saved, when compressed_from > size
        page.hide_done.setChecked(False)
        assert "→" in tile().state and "(-43%)" in tile().state
        assert tile().chip == ""

        # 4. The choice on a queued video's picture updates the database and its words
        manager._db.update(job_id, compress_preset="light")
        called = []

        def fake_set_preset(ids, preset):
            called.append((list(ids), preset))
            manager._db.update(ids[0], compress_preset=preset)
            return list(ids)

        manager.set_compress_preset = fake_set_preset
        page.apply(CompressEvent(job_id, "queued"))
        assert page.active_label.text() == "1 queued"
        assert page.active_bar.isHidden()
        assert tile().state == f"Queued ({COMPRESS_LABELS['light']})"
        assert tile().chip == "Light"
        menu = page.preset_menu(job_id)
        assert [a.data() for a in menu.actions() if a.isChecked()] == ["light"]
        next(a for a in menu.actions() if a.data() == "small").trigger()
        assert called == [([job_id], "small")]
        assert tile().state == f"Queued ({COMPRESS_LABELS['small']})"

        # 5. Compressing: no choice any more, and the progress bar shows
        page.apply(CompressEvent(job_id, "compressing", pct=42))
        assert tile().chip == ""
        assert tile().state == "Compressing 42%"
        assert page.active_label.text() == "Compressing sample.mp4"
        assert page.stage.detail.text() == "42%"
        assert not page.active_bar.isHidden()
        assert page.active_bar.value() == 42

        # 6. Skipped / failed / compressed states
        page.apply(CompressEvent(job_id, "skipped", reason="not smaller"))
        assert tile().state == "Skipped: not smaller"
        assert page.active_label.text() == "Pick videos below"
        assert page.active_bar.isHidden()

        page.apply(CompressEvent(job_id, "failed", reason="ffmpeg exited 1"))
        assert tile().state == "Failed: ffmpeg exited 1" and tile().bad

        page.apply(CompressEvent(job_id, "compressed", before=120, after=68))
        assert page.active_label.text() == "Pick videos below"
        assert page.active_bar.isHidden()
        assert "→" in tile().state and "(-43%)" in tile().state
    finally:
        page.close()


def _finished(manager, path, size, **fields):
    job_id = manager.add(f"http://127.0.0.1:1/{path.name}", dest=path.parent)
    manager._db.update(job_id, status="done", path=str(path), size=size, **fields)
    return job_id


@pytest.mark.parametrize("backup", [".compress.bak", ".bak"])
async def test_a_swap_killed_halfway_gets_the_original_back(tmp_path, backup):
    out = tmp_path / "clip.mp4"
    async with Manager(tmp_path / "j.db") as manager:
        manager.hold(True)
        _finished(manager, out, 8)
    (tmp_path / f"clip.mp4{backup}").write_bytes(b"original")
    (tmp_path / "clip.mp4.compress.tmp").write_bytes(b"half")
    Manager(tmp_path / "j.db")
    assert out.read_bytes() == b"original"
    assert sorted(p.name for p in tmp_path.glob("clip*")) == ["clip.mp4"]


@pytest.mark.parametrize(
    ("size", "compressed_from", "kept"), [(8, None, b"original"), (3, 8, b"new")]
)
async def test_a_swap_killed_before_the_cleanup(tmp_path, size, compressed_from, kept):
    out = tmp_path / "clip.mp4"
    async with Manager(tmp_path / "j.db") as manager:
        manager.hold(True)
        _finished(manager, out, size, compressed_from=compressed_from)
    out.write_bytes(b"new")
    (tmp_path / "clip.mp4.compress.bak").write_bytes(b"original")
    Manager(tmp_path / "j.db")
    assert out.read_bytes() == kept
    assert sorted(p.name for p in tmp_path.glob("clip*")) == ["clip.mp4"]


async def test_the_sweep_removes_leftovers_but_not_of_a_job_in_use(tmp_path):
    out = tmp_path / "clip.mp4"
    async with Manager(tmp_path / "j.db") as manager:
        manager.hold(True)
        job_id = manager.add("http://127.0.0.1:1/clip.mp4", dest=tmp_path)
        manager._db.update(job_id, status="paused", path=str(out))
        leftover = tmp_path / "clip.mp4.part.compress.tmp"
        leftover.write_bytes(b"half")
        (tmp_path / "clip.mp4.bak").write_bytes(b"the user's own")
        with manager._queue._lock(job_id):  # another process is compressing it
            manager._compress.sweep()
            assert leftover.exists()
        manager._compress.sweep()
        assert not leftover.exists()
        assert (tmp_path / "clip.mp4.bak").exists() and not out.exists()
