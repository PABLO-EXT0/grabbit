"""The app's end of the IPC socket: real AppService, real Manager, real unix socket."""

import asyncio
import json
import os
import socket
import stat
from contextlib import suppress

import pytest

os.environ["QT_QPA_PLATFORM"] = "offscreen"

from PySide6.QtWidgets import QApplication

from grabbit.app import ipc_server
from grabbit.app.__main__ import run
from grabbit.app.service import AppService, Settings
from grabbit.core.api import Manager
from grabbit.host import host
from tests.helpers import until


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def service(qapp, tmp_path):
    settings = Settings(tmp_path / "gui.ini")
    settings.folder = tmp_path / "downloads"
    return AppService(Manager(tmp_path / "jobs.db"), settings)


@pytest.fixture
def shown():
    return []


@pytest.fixture
async def server(service, shown):
    with ipc_server.claim():
        async with ipc_server.serve(service, lambda: shown.append(True)):
            yield


async def send(message) -> dict:
    return await asyncio.to_thread(host.request, message)


def add(**fields) -> dict:
    return {"type": "add", "url": "http://127.0.0.1:1/v/clip.mp4", "kind": "video"} | fields


async def test_add_queues_the_download_with_the_browser_headers(server, service, tmp_path):
    reply = await send(
        add(
            headers={"X-Extra": "1", "cookie": "old=1"},
            cookies="a=1; b=2",
            referer="http://site.test/page",
            user_agent="Browser/1",
            title="My Video",
        )
    )
    assert reply == {"ok": True, "id": 1}
    job = service.manager.get(1)
    assert job.url == "http://127.0.0.1:1/v/clip.mp4"
    assert job.headers == {
        "X-Extra": "1",
        "Cookie": "a=1; b=2",
        "Referer": "http://site.test/page",
        "User-Agent": "Browser/1",
    }
    assert job.dest == str(tmp_path / "downloads" / "My Video.mp4")


async def test_add_needs_only_a_url(server, service, tmp_path):
    assert (await send({"type": "add", "url": "http://127.0.0.1:1/x"}))["ok"]
    job = service.manager.get(1)
    assert job.headers == {}
    assert job.dest == str(tmp_path / "downloads") + os.sep


@pytest.mark.parametrize(
    ("title", "url", "name"),
    [
        ("AC/DC \\ live", "/a.mp4", "AC_DC _ live.mp4"),
        ("../../etc/passwd", "/a.mp4", "_.._etc_passwd.mp4"),  # leading dots are dropped
        ("line\r\nbreak\x00", "/a.webm", "line__break_.webm"),
        ("clip.MP4", "/clip.mp4?x=.exe", "clip.MP4"),
        ("lone \ud800", "/a.mp3", "lone ?.mp3"),
        ("x" * 400, "/a.mp4", "x" * 196 + ".mp4"),
        ("Watch now", "/videoplayback?id=1", ""),  # unknown type: the server names it
        ("Setup", "/a.exe", ""),
        ("...", "/a.mp4", ""),
        ("", "/a.mp4", ""),
    ],
)
async def test_title_becomes_a_safe_file_name(server, service, tmp_path, title, url, name):
    assert (await send(add(url="http://127.0.0.1:1" + url, title=title)))["ok"]
    assert service.manager.get(1).dest == str(tmp_path / "downloads") + os.sep + name


@pytest.mark.parametrize(
    "message",
    [
        {"type": "add"},
        add(url=5),
        add(url="file:///etc/passwd"),
        add(url="http://[bad"),
        add(title=["x"]),
        add(cookies=[{"name": "a"}]),
        add(headers="X: 1"),
        add(headers={"X": 1}),
        add(referer="http://x/\r\nEvil: 1"),
        add(user_agent="é"),
        add(kind="hls", url="file:///etc/passwd"),
        add(kind="dash", page_url=7),
        {"type": "exec", "cmd": "true"},
        [],
    ],
)
async def test_bad_message_is_refused_and_nothing_is_queued(server, service, message):
    reply = await send(message)
    assert reply["ok"] is False
    assert reply["error"] and len(reply["error"]) <= 500
    assert service.manager.list() == []


