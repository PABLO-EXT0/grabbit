"""The app's end of the socket the native messaging host talks to.

Who may connect is decided by file permissions: the socket is readable by its owner only.
On Windows it is a loopback port, and who may connect is who can read the secret in the
user's own %LOCALAPPDATA% (see `host.socket_path`).
"""

import asyncio
import hmac
import json
import logging
import os
import re
import secrets
import socket
from collections.abc import Callable
from contextlib import asynccontextmanager
from functools import partial
from pathlib import Path, PurePosixPath
from typing import IO
from urllib.parse import urlsplit

from grabbit.core.api import _web_url
from grabbit.core.osutil import BINARY, find_tool, replace, try_lock
from grabbit.core.playlist import MEDIA_SUFFIXES
from grabbit.core.probe import safe_name
from grabbit.core.settings import normalize_host
from grabbit.core.streams.base import title_name
from grabbit.core.torrent import TorrentError
from grabbit.host import host
from grabbit.host.host import socket_path

from . import opened
from .service import AppService

LIMIT = 8 << 20  # escaping can make a request several times the browser message's size
READ_TIMEOUT = 10
MAX_BATCH = 200
_removing: set[asyncio.Task] = set()  # held so they are not collected half way


def claim() -> IO | None:
    """The single-instance lock, held until closed. None if another app has it."""
    return try_lock(socket_path().with_suffix(".lock"))


@asynccontextmanager
async def serve(
    service: AppService,
    show: Callable[[], None],
    playlist: Callable[[str], None],
    torrent: Callable[[str | bytes], None] | None = None,
):
    """Accept requests. The caller must hold the lock from `claim()`."""
    path = socket_path()
    path.unlink(missing_ok=True)  # left behind by a crash
    clients: set[asyncio.StreamWriter] = set()
    token = secrets.token_hex(32) if host.USE_TCP else None
    handler = partial(_client, service, show, playlist, torrent, clients, token)
    if token:
        server = await asyncio.start_server(handler, "127.0.0.1", 0, limit=LIMIT)
        _publish(path, server.sockets[0].getsockname()[1], token)
    else:
        sock = socket.socket(socket.AF_UNIX)
        old = os.umask(0o177)  # private from the moment it exists
        try:
            sock.bind(str(path))
        finally:
            os.umask(old)
        server = await asyncio.start_unix_server(handler, sock=sock, limit=LIMIT)
    try:
        yield
    finally:
        server.close()
        for writer in clients:
            writer.close()
        path.unlink(missing_ok=True)


def _publish(path: Path, port: int, token: str) -> None:
    """Tell the native host where to connect, in one step and for this user only."""
    temporary = path.with_name(path.name + ".new")
    temporary.unlink(missing_ok=True)
    fd = os.open(temporary, os.O_CREAT | os.O_EXCL | os.O_WRONLY | BINARY, 0o600)
    with open(fd, "w", encoding="utf-8") as file:
        json.dump({"port": port, "token": token}, file)
    replace(temporary, path)


async def _client(service, show, playlist, torrent, clients, token, reader, writer) -> None:
    clients.add(writer)
    try:
        async with asyncio.timeout(READ_TIMEOUT):
            if token and not await _authenticate(reader, writer, token):
                return
            line = await reader.readline()
        if line:
            writer.write(
                json.dumps(_answer(service, show, playlist, line, torrent)).encode() + b"\n"
            )
            await writer.drain()
    except (OSError, ValueError, TimeoutError):  # gone, too long or too slow
        pass
    finally:
        clients.discard(writer)
        writer.close()


async def _authenticate(reader, writer, token: str) -> bool:
    try:
        nonce, mine = str(json.loads(await reader.readline())["nonce"]), secrets.token_hex(16)
        hello = {"nonce": mine, "proof": host.proof(token, "server", nonce, mine)}
        writer.write(json.dumps(hello).encode() + b"\n")
        answer = str(json.loads(await reader.readline())["proof"])
        return hmac.compare_digest(answer, host.proof(token, "client", nonce, mine))
    except (KeyError, TypeError, RecursionError):
        return False


