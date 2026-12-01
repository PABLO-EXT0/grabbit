"""The app's end of the socket the native messaging host talks to.

Who may connect is decided by file permissions: the socket is readable by its owner only.
"""

import asyncio
import json
import logging
import os
import re
import shutil
import socket
from collections.abc import Callable
from contextlib import asynccontextmanager
from functools import partial
from pathlib import PurePosixPath
from typing import IO
from urllib.parse import urlsplit

from grabbit.core.osutil import try_lock
from grabbit.core.probe import safe_name
from grabbit.host.host import socket_path

from .service import AppService

LIMIT = 8 << 20  # escaping can make a request several times the browser message's size
READ_TIMEOUT = 10
MEDIA_SUFFIXES = set(".mp4 .m4v .webm .mkv .mov .ogv .mp3 .m4a .aac .ogg .opus .flac .wav".split())


def claim() -> IO | None:
    """The single-instance lock, held until closed. None if another app has it."""
    return try_lock(socket_path().with_suffix(".lock"))


@asynccontextmanager
async def serve(service: AppService, show: Callable[[], None]):
    """Accept requests. The caller must hold the lock from `claim()`."""
    path = socket_path()
    path.unlink(missing_ok=True)  # left behind by a crash
    sock = socket.socket(socket.AF_UNIX)
    old = os.umask(0o177)  # private from the moment it exists
    try:
        sock.bind(str(path))
    finally:
        os.umask(old)
    clients: set[asyncio.StreamWriter] = set()
    server = await asyncio.start_unix_server(
        partial(_client, service, show, clients), sock=sock, limit=LIMIT
    )
    try:
        yield
    finally:
        server.close()
        for writer in clients:
            writer.close()
        path.unlink(missing_ok=True)


async def _client(service, show, clients, reader, writer) -> None:
    clients.add(writer)
    try:
        async with asyncio.timeout(READ_TIMEOUT):
            line = await reader.readline()
        if line:
            writer.write(json.dumps(_answer(service, show, line)).encode() + b"\n")
            await writer.drain()
    except (OSError, ValueError, TimeoutError):  # gone, too long or too slow
        pass
    finally:
        clients.discard(writer)
        writer.close()


def _answer(service: AppService, show: Callable[[], None], line: bytes) -> dict:
    try:
        message = json.loads(line)
        kind = message.get("type") if isinstance(message, dict) else None
        if kind == "add":
            return {"ok": True, "id": _add(service, message)}
        if kind == "show":
            show()
        elif kind != "ping":
            raise ValueError("Unknown request.")
        return {"ok": True}
    except Exception as error:  # whatever went wrong, the browser has to hear about it
        if not isinstance(error, ValueError):
            logging.exception("IPC request failed")
        return {"ok": False, "error": str(error)[:500]}


def _add(service: AppService, message: dict) -> int:
    url = _text(message, "url")
    if _text(message, "kind") == "page":
        if not shutil.which("yt-dlp"):
            raise ValueError("No downloadable stream found on this page. Install yt-dlp to try it.")
        return service.add_download(url, kind="ytdlp", page_url=url)
    stream = _text(message, "kind") in ("hls", "dash")
    headers = message.get("headers") or {}
    if not isinstance(headers, dict) or not all(isinstance(v, str) for v in headers.values()):
        raise ValueError("headers must be an object of strings")
    for name, field in (
        ("Cookie", "cookies"),
        ("Referer", "referer"),
        ("User-Agent", "user_agent"),
    ):
        if value := _text(message, field):
            headers = {k: v for k, v in headers.items() if k.lower() != name.lower()}
            headers[name] = value
    return service.add_download(
        url,
        headers,
        # a download taken over from the browser already has a name
        safe_name(_text(message, "filename")) or _file_name(_text(message, "title"), url, stream),
        kind="stream" if stream else "file",
        page_url=_text(message, "page_url") or None,
    )


def _text(message: dict, key: str) -> str:
    value = message.get(key)
    if value is None:
        return ""
    if not isinstance(value, str):
        raise ValueError(f"{key} must be a string")
    return value


def _file_name(title: str, url: str, stream: bool) -> str | None:
    """The page title plus the media extension. None lets the engine pick a name."""
    suffix = ".mp4" if stream else PurePosixPath(urlsplit(url).path).suffix.lower()
    if suffix not in MEDIA_SUFFIXES:
        return None
    title = title.encode(errors="replace").decode()  # lone surrogates can't be stored
    # a slash in a title is text, not a folder
    name = safe_name(re.sub(r"[/\\\x00-\x1f\x7f-\x9f]", "_", title))
    if not name:
        return None
    return name if name.lower().endswith(suffix) else safe_name(name + suffix)
