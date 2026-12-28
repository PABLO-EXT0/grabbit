"""The app's end of the IPC socket: real AppService, real Manager, real socket.

Every test runs over the unix socket and over the loopback port Windows uses.
"""

import asyncio
import json
import os
import socket
import stat
from contextlib import suppress
from pathlib import Path

import pytest

os.environ["QT_QPA_PLATFORM"] = "offscreen"

from PySide6.QtWidgets import QApplication

from grabbit.app import ipc_server
from grabbit.app.__main__ import run
from grabbit.app.service import AppService, Settings
from grabbit.core.api import Manager
from grabbit.core.osutil import portable_name
from grabbit.host import host
from tests.helpers import until


@pytest.fixture(autouse=True, params=["unix", "tcp"])
def transport(request, monkeypatch):
    if request.param == "unix" and not hasattr(socket, "AF_UNIX"):
        pytest.skip("no unix sockets here")
    monkeypatch.setattr(host, "USE_TCP", request.param == "tcp")
    return request.param


async def connect():
    """A raw connection that is past the handshake."""
    sock = await asyncio.to_thread(host._connect)
    sock.setblocking(False)
    return await asyncio.open_connection(sock=sock)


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
def playlists():
    return []


@pytest.fixture
async def server(service, shown, playlists):
    with ipc_server.claim():
        async with ipc_server.serve(service, lambda: shown.append(True), playlists.append):
            yield


async def send(message) -> dict:
    return await asyncio.to_thread(host.request, message)


def add(**fields) -> dict:
    return {"type": "add", "url": "http://127.0.0.1:1/v/clip.mp4", "kind": "video"} | fields


async def test_detected_video_preserves_unverified_size_and_source(service):
    job_id = ipc_server._add(
        service,
        add(page_url="https://site.test/source", size_hint=321654),
    )
    job = service.manager.get(job_id)
    assert job.page_url == "https://site.test/source"
    assert job.size_hint == 321654
    assert job.size is None
    assert job.link_state == ""


async def test_deferred_link_preserves_browser_size_hint(service):
    job_id = ipc_server._add(
        service,
        add(
            page_url="http://127.0.0.1:1/watch/clip",
            title="Synthetic clip",
            needs_link=True,
            dedupe=True,
        ),
    )
    reply = ipc_server._answer(
        service,
        lambda: None,
        lambda _: None,
        json.dumps(
            {
                "type": "link",
                "id": job_id,
                "url": "http://127.0.0.1:1/files/clip.mp4",
                "referer": "http://127.0.0.1:1/watch/clip",
                "size_hint": 321654,
            }
        ).encode(),
    )
    assert reply == {"ok": True}
    job = service.manager.get(1)
    assert job.url == "http://127.0.0.1:1/files/clip.mp4"
    assert job.page_url == "http://127.0.0.1:1/watch/clip"
    assert job.headers["Referer"] == "http://127.0.0.1:1/watch/clip"
    assert job.size_hint == 321654
    assert job.size is None


@pytest.mark.parametrize("size_hint", [0, -1, True, 2**53, "321654", 321.5])
async def test_deferred_link_ignores_invalid_size_hint(service, size_hint):
    job_id = ipc_server._add(service, add(needs_link=True))
    reply = ipc_server._answer(
        service,
        lambda: None,
        lambda _: None,
        json.dumps(
            {
                "type": "link",
                "id": job_id,
                "url": "http://127.0.0.1:1/files/clip.mp4",
                "size_hint": size_hint,
            }
        ).encode(),
    )
    assert reply == {"ok": True}
    assert service.manager.get(1).size_hint is None


async def test_deferred_link_does_not_replace_known_size(service):
    job_id = ipc_server._add(service, add(needs_link=True))
    service.manager._db.update(1, size=654321, downloaded=8192)
    assert ipc_server._answer(
        service,
        lambda: None,
        lambda _: None,
        json.dumps(
            {
                "type": "link",
                "id": job_id,
                "url": "http://127.0.0.1:1/files/clip.mp4",
                "size_hint": 321654,
            }
        ).encode(),
    ) == {"ok": True}
    job = service.manager.get(1)
    assert job.size == 654321
    assert job.downloaded == 8192
    assert job.size_hint is None


