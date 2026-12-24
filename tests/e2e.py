"""End to end: the real app, headless, fed through the real native messaging host.

    scripts/e2e.sh [PACKAGED_GRABBIT]

Downloads a plain file, an HLS stream and a DASH stream from a local server and checks the
results. Everything lives in a temporary folder; nothing of the user's is read or written.
"""

import hashlib
import json
import os
import signal
import struct
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

from grabbit.host import host
from tests import media
from tests.conftest import MB, FileServer

SECRET = "e2e-session-secret"


def isolate(home: Path) -> None:
    """Point this process and its children away from the user's files, screen and desktop."""
    for name in list(os.environ):
        if name.startswith("XDG_") or name in ("DISPLAY", "WAYLAND_DISPLAY"):
            del os.environ[name]
    os.environ.pop("DBUS_SESSION_BUS_ADDRESS", None)  # no tray icon or notifications
    (home / "run").mkdir(mode=0o700)
    os.environ |= {
        "HOME": str(home),
        "USERPROFILE": str(home),  # what Windows goes by
        "GRABBIT_HOME": str(home / "data"),
        "XDG_RUNTIME_DIR": str(home / "run"),
        "QT_QPA_PLATFORM": "offscreen",
        "GRABBIT_NO_UPDATE_CHECK": "1",  # never ask the real GitHub
        "GRABBIT_NO_TOOL_DOWNLOAD": "1",
    }


def send(command: list[str], message: dict) -> dict:
    """One native message to a fresh host process, the way a browser sends it."""
    body = json.dumps(message).encode()
    out = subprocess.run(
        command, input=struct.pack("=I", len(body)) + body, capture_output=True, timeout=60
    ).stdout
    assert len(out) >= 4, "the host sent no answer"
    return json.loads(out[4 : 4 + struct.unpack("=I", out[:4])[0]])


def wait(done, what: str, app: subprocess.Popen, seconds: float = 90) -> None:
    deadline = time.monotonic() + seconds
    while not done():
        assert app.poll() is None, f"the app exited with {app.returncode} waiting for {what}"
        assert time.monotonic() < deadline, f"timed out waiting for {what}"
        time.sleep(0.1)


def listening() -> bool:
    try:
        return host.request({"type": "ping"})["ok"]
    except host.NOT_RUNNING:
        return False


def check_mp4(path: Path) -> None:
    info = media.probe(path)
    assert "mp4" in info["format"], info
    assert info["streams"] == ["audio", "video"], info
    assert abs(info["duration"] - media.SECONDS) < 0.5, info
    assert media.decodes(path), f"{path.name} does not decode cleanly"


def run(home: Path, packaged: str | None) -> None:
    files = media.build(home / "fixtures") | {"file.bin": os.urandom(5 * MB)}
    server = FileServer(files)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    isolate(home)
    if packaged:
        program = Path(packaged)
        beside = program.with_name(f"grabbit-host{program.suffix}")  # the Windows build's own
        app_command = [packaged]
        host_command = [str(beside)] if beside.is_file() else [packaged, "--native-host"]
    else:
        app_command = [sys.executable, "-m", "grabbit.app"]
        host_command = [sys.executable, host.__file__]
    log = home / "data" / "logs" / "grabbit.log"
    app = subprocess.Popen([*app_command, "--background"], stdin=subprocess.DEVNULL)
    try:
        wait(listening, "the app to listen", app, 30)
        downloads = home / "Downloads"
        cases = [
            ("file.bin", "file", "file.bin", downloads / "file.bin"),
            ("HLS", "hls", "plain/index.m3u8", downloads / "e2e HLS.mp4"),
            ("DASH", "dash", "dash/manifest.mpd", downloads / "e2e DASH.mp4"),
        ]
        for title, kind, name, _ in cases:
            message = {"type": "add", "url": server.url(name), "kind": kind}
            message |= {"title": f"e2e {title}", "cookies": f"session={SECRET}"}
            reply = send(host_command, message)
            assert reply.get("ok"), f"{title}: {reply}"
        for title, kind, _, target in cases:
            wait(target.is_file, f"{target.name}", app)
            if kind == "file":
                digest = hashlib.sha256(target.read_bytes()).digest()
                assert digest == hashlib.sha256(files["file.bin"]).digest(), "content differs"
            else:
                check_mp4(target)
            print(f"ok  {title}: {target.name}, {target.stat().st_size} bytes")
        cookies = {h.get("cookie") for _, _, h in server.requests}
        assert cookies == {f"session={SECRET}"}, cookies
        if os.name == "posix":  # Windows cannot ask another process to quit
            app.send_signal(signal.SIGTERM)
            assert app.wait(timeout=30) == 0, f"the app exited with {app.returncode}"
            assert not host.socket_path().exists()
        text = log.read_text(encoding="utf-8")
        assert "Grabbit starting" in text and SECRET not in text
        print("ok  log written without cookies")
    except BaseException:
        if log.is_file():
            print(log.read_text()[-4000:], file=sys.stderr)
        raise
    finally:
        if app.poll() is None:
            app.kill()
            app.wait()
        server.shutdown()


if __name__ == "__main__":
    program = str(Path(sys.argv[1]).resolve()) if len(sys.argv) > 1 else None
    with tempfile.TemporaryDirectory(prefix="grabbit-e2e-") as folder:
        run(Path(folder), program)
    print("end-to-end: all passed")
