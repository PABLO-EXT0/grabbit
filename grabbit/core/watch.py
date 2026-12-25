"""Serves a torrent's video to the built-in player while it downloads.

A small HTTP server on this computer only, behind a random path. It runs on its own threads:
the player may block the app's thread while it waits for this server.
"""

import logging
import re
import secrets
import select
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

log = logging.getLogger(__name__)

CHUNK = 256 << 10
RETRY = 0.1
_RANGE = re.compile(r"bytes=(\d*)-(\d*)$")


class Stream:
    """One open player's source. `url(index)` is a video file of the torrent."""

    def __init__(self, engine, key: str):
        self.engine, self.key = engine, key
        self.closed = False
        self._token = secrets.token_urlsafe(24)
        self._blocked: dict[int, float] = {}  # per thread, since when it has nothing to send
        self._sockets: set[socket.socket] = set()
        self._server = _Server(("127.0.0.1", 0), _Handler)
        self._server.stream = self
        threading.Thread(
            target=self._server.serve_forever, args=(0.1,), name="watch", daemon=True
        ).start()

    def url(self, index: int) -> str:
        return f"http://127.0.0.1:{self._server.server_port}/{self._token}/{index}"

    @property
    def waiting(self) -> float:
        """Seconds the player has been waiting for the download; 0 if it isn't."""
        since = list(self._blocked.values())
        return time.monotonic() - min(since) if since else 0.0

    def close(self) -> None:
        """End every transfer. Call this before stopping the player."""
        if self.closed:
            return
        self.closed = True
        for connection in list(self._sockets):
            try:
                connection.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
        self._server.shutdown()
        self._server.server_close()


class _Server(ThreadingHTTPServer):
    daemon_threads = True
    block_on_close = False
    stream: Stream

    def handle_error(self, request, client_address):  # a player that hangs up is normal
        log.debug("watch connection ended", exc_info=True)


class _Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):  # the path holds the secret
        pass

    def setup(self):
        super().setup()
        self.server.stream._sockets.add(self.connection)

    def finish(self):
        self.server.stream._sockets.discard(self.connection)
        super().finish()

    def do_HEAD(self):
        self._answer(body=False)

    def do_GET(self):
        self._answer(body=True)

    def _answer(self, body: bool) -> None:
        stream = self.server.stream
        index = self._index()
        size = None if index is None else stream.engine.size_of(stream.key, index)
        if size is None:
            return self.send_error(404)
        start, end, partial = 0, size - 1, False
        if wanted := _RANGE.match(self.headers.get("Range", "")):
            first, last = wanted.groups()
            if first:
                start, end, partial = int(first), min(int(last or size - 1), size - 1), True
            elif last:
                start, partial = max(0, size - int(last)), True
            if start > end:
                self.send_response(416)
                self.send_header("Content-Range", f"bytes */{size}")
                self.send_header("Content-Length", "0")
                return self.end_headers()
        self.send_response(206 if partial else 200)
        self.send_header("Content-Type", "application/octet-stream")
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(end - start + 1))
        if partial:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.end_headers()
        if body:
            stream.engine.seek(stream.key)
            self._send(index, start, end)

    def _index(self) -> int | None:
        port = self.server.server_port
        if self.headers.get("Host") != f"127.0.0.1:{port}":  # no page reaching in by name
            return None
        token, _, index = self.path.lstrip("/").partition("/")
        if not secrets.compare_digest(token.encode(), self.server.stream._token.encode()):
            return None
        videos = {video.index for video in self.server.stream.engine.videos(self.server.stream.key)}
        return int(index) if index.isdigit() and int(index) in videos else None

    def _send(self, index: int, position: int, end: int) -> None:
        stream, me = self.server.stream, threading.get_ident()
        try:
            while position <= end and not stream.closed:
                wanted = min(CHUNK, end - position + 1)
                data = stream.engine.read(stream.key, index, position, wanted)
                if not data:
                    stream._blocked.setdefault(me, time.monotonic())
                    if self._hung_up():
                        break
                    time.sleep(RETRY)
                    continue
                stream._blocked.pop(me, None)
                self.wfile.write(data)
                position += len(data)
        except OSError:
            pass
        finally:
            stream._blocked.pop(me, None)
            if position <= end:
                self.close_connection = True

    def _hung_up(self) -> bool:
        ready, _, _ = select.select([self.connection], [], [], 0)
        return bool(ready) and not self.connection.recv(1, socket.MSG_PEEK)
