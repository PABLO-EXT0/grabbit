"""Native messaging host: framing, origin check, forwarding and starting the app."""

import io
import json
import os
import signal
import socket
import struct
import subprocess
import sys
import threading
import time
from contextlib import suppress
from pathlib import Path

import pytest

from grabbit.core import osutil
from grabbit.host import host

unix = pytest.mark.skipif(not hasattr(socket, "AF_UNIX"), reason="stands in for the app")

SCRIPT = Path(host.__file__)
EXTENSION = "chrome-extension://" + "a" * 32 + "/"


def frame(message) -> bytes:
    body = message if isinstance(message, bytes) else json.dumps(message).encode()
    return struct.pack("=I", len(body)) + body


def unframe(data: bytes) -> list[dict]:
    stream, replies = io.BytesIO(data), []
    while header := stream.read(4):
        replies.append(json.loads(stream.read(struct.unpack("=I", header)[0])))
    return replies


def talk(data: bytes, args=(), allowed=None) -> list[dict]:
    out = io.BytesIO()
    host.serve(io.BytesIO(data), out, list(args), allowed)
    return unframe(out.getvalue())


def fake_app(reply: dict, seen: list) -> socket.socket:
    """Answers one connection on the IPC socket."""
    server = socket.socket(socket.AF_UNIX)
    server.bind(str(host.socket_path()))
    server.listen()

    def answer():
        with server, server.accept()[0] as peer, peer.makefile("rwb") as stream:
            seen.append(json.loads(stream.readline()))
            stream.write(json.dumps(reply).encode() + b"\n")

    threading.Thread(target=answer, daemon=True).start()
    return server


class Process:
    def __init__(self, returncode=None):
        self.returncode = returncode

    def poll(self):
        return self.returncode


def test_socket_lives_in_the_runtime_dir(runtime_dir):
    assert host.socket_path() == runtime_dir / "grabbit.sock"


def test_socket_without_a_runtime_dir_uses_the_data_dir(monkeypatch, tmp_path):
    monkeypatch.delenv("XDG_RUNTIME_DIR")
    monkeypatch.setenv("GRABBIT_HOME", str(tmp_path))
    assert host.socket_path() == tmp_path / "grabbit.sock"


def test_ping_is_answered_for_every_framed_message():
    assert talk(frame({"type": "ping"}) * 2) == [{"ok": True}] * 2


@pytest.mark.parametrize("body", [b"nonsense", b"[1]", b"\xff", {"type": "rm -rf"}, {}])
def test_bad_message_is_refused_and_the_next_one_still_works(body):
    first, second = talk(frame(body) + frame({"type": "ping"}))
    assert first["ok"] is False and first["error"]
    assert second == {"ok": True}


def test_oversized_message_ends_the_session():
    data = struct.pack("=I", host.MAX_MESSAGE + 1) + b"x" * 10 + frame({"type": "ping"})
    [reply] = talk(data)
    assert reply["ok"] is False


@pytest.mark.parametrize("data", [b"", b"\x01", struct.pack("=I", 9) + b"{}"])
def test_truncated_input_ends_quietly(data):
    assert talk(data) == []


@pytest.mark.parametrize(
    "args",
    [[EXTENSION], ["/some/dir/com.grabbit.host.json", "grabbit-6e104b886eaf@grabbit.local"]],
    ids=["chrome", "firefox"],
)
def test_allowed_browser_is_served(args):
    allowed = f"{EXTENSION} grabbit-6e104b886eaf@grabbit.local"
    assert talk(frame({"type": "ping"}), args, allowed) == [{"ok": True}]


@pytest.mark.parametrize(
    ("args", "allowed"),
    [
        (["chrome-extension://" + "b" * 32 + "/"], EXTENSION),
        (["/x.json", "evil@example.com"], "grabbit-6e104b886eaf@grabbit.local"),
        ([], EXTENSION),
        ([EXTENSION], None),  # launched by a browser, but nothing is allowed
        ([EXTENSION], ""),
    ],
)
def test_other_callers_are_refused(args, allowed, monkeypatch):
    monkeypatch.setattr(host, "forward", pytest.fail)
    [reply] = talk(frame({"type": "add", "url": "http://x/"}), args, allowed)
    assert reply == {"ok": False, "error": "This extension is not allowed to use Grabbit."}