def _answer(service: AppService, show, playlist, line: bytes, torrent=None) -> dict:
    try:
        message = json.loads(line)
        kind = message.get("type") if isinstance(message, dict) else None
        if kind == "add":
            if message.get("dedupe") is True and service.manager.already_have(
                _text(message, "page_url")
            ):
                return {"ok": True, "skipped": "already downloaded"}
            job_id = _add(service, message)
            if message.get("takeover") is True:
                service.note_takeover(job_id)
            return {"ok": True, "id": job_id}
        if kind == "add_many":  # a whole playlist at once: one answer per video, in order
            items = message.get("items")
            if not isinstance(items, list) or not all(isinstance(i, dict) for i in items):
                raise ValueError("items must be a list of objects")
            results = [
                _answer(service, show, playlist, json.dumps({**item, "type": "add"}).encode())
                for item in items[:MAX_BATCH]
            ]
            return {"ok": True, "results": results}
        if kind == "links_wanted":  # jobs waiting for the browser to find their file's link
            manager = service.manager
            browser = _text(message, "client")
            jobs = (
                []
                if message.get("peek") is True
                else manager.links_wanted(
                    browser, capture_ahead=message.get("capture_ahead") is True
                )
            )
            return {
                "ok": True,
                "waiting": manager.links_waiting(),
                "jobs": [
                    {"id": j.id, "page_url": j.page_url or j.url, "title": j.title or ""}
                    for j in jobs
                ],
            }
        if kind == "link":
            _link(service, message)
            return {"ok": True}
        if kind == "link_failed":
            retry = message.get("retry_after")
            service.manager.link_failed(
                _job_id(message),
                _text(message, "error"),
                rate_limited=message.get("reason") == "rate_limited",
                retry_after=float(retry) if isinstance(retry, (int, float)) else None,
                browser=_text(message, "client"),
            )
            return {"ok": True}
        if kind == "qualities":  # what a page the app opened for a pasted link offers
            service.offer_qualities(
                _text(message, "token"),
                _text(message, "url"),
                message.get("heights"),
                _text(message, "title"),
            )
            return {"ok": True}
        if kind == "picked":  # the quality chosen for it, or that its video was sent
            token = _text(message, "token")
            if message.get("done") is not True:
                return {"ok": True, **service.picked(token)}
            if (job_id := service.answered(token)) is not None:
                task = asyncio.get_running_loop().create_task(service.manager.remove(job_id))
                _removing.add(task)
                task.add_done_callback(_removing.discard)
            return {"ok": True}
        if kind == "status":  # how a job is doing, so the extension can add the next video after it
            return _status(service, message)
        if kind == "queue_status":
            return _queue_status(service, _text(message, "host"))
        if kind == "prioritize_site":
            return _prioritize(service, message)
        if kind == "abandon":  # the browser keeps a download it had offered us
            return _abandon(service, message)
        if kind == "torrent" and torrent:  # only opens the dialog, like a playlist
            source = opened.source(message)
            service.manager.read_torrent(source)  # the browser hears of one that can't be read
            torrent(source)
        elif kind == "playlist":  # only opens the dialog: the user still picks and confirms
            url = _text(message, "url")
            if _web_url(url) is None:
                raise ValueError("Only http and https pages can be listed.")
            playlist(url)
        elif kind == "show":
            show()
        elif kind != "ping":
            raise ValueError("Unknown request.")
        return {"ok": True}
    except Exception as error:  # whatever went wrong, the browser has to hear about it
        if not isinstance(error, (ValueError, TorrentError)):
            logging.exception("IPC request failed")
        return {"ok": False, "error": str(error)[:500]}


def _job_id(message: dict) -> int:
    job_id = message.get("id")
    if not isinstance(job_id, int) or isinstance(job_id, bool):
        raise ValueError("id must be a number")
    return job_id


def _link(service: AppService, message: dict) -> None:
    headers = {}
    for name, field in (
        ("Cookie", "cookies"),
        ("Referer", "referer"),
        ("User-Agent", "user_agent"),
    ):
        if value := _text(message, field):
            headers[name] = value
    service.manager.attach_link(
        _job_id(message), _text(message, "url"), headers, size_hint=message.get("size_hint")
    )