async def test_deferred_link_does_not_add_estimate_to_partial_download(service):
    job_id = ipc_server._add(service, add(needs_link=True))
    service.manager._db.update(job_id, downloaded=8192)
    reply = ipc_server._answer(
        service,
        lambda: None,
        lambda _: None,
        json.dumps(
            {
                "type": "link",
                "id": job_id,
                "url": "http://127.0.0.1:1/files/clip.mp4",
                "size_hint": 321654,
            }
        ).encode(),
    )
    assert reply == {"ok": True}
    job = service.manager.get(job_id)
    assert job.size is None
    assert job.downloaded == 8192
    assert job.size_hint is None


async def test_links_wanted_capture_ahead_is_opt_in_and_limited_to_one(service, tmp_path):
    manager = service.manager
    for index in range(manager.max_jobs):
        running_id = manager._db.add(
            f"http://127.0.0.1:1/running/{index}.mp4",
            {},
            str(tmp_path / f"running-{index}.mp4"),
            1,
            "file",
            None,
            None,
            False,
            None,
            None,
            False,
            False,
            None,
        )
        manager._db.update(running_id, status="running")
    first = ipc_server._add(service, add(needs_link=True, page_url="http://127.0.0.1:1/a"))
    second = ipc_server._add(service, add(needs_link=True, page_url="http://127.0.0.1:1/b"))

    def request(capture_ahead):
        return ipc_server._answer(
            service,
            lambda: None,
            lambda _: None,
            json.dumps(
                {"type": "links_wanted", "client": "synthetic", "capture_ahead": capture_ahead}
            ).encode(),
        )

    assert request(False)["jobs"] == []
    assert [job["id"] for job in request(True)["jobs"]] == [first]
    assert [job["id"] for job in request(True)["jobs"]] == [first]
    assert manager.get(second).link_state == "need"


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


async def test_a_playlist_request_opens_the_dialog_and_adds_nothing(server, service, playlists):
    page = "http://site.test/list?x=1#all"
    assert await send({"type": "playlist", "url": page}) == {"ok": True}
    assert playlists == [page] and service.jobs() == []


@pytest.mark.parametrize("url", ["file:///etc/passwd", "--exec=rm", "", None, 5])
async def test_a_playlist_request_needs_a_web_page(server, playlists, url):
    reply = await send({"type": "playlist", "url": url})
    assert not reply["ok"] and playlists == []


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
    expected = str(tmp_path / "downloads") + os.sep + portable_name(name)  # no "?" on Windows
    assert service.manager.get(1).dest == expected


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
    reader, writer = await connect()
    writer.write(b"not json\n")
    assert json.loads(await reader.readline())["ok"] is False
    writer.close()


async def test_ping_and_show(server, shown):
    assert await send({"type": "ping"}) == {"ok": True}
    assert shown == []
    assert await send({"type": "show"}) == {"ok": True}
    assert shown == [True]


async def test_socket_is_private_and_removed_afterwards(service, transport):
    async with ipc_server.serve(service, lambda: None, print):
        mode = host.socket_path().stat().st_mode
        if os.name == "posix":
            assert stat.S_ISSOCK(mode) == (transport == "unix") and stat.S_IMODE(mode) == 0o600
    assert not host.socket_path().exists()


async def test_stale_socket_is_replaced(service):
    host.socket_path().write_text("left behind")
    async with ipc_server.serve(service, lambda: None, print):
        assert await send({"type": "ping"}) == {"ok": True}


def test_only_one_instance_can_claim_the_socket():
    with ipc_server.claim() as first:
        assert first
        assert ipc_server.claim() is None
    with ipc_server.claim() as again:
        assert again


