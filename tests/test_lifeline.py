"""A downloader Grabbit started must not outlive it (D11)."""

import subprocess
import sys
import time

from grabbit.core.streams import lifeline, ytdlp

# Appends to a file for as long as it lives.
BEAT = """import sys, time
while True:
    with open(sys.argv[1], "a") as file:
        file.write("x")
    time.sleep(0.05)
"""
# Starts a child that starts its own child, as yt-dlp starts ffmpeg, ties it, then hangs.
PARENT = """import subprocess, sys, time
from grabbit.core.osutil import own_session
from grabbit.core.streams.lifeline import tie
middle = "import subprocess, sys; subprocess.run([sys.executable, '-c', sys.argv[1], sys.argv[2]])"
go = "import sys; sys.stdin.read(1); code = sys.argv.pop(1); exec(code)"
child = subprocess.Popen([sys.executable, "-c", go, middle, sys.argv[1], sys.argv[2]],
                         stdin=subprocess.PIPE, **own_session())
untie = tie(child.pid)
child.stdin.write(b"g"); child.stdin.close()  # only now: the grandchild must be born tied
time.sleep(60)
"""


def size(path) -> int:
    return path.stat().st_size if path.exists() else 0


def test_killing_grabbit_stops_the_downloader_and_its_children(tmp_path):
    beat = tmp_path / "beat"
    parent = subprocess.Popen([sys.executable, "-c", PARENT, BEAT, str(beat)])
    try:
        deadline = time.monotonic() + 30
        while not size(beat) and time.monotonic() < deadline:
            time.sleep(0.05)
        assert size(beat), "the grandchild never started"
    finally:
        parent.kill()
        parent.wait()
    time.sleep(1)
    before = size(beat)
    time.sleep(0.5)
    assert size(beat) == before


def test_untying_a_finished_child_kills_nothing_else(tmp_path):
    child = subprocess.Popen([sys.executable, "-c", "pass"], start_new_session=True)
    untie = lifeline.tie(child.pid)
    child.wait()
    untie()


async def test_every_yt_dlp_run_is_tied(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(ytdlp, "tie", lambda pid: calls.append(pid) or (lambda: calls.append(0)))
    code, _ = await ytdlp._run([sys.executable, "-c", "pass"], tmp_path, None, 1, 0.1, None)
    assert code == 0 and calls[0] > 0 and calls[1] == 0