def _status(service: AppService, message: dict) -> dict:
    job_id = _job_id(message)
    try:
        job = service.manager.get(job_id)
    except KeyError:  # removed by the user, or never there
        return {"ok": True, "status": "gone"}
    progress = job.downloaded / job.size if job.size else None
    reply = {"ok": True, "status": job.status, "progress": progress, "downloaded": job.downloaded}
    if job.error:
        reply["error"] = job.error[:300]
    return reply


def _queue_status(service: AppService, site: str) -> dict:
    jobs = service.manager.list()
    target = normalize_host(site)
    return {
        "ok": True,
        "active": sum(j.status == "running" for j in jobs),
        "queued": sum(j.status == "queued" for j in jobs),
        "prioritized": bool(target) and service.site_order[:1] == [target],
    }


def _prioritize(service: AppService, message: dict) -> dict:
    site = normalize_host(_text(message, "host"))
    if not site or len(site) > 253:
        raise ValueError("host must be a site name")
    if message.get("prioritized") is False:
        service.set_site_order([entry for entry in service.site_order if entry != site])
    else:
        service.prioritize_site(site)
    return {"ok": True}


def _abandon(service: AppService, message: dict) -> dict:
    """Drop a job that has received nothing; otherwise say how much it has."""
    job_id = _job_id(message)
    try:
        job = service.manager.get(job_id)
    except KeyError:
        return {"ok": True, "downloaded": 0}
    if job.downloaded or job.status == "done":
        return {"ok": True, "downloaded": job.downloaded or 1}
    task = asyncio.get_running_loop().create_task(service.manager.remove(job_id))
    _removing.add(task)
    task.add_done_callback(_removing.discard)
    return {"ok": True, "downloaded": 0}


def _add(service: AppService, message: dict) -> int:
    url = _text(message, "url")
    if _text(message, "kind") == "page":
        if not find_tool("yt-dlp"):
            raise ValueError("No downloadable stream found on this page. Install yt-dlp to try it.")
        return service.add_download(
            url,
            kind="ytdlp",
            page_url=url,
            title=title_name(_text(message, "title")) or None,
            max_height=service.settings.quality,
        )
    if message.get("needs_link") is True:  # a video page: the browser sends the file's link later
        job_id = service.add_download(
            url,
            None,
            _file_name(_text(message, "title"), "x.mp4", False),
            page_url=_text(message, "page_url") or url,
            title=title_name(_text(message, "title")) or None,
            dedupe=message.get("dedupe") is True,
            needs_link=True,
        )
        service.manager.queued_by(job_id, _text(message, "client"))
        return job_id
    stream = _text(message, "kind") in ("hls", "dash")
    quality = service.settings.quality if stream else None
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
        safe_name(_text(message, "filename"))
        or _file_name(_text(message, "title"), url, stream, audio=quality == 0),
        kind="stream" if stream else "file",
        page_url=_text(message, "page_url") or None,
        dedupe=message.get("dedupe") is True,
        max_height=quality,
        size_hint=message.get("size_hint") if not stream else None,
    )


def _text(message: dict, key: str) -> str:
    value = message.get(key)
    if value is None:
        return ""
    if not isinstance(value, str):
        raise ValueError(f"{key} must be a string")
    return value


def _file_name(title: str, url: str, stream: bool, *, audio: bool = False) -> str | None:
    """The page title plus the media extension. None lets the engine pick a name."""
    suffix = (
        (".m4a" if audio else ".mp4")
        if stream
        else PurePosixPath(urlsplit(url).path).suffix.lower()
    )
    if suffix not in MEDIA_SUFFIXES:
        return None
    title = title.encode(errors="replace").decode()  # lone surrogates can't be stored
    # a slash in a title is text, not a folder
    name = safe_name(re.sub(r"[/\\\x00-\x1f\x7f-\x9f]", "_", title))
    if not name:
        return None
    return name if name.lower().endswith(suffix) else safe_name(name + suffix)
