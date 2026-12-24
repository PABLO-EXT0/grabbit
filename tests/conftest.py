"""Local Range-capable HTTP server shared by all tests."""

import gc
import os
import re
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

MB = 1024 * 1024
QEVENT_DEFERRED_DELETE = 52  # not imported: most tests run without Qt

# Shiboken 6.12 queues the Qt objects a collection finds on another thread and walks that queue
# unguarded; another one found meanwhile moves it, and Python segfaults. Tests drop whole windows as
# garbage and serve files from threads, so collect only here, on the main thread, between tests.
gc.disable()


@pytest.hookimpl(tryfirst=True)
def pytest_runtest_teardown():
    # A closed dialog waits for the event loop to delete it, and its connections may hold the last
    # reference to its window. Finish it while the test still holds the window: later, deleting the
    # dialog frees the window, which deletes the dialog again. The app keeps its window until exit.
    widgets = sys.modules.get("PySide6.QtWidgets")
    if widgets and (app := widgets.QApplication.instance()):
        app.sendPostedEvents(None, QEVENT_DEFERRED_DELETE)


def pytest_runtest_logfinish():
    gc.collect()


class FileServer(ThreadingHTTPServer):
    def __init__(self, files: dict[str, bytes]):
        super().__init__(("127.0.0.1", 0), _Handler)
        self.files = files
        # Flaky mode: this many GET responses are cut off halfway through the body.
        self.drops = 0
        self.errors = 0  # this many GET responses are an error
        self.error_status = 503
        self.gone: dict[str, int] = {}  # name -> this many GETs of it are a 410
        self.ranges = True  # False: Range is ignored and Accept-Ranges is not sent
        self.advertise_ranges = False  # claim Accept-Ranges even when ranges is False
        self.head = True  # False: HEAD gets a 405
        self.delay = 0.0  # seconds slept between 64 KiB chunks
        self.etag: str | None = '"v1"'
        self.last_modified: str | None = "Mon, 01 Jan 2024 00:00:00 GMT"
        self.redirects: dict[str, str] = {}  # name -> Location
        self.dispositions: dict[str, str] = {}  # name -> Content-Disposition
        self.encodings: dict[str, str] = {}  # name -> Content-Encoding of the stored bytes
        self.types: dict[str, str] = {}  # name -> Content-Type
        self.active = 0  # GET bodies being sent right now
        self.peak = 0
        self.requests: list[
            tuple[str, str, dict[str, str]]
        ] = []  # (method, path, lowercased headers)
        self.lock = threading.Lock()

    def url(self, name: str) -> str:
        return f"http://127.0.0.1:{self.server_port}/{name}"

    def handle_error(self, request, client_address):
        pass  # clients hanging up mid-transfer is expected here


