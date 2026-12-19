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
    assert (settings.theme, settings.compress) == ("dark", "balanced")
    assert settings.compress_after_download is False
    assert Settings.from_json('{"compress_after_download": "yes"}') == Settings()


async def test_no_auto_compress_when_flag_off(tmp_path, monkeypatch):
    async with Manager(tmp_path / "j.db") as manager:
        called = []

        async def fake(*a, **k):
            called.append(a)

        monkeypatch.setattr("grabbit.core.queue.compress_video", fake)
        job_id = manager.add("http://127.0.0.1:1/x.mp4", dest=tmp_path)
        manager._db.update(job_id, status="running", path=str(tmp_path / "x.mp4"))
        (tmp_path / "x.mp4.part").write_bytes(b"x")
        settings = manager.settings
        settings.compress = "balanced"
        manager.save_settings(settings)
        await manager._queue._compress(job_id)
        assert not called
        settings.compress_after_download = True
        manager.save_settings(settings)
        await manager._queue._compress(job_id)
        assert called or shutil.which("ffmpeg") is None


def _done_video(manager, tmp_path):
    out = tmp_path / "clip.mp4"
    ffmpeg(
        tmp_path,
        *("-f", "lavfi", "-i", "testsrc2=size=320x240:rate=15:duration=3"),
        *AUDIO,
        *("-c:v", "libx264", "-preset", "ultrafast", "-b:v", "3M", "-pix_fmt", "yuv420p"),
        *AAC,
        str(out),
    )
    job_id = manager.add("http://127.0.0.1:1/clip.mp4", dest=tmp_path)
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