@pytest.mark.parametrize(
    ("kind", "title", "name"),
    [
        ("hls", "My Show", "My Show.mp4"),
        ("dash", "Ep 1.5 / finale", "Ep 1.5 _ finale.mp4"),
        ("hls", "clip.mp4", "clip.mp4"),
        ("hls", "x" * 400, "x" * 196 + ".mp4"),
        ("dash", "", ""),
    ],
)
async def test_streams_become_stream_jobs(server, service, tmp_path, kind, title, name):
    message = add(kind=kind, url="http://127.0.0.1:1/play?id=1", title=title)
    assert (await send(message | {"page_url": "http://site.test/watch"}))["ok"]
    job = service.manager.get(1)
    assert (job.kind, job.page_url) == ("stream", "http://site.test/watch")
    assert job.dest == str(tmp_path / "downloads") + os.sep + name


async def test_a_video_is_not_turned_into_a_stream(server, service):
    assert (await send(add()))["ok"]
    assert service.manager.get(1).kind == "file"


async def test_invalid_json_gets_an_error_reply(server):
    reader, writer = await asyncio.open_unix_connection(host.socket_path())
    writer.write(b"not json\n")
    assert json.loads(await reader.readline())["ok"] is False
    writer.close()


async def test_ping_and_show(server, shown):
    assert await send({"type": "ping"}) == {"ok": True}
    assert shown == []
    assert await send({"type": "show"}) == {"ok": True}
    assert shown == [True]


async def test_socket_is_private_and_removed_afterwards(service):
    async with ipc_server.serve(service, lambda: None):
        mode = host.socket_path().stat().st_mode
        assert stat.S_ISSOCK(mode) and stat.S_IMODE(mode) == 0o600
    assert not host.socket_path().exists()


async def test_stale_socket_is_replaced(service):
    with socket.socket(socket.AF_UNIX) as dead:
        dead.bind(str(host.socket_path()))
    async with ipc_server.serve(service, lambda: None):
        assert await send({"type": "ping"}) == {"ok": True}


def test_only_one_instance_can_claim_the_socket():
    with ipc_server.claim() as first:
        assert first
        assert ipc_server.claim() is None
    with ipc_server.claim() as again:
        assert again


async def test_silent_client_does_not_block_shutdown(service):
    async with asyncio.timeout(5):
        async with ipc_server.serve(service, lambda: None):
            _, writer = await asyncio.open_unix_connection(host.socket_path())
    writer.close()


@pytest.mark.parametrize("background", [False, True])
async def test_second_app_hands_over_and_exits(server, shown, tmp_path, service, background):
    stop = asyncio.Event()  # never set: run() has to return by itself
    manager = Manager(tmp_path / "second.db")
    await asyncio.wait_for(run(manager, service.settings, stop, background=background), 5)
    assert shown == ([] if background else [True])


async def test_running_app_accepts_downloads(qapp, tmp_path, service, file_server):
    stop = asyncio.Event()
    app = asyncio.create_task(run(service.manager, service.settings, stop, background=True))
    try:
        await until(host.socket_path().exists)
        reply = await send(add(url=file_server.url("1mb.bin")))
        assert reply == {"ok": True, "id": 1}
        await until(lambda: service.manager.get(1).status == "done")
    finally:
        stop.set()
        with suppress(asyncio.CancelledError):
            await app
    assert not host.socket_path().exists()


async def test_add_uses_the_browsers_file_name(server, service, tmp_path):
    message = add(url="http://127.0.0.1:1/get?id=3", kind="file", filename="/home/x/..My.iso")
    assert (await send(message))["ok"]
    assert service.manager.get(1).dest == str(tmp_path / "downloads" / "My.iso")


async def test_a_page_goes_to_ytdlp_when_installed(server, service, monkeypatch):
    message = {"type": "add", "kind": "page", "url": "http://site.test/watch?v=1"}
    monkeypatch.setattr("shutil.which", lambda name: None)
    reply = await send(message)
    assert not reply["ok"] and "No downloadable stream" in reply["error"]
    monkeypatch.setattr("shutil.which", lambda name: "/usr/bin/yt-dlp")
    assert (await send(message))["ok"]
    job = service.manager.get(1)
    assert (job.kind, job.url, job.page_url) == ("ytdlp", message["url"], message["url"])