async def test_silent_client_does_not_block_shutdown(service):
    async with asyncio.timeout(5):
        async with ipc_server.serve(service, lambda: None, print):
            _, writer = await connect()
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

    # yt-dlp is a dependency and is found beside the interpreter, so each lookup is patched here
    def tool(found):
        def find(name, *args):
            return ("/usr/bin/yt-dlp" if found else None) if name == "yt-dlp" else None

        for module in ("grabbit.app.ipc_server", "grabbit.core.api", "grabbit.core.streams.ytdlp"):
            monkeypatch.setattr(f"{module}.find_tool", find)

    tool(False)
    reply = await send(message)
    assert not reply["ok"] and "No downloadable stream" in reply["error"]
    tool(True)
    assert (await send(message))["ok"]
    job = service.manager.get(1)
    assert (job.kind, job.url, job.page_url) == ("ytdlp", message["url"], message["url"])
    assert job.title is None


@pytest.fixture
def tcp(monkeypatch, transport):
    if transport != "tcp":
        pytest.skip("only the port needs a secret")


@pytest.mark.parametrize(
    "first",
    [b'{"type": "add", "url": "http://x/"}\n', b'{"nonce": "n"}\n{"proof": "guess"}\n', b"[]\n"],
    ids=["no handshake", "wrong secret", "junk"],
)
async def test_a_caller_without_the_secret_is_dropped(tcp, server, service, first):
    port = json.loads(host.socket_path().read_text())["port"]
    reader, writer = await asyncio.open_connection("127.0.0.1", port)
    writer.write(first + json.dumps(add()).encode() + b"\n")
    with suppress(ConnectionError):
        await asyncio.wait_for(reader.read(), 5)  # until the app hangs up
    writer.close()
    assert service.manager.list() == []


async def test_nothing_is_sent_to_whoever_took_over_the_port(tcp):
    received = []

    async def squatter(reader, writer):
        received.append(await reader.readline())
        writer.write(b'{"nonce": "n", "proof": "guess"}\n')
        received.append(await reader.read())
        writer.close()

    async with await asyncio.start_server(squatter, "127.0.0.1", 0) as other:
        port = other.sockets[0].getsockname()[1]
        host.socket_path().write_text(json.dumps({"port": port, "token": "secret"}))
        with pytest.raises(host.NOT_RUNNING):
            await send(add(cookies="session=private"))
        await until(lambda: len(received) == 2)
    assert received[1] == b"" and b"private" not in received[0]


async def test_a_page_title_is_kept_as_a_safe_fallback_name(server, service, monkeypatch):
    monkeypatch.setattr("shutil.which", lambda name: "/usr/bin/yt-dlp")
    message = {"type": "add", "kind": "page", "url": "http://site.test/reel/1/"}
    assert (await send({**message, "title": "Trip/../home\n" + "x" * 300}))["ok"]
    title = service.manager.get(1).title
    assert title and "/" not in title and "\n" not in title and len(title) <= 100
    assert (await send({**message, "title": "  "}))["ok"]
    assert service.manager.get(2).title is None


async def test_status_reports_how_the_job_is_doing(server, service):
    job = (await send(add()))["id"]
    reply = await send({"type": "status", "id": job})
    assert reply["ok"] and reply["status"] in ("queued", "running", "failed")
    assert "progress" in reply


async def test_status_of_a_removed_job_is_gone(server):
    assert await send({"type": "status", "id": 999}) == {"ok": True, "status": "gone"}


@pytest.mark.parametrize("bad", [None, "1", True, 1.5])
async def test_status_needs_a_job_number(server, bad):
    assert (await send({"type": "status", "id": bad}))["ok"] is False


def kvs_add(slug, **fields):
    page = f"https://site.test/videos/{slug}/"
    fields = {"page_url": page, "dedupe": True} | fields
    return add(url=f"http://127.0.0.1:1/{slug}.mp4", **fields)


async def test_a_video_already_queued_is_skipped(server, service):
    assert (await send(kvs_add("a")))["id"] == 1
    reply = await send(kvs_add("a", page_url="http://SITE.test/videos/a"))
    assert reply == {"ok": True, "skipped": "already downloaded"}
    assert len(service.manager.list()) == 1
    assert (await send(kvs_add("b")))["id"] == 2


