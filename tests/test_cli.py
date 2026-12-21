import os
import subprocess
import sys
import time

import pytest

from grabbit.core.__main__ import line, parse
from grabbit.core.api import Event, Manager
from tests.helpers import sha256


@pytest.fixture
def cli(tmp_path):
    env = {**os.environ, "GRABBIT_HOME": str(tmp_path / "home")}
    procs = []

    def start(*args):
        proc = subprocess.Popen(
            [sys.executable, "-m", "grabbit.core", *map(str, args)],
            cwd=tmp_path,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
        procs.append(proc)
        return proc

    def run(*args):
        proc = start(*args)
        output = proc.communicate(timeout=60)[0]
        return proc.returncode, output

    run.start = start
    yield run
    for proc in procs:
        if proc.poll() is None:
            proc.kill()
            proc.wait()


def wait_for(condition, timeout=20):
    deadline = time.monotonic() + timeout
    while not condition():
        assert time.monotonic() < deadline, "timed out"
        time.sleep(0.05)


def database(tmp_path):
    return Manager(tmp_path / "home" / "grabbit.db")


def progressed(tmp_path, amount=2 * 1024 * 1024):
    jobs = database(tmp_path).list()
    return bool(jobs) and jobs[0].downloaded > amount


def test_add_completes_and_list(cli, file_server, test_files, tmp_path):
    code, output = cli("add", file_server.url("50mb.bin"), "-H", "Referer: http://page/")
    assert code == 0, output
    assert "100%" in output
    assert sha256(tmp_path / "50mb.bin") == sha256(test_files["50mb.bin"])
    assert all(h["referer"] == "http://page/" for _, _, h in file_server.requests)
    code, output = cli("list")
    assert code == 0
    assert "done" in output and "50mb.bin" in output


def test_resume_after_kill(cli, file_server, test_files, tmp_path):
    file_server.delay = 0.02
    proc = cli.start("add", file_server.url("50mb.bin"))
    wait_for(lambda: progressed(tmp_path))
    proc.kill()
    proc.wait()
    saved = database(tmp_path).list()[0].downloaded
    assert 0 < saved < 50 * 1024 * 1024

    file_server.delay = 0
    file_server.requests.clear()
    code, output = cli("resume", 1)
    assert code == 0, output
    assert sha256(tmp_path / "50mb.bin") == sha256(test_files["50mb.bin"])
    spans = [h["range"][6:].split("-") for m, _, h in file_server.requests if m == "GET"]
    # A stolen range overlaps its victim's open request until the victim stops, so spans may exceed.
    requested = sum(int(b) - int(a) + 1 for a, b in spans)
    assert requested >= 50 * 1024 * 1024 - saved
    assert requested <= 2 * 50 * 1024 * 1024


def test_pause_and_cancel_from_second_terminal(cli, file_server, tmp_path):
    file_server.delay = 0.05
    proc = cli.start("add", file_server.url("50mb.bin"))
    wait_for(lambda: progressed(tmp_path, 0))
    assert cli("pause", 1)[0] == 0
    output = proc.communicate(timeout=20)[0]
    assert proc.returncode == 0 and "paused" in output
    assert cli("cancel", 1)[0] == 0
    assert not (tmp_path / "50mb.bin.part").exists()


@pytest.mark.skipif(sys.platform == "win32", reason="SIGINT can't be sent to a process")
def test_ctrl_c_pauses(cli, file_server, tmp_path):
    file_server.delay = 0.05
    proc = cli.start("add", file_server.url("50mb.bin"))
    wait_for(lambda: progressed(tmp_path, 0))
    proc.send_signal(2)
    output = proc.communicate(timeout=20)[0]
    assert proc.returncode == 130, output
    assert database(tmp_path).list()[0].status == "paused"
    assert "Traceback" not in output


def test_errors_are_reported_without_traceback(cli, file_server):
    code, output = cli("add", file_server.url("nope"))
    assert code == 1 and "404" in output
    for args in (("pause", 99), ("resume", 99), ("add", "ftp://x/y"), ("add", "http://x", "-Hbad")):
        code, output = cli(*args)
        assert code != 0, args
        assert "Traceback" not in output, output


def test_max_height_and_segment_progress():
    assert parse(["add", "http://x/a.m3u8", "--max-height", "720"]).max_height == 720
    shown = line(Event(1, "running", 2, 8, 2048, 90, kind="stream"), "a.mp4")
    assert "2/8 segments" in shown and "25%" in shown and "2.0 KiB/s ETA 1:30" in shown
    assert "? segments" in line(Event(1, "queued", 0, None, kind="stream"), "a.mp4")
