"""Local Range-capable HTTP server shared by all tests."""

import os
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

MB = 1024 * 1024


class FileServer(ThreadingHTTPServer):
    def __init__(self, files: dict[str, bytes]):
        super().__init__(("127.0.0.1", 0), _Handler)
        self.files = files
        # Flaky mode: this many GET responses are cut off halfway through the body.
        self.drops = 0
        self.requests: list[tuple[str, str, dict[str, str]]] = []  # (method, path, headers)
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
        self.server.requests.append((self.command, self.path, dict(self.headers)))
        data = self.server.files.get(self.path.lstrip("/"))
        if data is None:
            self.send_error(404)
            return
        size = len(data)
        start, end, status = 0, size - 1, 200
        # Single ranges only; anything else is ignored and gets a 200, as HTTP allows.
        match = re.fullmatch(r"bytes=(\d*)-(\d*)", self.headers.get("Range", ""))
        if match and any(match.groups()):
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
        self.send_header("Content-Type", "application/octet-stream")
        self.send_header("Content-Length", str(end - start + 1))
        self.send_header("Accept-Ranges", "bytes")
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
        self.wfile.write(payload)


@pytest.fixture(scope="session")
def test_files() -> dict[str, bytes]:
    return {"1mb.bin": os.urandom(MB), "50mb.bin": os.urandom(50 * MB)}


@pytest.fixture
def file_server(test_files):
    """Running server; set `.drops = n` to enable flaky mode."""
    server = FileServer(test_files)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield server
    server.shutdown()
    server.server_close()
    thread.join()