async def test_a_finished_video_is_skipped_even_after_its_job_is_removed(server, service):
    service.manager._db.mark_finished("https://site.test/videos/a/")
    assert await send(kvs_add("a")) == {"ok": True, "skipped": "already downloaded"}
    assert (await send(add(page_url="https://site.test/videos/a/")))["ok"]  # no dedupe flag: added


async def test_two_videos_with_the_same_storage_link_are_both_queued(server, service):
    """Dedupe keys on the video's page, never on the (possibly shared or reused) file URL."""
    same = "http://127.0.0.1:1/shared.mp4"
    assert (await send(add(url=same, page_url="https://site.test/videos/a/", dedupe=True)))[
        "id"
    ] == 1
    reply = await send(add(url=same, page_url="https://site.test/videos/b/", dedupe=True))
    assert reply["ok"] and reply.get("id") == 2 and "skipped" not in reply
    assert len(service.manager.list()) == 2
    # a different URL for a page already queued is still the same video
    assert (
        await send(
            add(
                url="http://127.0.0.1:1/other.mp4",
                page_url="https://site.test/videos/a/",
                dedupe=True,
            )
        )
    )["skipped"]


async def test_percent_encoded_page_urls_match_the_plain_ones(server, service):
    first = kvs_add("caf\u00e9", page_url="https://site.test/videos/caf%C3%A9/")
    assert (await send(first))["id"] == 1
    reply = await send(kvs_add("x", page_url="https://site.test/videos/caf\u00e9"))
    assert reply == {"ok": True, "skipped": "already downloaded"}


def link_add(slug, **fields):
    page = f"https://site.test/videos/{slug}/"
    return {
        "type": "add",
        "url": page,
        "page_url": page,
        "dedupe": True,
        "needs_link": True,
        "title": f"Video {slug}",
    } | fields


async def test_a_page_job_waits_for_its_link_and_is_skipped_when_added_again(server, service):
    reply = await send(link_add("a"))
    assert reply["ok"] and reply["id"] == 1
    job = service.manager.get(1)
    assert (job.status, job.link_state, job.url) == (
        "queued",
        "need",
        "https://site.test/videos/a/",
    )
    assert job.dest.endswith("Video a.mp4")
    assert await send(link_add("a")) == {"ok": True, "skipped": "already downloaded"}
    assert len(service.manager.list()) == 1


async def test_links_wanted_hands_out_at_most_max_jobs_and_link_attaches(server, service):
    service.manager.max_jobs = 2
    for slug in "abc":
        await send(link_add(slug))
    wanted = await send({"type": "links_wanted"})
    assert [j["id"] for j in wanted["jobs"]] == [1, 2]
    assert wanted["jobs"][0]["page_url"] == "https://site.test/videos/a/"
    again = await send({"type": "links_wanted"})  # the same two, nothing new
    assert [j["id"] for j in again["jobs"]] == [1, 2]
    reply = await send(
        {
            "type": "link",
            "id": 1,
            "url": "http://127.0.0.1:1/a.mp4",
            "referer": "https://site.test/",
            "cookies": "k=v",
        }
    )
    assert reply == {"ok": True}
    job = service.manager.get(1)
    assert job.link_state == "have" and job.url == "http://127.0.0.1:1/a.mp4"
    assert job.headers == {"Referer": "https://site.test/", "Cookie": "k=v"}
    # job 1 holds a slot until it runs, so job 3 still waits
    assert [j["id"] for j in (await send({"type": "links_wanted"}))["jobs"]] == [2]


async def test_link_needs_a_waiting_job_and_a_web_address(server, service):
    await send(link_add("a"))
    assert not (await send({"type": "link", "id": 1, "url": "file:///etc/passwd"}))["ok"]
    assert not (await send({"type": "link", "id": 9, "url": "http://x.test/a.mp4"}))["ok"]
    assert (await send({"type": "link", "id": 1, "url": "http://x.test/a.mp4"}))["ok"]
    assert not (await send({"type": "link", "id": 1, "url": "http://x.test/b.mp4"}))["ok"]