@unix
def test_add_is_forwarded_to_the_running_app(monkeypatch):
    monkeypatch.setattr(host, "start_app", lambda: pytest.fail("the app is already running"))
    seen = []
    fake_app({"ok": True, "id": 7}, seen)
    message = {"type": "add", "url": "http://x/a.mp4", "title": "A", "kind": "video"}
    assert talk(frame(message)) == [{"ok": True, "id": 7}]
    assert seen == [message]


@unix
def test_a_playlist_request_is_forwarded(monkeypatch):
    monkeypatch.setattr(host, "start_app", lambda: pytest.fail("the app is already running"))
    seen = []
    fake_app({"ok": True}, seen)
    message = {"type": "playlist", "url": "http://x/list"}
    assert talk(frame(message)) == [{"ok": True}]
    assert seen == [message]


@unix
@pytest.mark.parametrize("stale", [False, True], ids=["no socket", "stale socket"])
def test_app_not_running_is_started_and_retried(monkeypatch, stale):
    if stale:
        with socket.socket(socket.AF_UNIX) as dead:
            dead.bind(str(host.socket_path()))
    started, seen = [], []

    def start_app():
        started.append(1)

        def later():
            time.sleep(0.3)
            host.socket_path().unlink(missing_ok=True)
            fake_app({"ok": True, "id": 1}, seen)

        threading.Thread(target=later, daemon=True).start()
        return Process()

    monkeypatch.setattr(host, "start_app", start_app)
    assert host.forward({"type": "add"}) == {"ok": True, "id": 1}
    assert started == [1] and seen == [{"type": "add"}]


@pytest.mark.parametrize("returncode", [None, 1], ids=["hangs", "crashes"])
def test_app_that_does_not_come_up_is_an_error(monkeypatch, returncode):
    monkeypatch.setattr(host, "START_TIMEOUT", 0.5)
    monkeypatch.setattr(host, "start_app", lambda: Process(returncode))
    reply = host.forward({"type": "add"})
    assert reply["ok"] is False and "did not start" in reply["error"]


@unix
def test_app_hanging_up_without_a_reply_is_an_error_and_is_not_resent(monkeypatch):
    monkeypatch.setattr(host, "start_app", lambda: pytest.fail("must not send twice"))
    server = socket.socket(socket.AF_UNIX)
    server.bind(str(host.socket_path()))
    server.listen()

    def hang_up():
        with server, server.accept()[0] as peer:
            peer.recv(1024)

    threading.Thread(target=hang_up, daemon=True).start()
    assert host.forward({"type": "add"})["ok"] is False


def test_start_app_runs_it_in_the_background_away_from_our_pipes(monkeypatch):
    calls = []
    monkeypatch.setattr(osutil, "WINDOWS", False)
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **k: calls.append((a, k)))
    host.start_app()
    [((command,), options)] = calls
    assert command == [sys.executable, "-m", "grabbit.app", "--background"]
    assert options["start_new_session"] is True
    assert [options[name] for name in ("stdin", "stdout", "stderr")] == [subprocess.DEVNULL] * 3


def test_script_answers_a_framed_ping():
    result = subprocess.run(
        [sys.executable, SCRIPT], input=frame({"type": "ping"}), capture_output=True, timeout=30
    )
    assert result.returncode == 0, result.stderr
    assert unframe(result.stdout) == [{"ok": True}]


def app_pid() -> int | None:
    with suppress(OSError), socket.socket(socket.AF_UNIX) as peer:
        peer.connect(str(host.socket_path()))
        size = struct.calcsize("3i")
        return struct.unpack("3i", peer.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, size))[0]
    return None


