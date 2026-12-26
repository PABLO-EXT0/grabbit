"""Watching a torrent's video while it downloads, against a slow seeder on this computer."""

import asyncio
import http.client
from urllib.parse import urlsplit

import pytest

from grabbit.app.service import AppService, Settings
from grabbit.app.window import MainWindow
from tests.test_torrent import Swarm, Tunnel, add, manager, qapp, until  # noqa: F401

pytest.importorskip("libtorrent")

VIDEO = {"Film/film.mkv": 24_000_000, "Film/readme.txt": 20_000}


def get(url, start=None, end=None, headers=None):
    parts = urlsplit(url)
    connection = http.client.HTTPConnection(parts.hostname, parts.port, timeout=30)
    wanted = dict(headers or {})
    if start is not None:
        wanted["Range"] = f"bytes={start}-{'' if end is None else end}"
    connection.request("GET", parts.path, headers=wanted)
    reply = connection.getresponse()
    try:
        return reply.status, reply.read()
    finally:
        connection.close()


async def test_serves_a_video_while_it_downloads_and_after(tmp_path):
    swarm, out = Swarm(tmp_path, VIDEO, rate=4_000_000), tmp_path / "out"
    original = (swarm.root / "Film/film.mkv").read_bytes()
    async with manager(tmp_path, Tunnel()) as m:
        job_id = add(m, swarm, out)
        assert m.videos(job_id) == []
        await until(lambda: any(v.ready for v in m.videos(job_id)))
        [video] = m.videos(job_id)  # the text file is not one
        assert (video.name, video.size) == ("film.mkv", len(original))
        assert m.get(job_id).status == "running"
        stream = m.watch(job_id)
        try:
            url = stream.url(video.index)
            # the end is there early, long before its turn
            status, body = await asyncio.to_thread(get, url, len(original) - 1000)
            assert (status, body) == (206, original[-1000:])
            assert m.get(job_id).status == "running"
            # a jump ahead is fetched from there
            at = 17_000_000
            status, body = await asyncio.to_thread(get, url, at, at + 500_000)
            assert (status, body) == (206, original[at : at + 500_001])
            status, body = await asyncio.to_thread(get, url)
            assert (status, body) == (200, original)
            await until(lambda: m.get(job_id).status == "done")
            status, body = await asyncio.to_thread(get, url, 100, 199)
            assert (status, body) == (206, original[100:200])
        finally:
            stream.close()


async def test_answers_only_its_own_address(tmp_path):
    swarm = Swarm(tmp_path, VIDEO, rate=2_000_000)
    async with manager(tmp_path, Tunnel()) as m:
        job_id = add(m, swarm, tmp_path / "out")
        await until(lambda: m.videos(job_id))
        stream = m.watch(job_id)
        try:
            index = m.videos(job_id)[0].index
            url = stream.url(index)
            assert urlsplit(url).hostname == "127.0.0.1"
            wrong = url.rsplit("/", 2)[0] + f"/guess/{index}"
            for address, headers in (
                (wrong, {}),
                (url.rsplit("/", 1)[0] + "/1", {}),  # the text file
                (url, {"Host": "evil.example"}),
            ):
                status, _ = await asyncio.to_thread(get, address, 0, 10, headers)
                assert status == 404
        finally:
            stream.close()


async def test_closing_ends_a_transfer_that_is_waiting(tmp_path):
    swarm = Swarm(tmp_path, VIDEO, rate=200_000)
    async with manager(tmp_path, Tunnel()) as m:
        job_id = add(m, swarm, tmp_path / "out")
        await until(lambda: m.videos(job_id))
        stream = m.watch(job_id)
        url = stream.url(m.videos(job_id)[0].index)
        reading = asyncio.create_task(asyncio.to_thread(get, url, 20_000_000))
        await until(lambda: stream.waiting > 0.3)
        stream.close()
        with pytest.raises((http.client.HTTPException, OSError)):
            await asyncio.wait_for(reading, 10)
        await m.pause(job_id)
        assert m.videos(job_id) == []


def test_what_the_player_says_when_the_video_stands_still():
    from grabbit.app.watch_window import clock, trouble

    assert trouble(1e6, 2e6, False, True) == ""
    assert "Underpass" in trouble(None, 0, True, False)
    assert "paused" in trouble(None, 0, True, True)
    assert "1.0 MB/s" in trouble(1e6, 2e6, True, True) and "2.0" in trouble(1e6, 2e6, True, True)
    assert "Getting" in trouble(3e6, 2e6, True, True)
    assert (clock(65_000), clock(3_725_000)) == ("1:05", "1:02:05")


async def test_the_window_offers_watching_and_closes_the_address(tmp_path, qapp):  # noqa: F811
    pytest.importorskip("PySide6.QtMultimedia")
    swarm = Swarm(tmp_path, VIDEO, rate=4_000_000)
    async with manager(tmp_path, Tunnel()) as m:
        service = AppService(m, Settings(tmp_path / "s.ini"))
        window = MainWindow(service)
        job_id = add(m, swarm, tmp_path / "out")
        window.refresh()
        assert window.watch_pill.isHidden()
        await until(lambda: any(v.ready for v in m.videos(job_id)))
        window.refresh()
        assert not window.watch_pill.isHidden() and "film.mkv" not in window.watch_pill.text()
        window.watch_pill.click()
        [player] = window._players
        url = player.stream.url(player.index)
        assert player.windowTitle().startswith("film.mkv")
        window.watch_pill.click()  # the same window again
        assert window._players == [player]
        player.close()
        assert player.stream.closed
        with pytest.raises(OSError):
            await asyncio.to_thread(get, url, 0, 10)
        window.quit()