async def test_link_failed_asks_again_and_gives_up_after_three(server, service):
    await send(link_add("a"))
    for _ in range(2):
        await send({"type": "links_wanted"})
        assert (await send({"type": "link_failed", "id": 1, "error": "nope"}))["ok"]
        assert service.manager.get(1).link_state == "need"
    await send({"type": "links_wanted"})
    await send({"type": "link_failed", "id": 1, "error": "nope"})
    job = service.manager.get(1)
    assert job.status == "failed" and "nope" in job.error


async def test_add_many_queues_a_whole_playlist_in_one_message(server, service):
    await send(link_add("a"))
    items = [{k: v for k, v in link_add(s).items() if k != "type"} for s in ("a", "b", "c")] + [
        {"url": "ftp://bad"}
    ]
    reply = await send({"type": "add_many", "items": items})
    assert reply["ok"], reply
    got = reply["results"]
    assert got[0] == {"ok": True, "skipped": "already downloaded"}
    assert got[1]["id"] == 2 and got[2]["id"] == 3 and got[3]["ok"] is False
    assert not (await send({"type": "add_many", "items": "x"}))["ok"]


async def test_links_wanted_peek_asks_for_nothing_and_counts_the_waiting(server, service):
    await send(link_add("a"))
    await send(link_add("b"))
    peek = await send({"type": "links_wanted", "peek": True})
    assert peek == {"ok": True, "waiting": 2, "jobs": []}
    assert service.manager.get(1).link_state == "need"
    assert (await send({"type": "links_wanted"}))["waiting"] == 2


@pytest.mark.parametrize("quality", [None, 480])
async def test_the_default_quality_applies_to_extension_streams_and_pages(
    server, service, monkeypatch, quality
):
    for module in ("grabbit.app.ipc_server", "grabbit.core.api"):
        monkeypatch.setattr(f"{module}.find_tool", lambda name: f"/usr/bin/{name}")
    service.settings.quality = quality
    stream = await send(add(url="http://127.0.0.1:1/v/a.m3u8", kind="hls"))
    page = await send({"type": "add", "kind": "page", "url": "http://site.test/watch?v=1"})
    file = await send(add())
    get = service.manager.get
    assert [get(r["id"]).max_height for r in (stream, page, file)] == [quality, quality, None]


async def test_audio_only_quality_names_an_extension_stream_as_audio(server, service, monkeypatch):
    for module in ("grabbit.app.ipc_server", "grabbit.core.api"):
        monkeypatch.setattr(f"{module}.find_tool", lambda name: f"/usr/bin/{name}")
    service.settings.quality = 0
    reply = await send(add(url="http://127.0.0.1:1/v/a.m3u8", kind="hls", title="Song"))
    job = service.manager.get(reply["id"])
    assert (job.kind, job.max_height, Path(job.dest).name) == ("ytdlp", 0, "Song.m4a")


async def test_prioritize_site_and_queue_status_reach_the_desktop_queue(server, service):
    await send(add(page_url="http://www.site.test/watch"))
    ask = {"type": "queue_status", "host": "www.site.test"}
    assert await send(ask) == {"ok": True, "active": 0, "queued": 1, "prioritized": False}
    service.set_site_order(["other.test"])
    on = {"type": "prioritize_site", "host": "WWW.Site.test", "prioritized": True}
    assert await send(on) == {"ok": True}
    assert service.site_order == ["site.test", "other.test"]
    assert (await send(ask))["prioritized"] is True
    assert await send(on | {"prioritized": False}) == {"ok": True}
    assert service.site_order == ["other.test"]
    assert (await send(on | {"host": ""}))["ok"] is False


async def test_an_abandoned_takeover_is_removed_unless_bytes_arrived(server, service):
    first, second = [(await send(add()))["id"] for _ in range(2)]
    assert await send({"type": "abandon", "id": first}) == {"ok": True, "downloaded": 0}
    await until(lambda: [j.id for j in service.manager.list()] == [second])
    service.manager._db.update(second, downloaded=10)
    assert await send({"type": "abandon", "id": second}) == {"ok": True, "downloaded": 10}
    assert service.manager.get(second).status == "queued"
    assert await send({"type": "abandon", "id": 999}) == {"ok": True, "downloaded": 0}