@unix
def test_add_starts_the_real_app_which_downloads(tmp_path, file_server):
    env = os.environ | {
        "HOME": str(tmp_path),
        "GRABBIT_HOME": str(tmp_path / "data"),
        "QT_QPA_PLATFORM": "offscreen",
    }
    env.pop("XDG_CONFIG_HOME", None)  # it would move the download folder out of tmp_path
    message = {"type": "add", "url": file_server.url("1mb.bin"), "title": "x", "kind": "video"}
    try:
        result = subprocess.run(
            [sys.executable, SCRIPT],
            input=frame(message),
            capture_output=True,
            env=env,
            timeout=60,
        )
        assert unframe(result.stdout) == [{"ok": True, "id": 1}], result.stderr
        target = tmp_path / "Downloads" / "1mb.bin"
        deadline = time.monotonic() + 20
        while not target.exists() and time.monotonic() < deadline:
            time.sleep(0.05)
        assert target.read_bytes() == file_server.files["1mb.bin"]
    finally:
        if pid := app_pid():
            os.kill(pid, signal.SIGTERM)
            deadline = time.monotonic() + 15
            while app_pid() and time.monotonic() < deadline:
                time.sleep(0.05)
    assert app_pid() is None
    assert not host.socket_path().exists()  # a clean exit removes it


def test_a_packaged_app_starts_itself(monkeypatch):
    seen = []
    monkeypatch.setattr(host.subprocess, "Popen", lambda command, **_: seen.append(command))
    monkeypatch.setattr(host.sys, "frozen", True, raising=False)
    monkeypatch.setattr(host, "WINDOWS", False)  # the Windows layout is in test_windows.py
    host.start_app()
    assert seen == [[host.sys.executable, "--background"]]


def test_nothing_is_started_while_an_update_replaces_the_program(monkeypatch, tmp_path):
    monkeypatch.setenv("GRABBIT_HOME", str(tmp_path))
    monkeypatch.setattr(host, "start_app", lambda: pytest.fail("started the app"))
    osutil.update_marker().write_text("")
    [reply] = talk(frame({"type": "add", "url": "https://x.test/a.mp4"}))
    assert not reply["ok"] and "updating" in reply["error"]


@pytest.mark.parametrize(
    "manifest, expected",
    [('{"version": "1.2.3"}', "1.2.3"), ("{", None), ('{"version": 5}', None), (None, None)],
)
def test_version_is_the_installed_extensions(monkeypatch, tmp_path, manifest, expected):
    monkeypatch.setattr(host, "extension_manifest", lambda: tmp_path / "manifest.json")
    if manifest is not None:
        (tmp_path / "manifest.json").write_text(manifest)
    [reply] = talk(frame({"type": "version"}))
    assert reply == {"ok": True, "extension": expected}


def test_the_installed_extension_is_the_chrome_one(monkeypatch, tmp_path):
    assert host.extension_manifest() is None  # a checkout: nothing is installed
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(tmp_path / "app" / "grabbit"))
    folder = "chrome-extension" if osutil.WINDOWS else "extension"
    assert host.extension_manifest() == tmp_path / folder / "manifest.json"


@unix
def test_a_status_query_is_forwarded_without_starting_the_app(monkeypatch):
    monkeypatch.setattr(host, "start_app", lambda: pytest.fail("a poll must not start the app"))
    seen = []
    fake_app({"ok": True, "status": "running", "progress": 0.5}, seen)
    message = {"type": "status", "id": 3}
    assert talk(frame(message)) == [{"ok": True, "status": "running", "progress": 0.5}]
    assert seen == [message]


@unix
def test_a_status_query_without_the_app_is_an_error_and_starts_nothing(monkeypatch, runtime_dir):
    monkeypatch.setattr(host, "start_app", lambda: pytest.fail("a poll must not start the app"))
    reply = talk(frame({"type": "status", "id": 3}))[0]
    assert reply["ok"] is False


@pytest.mark.parametrize(
    "kind, starts",
    [("prioritize_site", True), ("queue_status", False), ("abandon", False)],
)
def test_priority_status_and_abandon_reach_the_app(monkeypatch, kind, starts):
    used = []
    monkeypatch.setattr(host, "forward", lambda m: used.append("forward") or {"ok": True})
    monkeypatch.setattr(host, "request", lambda m: used.append("request") or {"ok": True})
    assert host._handle(json.dumps({"type": kind}).encode()) == {"ok": True}
    assert used == ["forward" if starts else "request"]


def test_the_watching_peek_never_starts_the_app(monkeypatch):
    def closed(message):
        raise host.NOT_RUNNING[0]

    monkeypatch.setattr(host, "request", closed)
    monkeypatch.setattr(host, "start_app", lambda: pytest.fail("started the app"))
    reply = host._handle(b'{"type": "links_wanted", "peek": true, "start": false}')
    assert reply == {"ok": False, "error": "Grabbit is not running."}