class _Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server: FileServer

    def log_message(self, *args):
        pass

    def do_HEAD(self):
        self._serve(body=False)

    def do_GET(self):
        self._serve(body=True)

    def _serve(self, body: bool):
        headers = {key.lower(): value for key, value in self.headers.items()}
        self.server.requests.append((self.command, self.path, headers))
        name = self.path.lstrip("/").partition("?")[0]
        if name in self.server.redirects:
            self._empty(302, {"Location": self.server.redirects[name]})
            return
        if not body and not self.server.head:
            self._empty(405, {})
            return
        with self.server.lock:
            error = body and self.server.errors > 0
            if error:
                self.server.errors -= 1
        if error:
            self._empty(self.server.error_status, {})
            return
        with self.server.lock:
            gone = body and self.server.gone.get(name, 0) > 0
            if gone:
                self.server.gone[name] -= 1
        if gone:
            self._empty(410, {})
            return
        data = self.server.files.get(name)
        if data is None:
            self.send_error(404)
            return
        size = len(data)
        start, end, status = 0, size - 1, 200
        # Single ranges only; anything else is ignored and gets a 200, as HTTP allows.
        match = re.fullmatch(r"bytes=(\d*)-(\d*)", self.headers.get("Range", ""))
        if_range = self.headers.get("If-Range")
        if if_range and if_range not in (self.server.etag, self.server.last_modified):
            match = None
        if self.server.ranges and match and any(match.groups()):
            first, last = match.groups()
            if not first:  # suffix range: the last N bytes
                start = max(size - int(last), 0)
            else:
                start = int(first)
                if last:
                    end = min(int(last), size - 1)
            if start > end:
                self.send_response(416)
                self.send_header("Content-Range", f"bytes */{size}")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            status = 206

        self.send_response(status)
        content_type = self.server.types.get(name, "application/octet-stream")
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(end - start + 1))
        if self.server.ranges or self.server.advertise_ranges:
            self.send_header("Accept-Ranges", "bytes")
        if self.server.etag:
            self.send_header("ETag", self.server.etag)
        if self.server.last_modified:
            self.send_header("Last-Modified", self.server.last_modified)
        if name in self.server.dispositions:
            self.send_header("Content-Disposition", self.server.dispositions[name])
        if name in self.server.encodings:
            self.send_header("Content-Encoding", self.server.encodings[name])
        if status == 206:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.end_headers()
        if not body:
            return

        payload = memoryview(data)[start : end + 1]
        with self.server.lock:
            drop = self.server.drops > 0
            if drop:
                self.server.drops -= 1
        if drop:
            payload = payload[: len(payload) // 2]
            self.close_connection = True
        with self.server.lock:
            self.server.active += 1
            self.server.peak = max(self.server.peak, self.server.active)
        try:
            for offset in range(0, len(payload), 65536):
                time.sleep(self.server.delay)
                self.wfile.write(payload[offset : offset + 65536])
        finally:
            with self.server.lock:
                self.server.active -= 1

    def _empty(self, status: int, headers: dict[str, str]):
        self.send_response(status)
        for key, value in headers.items():
            self.send_header(key, value)
        self.send_header("Content-Length", "0")
        self.end_headers()


@pytest.fixture(scope="session")
def test_files() -> dict[str, bytes]:
    return {"1mb.bin": os.urandom(MB), "50mb.bin": os.urandom(50 * MB)}


@pytest.fixture
def make_server(test_files):
    """Factory for running servers; each call is a separate origin."""
    running = []

    def make(files: dict[str, bytes] | None = None) -> FileServer:
        server = FileServer(dict(test_files if files is None else files))
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        running.append((server, thread))
        return server

    yield make
    for server, thread in running:
        server.shutdown()
        server.server_close()
        thread.join()


@pytest.fixture
def file_server(make_server):
    """Running server; set `.drops = n` to enable flaky mode."""
    return make_server()


@pytest.fixture(autouse=True)
def runtime_dir(monkeypatch):
    """No test may touch the socket of a Grabbit that is really running."""
    # not tmp_path: unix socket paths are limited to about 100 bytes
    with tempfile.TemporaryDirectory(prefix="grabbit-") as path:
        monkeypatch.setenv("XDG_RUNTIME_DIR", path)
        # apps started by tests must not notify the real desktop
        monkeypatch.delenv("DBUS_SESSION_BUS_ADDRESS", raising=False)
        # nor ask GitHub whether there is a newer version
        monkeypatch.setenv("GRABBIT_NO_UPDATE_CHECK", "1")
        monkeypatch.setenv("GRABBIT_NO_TOOL_DOWNLOAD", "1")
        # nor ask a site for the picture of a download
        monkeypatch.setenv("GRABBIT_NO_PICTURE_LOOKUPS", "1")
        yield Path(path)


@pytest.fixture(autouse=True)
def home(tmp_path_factory, monkeypatch):
    """An empty home: no test may find the real Firefox profile and its cookies."""
    path = tmp_path_factory.mktemp("home")
    for name in (
        "HOME",
        "USERPROFILE",
        "XDG_CONFIG_HOME",
        "XDG_DATA_HOME",
        "APPDATA",
        "LOCALAPPDATA",
    ):
        monkeypatch.setenv(name, str(path))
    return path
