"""Torrents against a seeder on this computer. The loopback device stands in for Underpass;
that nothing gets out without the real one is tested in netns_torrent.py."""

import asyncio
import os
from pathlib import Path

import pytest
from PySide6.QtWidgets import QApplication

from grabbit.app import opened
from grabbit.app.river import course
from grabbit.app.service import AppService, Settings
from grabbit.app.torrent_dialog import TorrentDialog, is_extra, readable
from grabbit.app.window import MainWindow
from grabbit.core import torrent
from grabbit.core.api import Manager
from grabbit.core.torrent import Engine, Store, TorrentError
from grabbit.core.torrent import Swarm as Swarm_

lt = pytest.importorskip("libtorrent")


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


class Tunnel:
    """An Underpass whose connection the test switches."""

    device = "lo"

    def __init__(self, on=True):
        self.connected = on

    async def refresh(self):
        pass


class Swarm:
    def __init__(self, root: Path, files: dict[str, int], rate: int = 0):
        self.root = root / "seed"
        for name, size in files.items():
            (self.root / name).parent.mkdir(parents=True, exist_ok=True)
            (self.root / name).write_bytes(os.urandom(size))
        storage = lt.file_storage()
        lt.add_files(storage, str(self.root / Path(next(iter(files))).parts[0]))
        made = lt.create_torrent(storage, 16384)
        lt.set_piece_hashes(made, str(self.root))
        self.data = lt.bencode(made.generate())
        self.session = lt.session(
            {
                "listen_interfaces": "127.0.0.1:0",
                "enable_dht": False,
                "enable_lsd": False,
                "enable_upnp": False,
                "enable_natpmp": False,
                "upload_rate_limit": rate,
                "allow_multiple_connections_per_ip": True,
                "ignore_limits_on_local_network": False,
            }
        )
        params = lt.add_torrent_params()
        params.ti = lt.torrent_info(lt.bdecode(self.data))
        params.save_path = str(self.root)
        self.handle = self.session.add_torrent(params)

    @property
    def magnet(self) -> str:
        uri = lt.make_magnet_uri(lt.torrent_info(lt.bdecode(self.data)))
        return f"{uri}&x.pe=127.0.0.1:{self.session.listen_port()}"


def manager(tmp_path: Path, tunnel: Tunnel) -> Manager:
    engine = Engine(
        Store(tmp_path / "torrents"),
        "lo",
        allow_local=True,
        enable_dht=False,
        dht_bootstrap_nodes="",
    )
    return Manager(tmp_path / "db", vpn=tunnel, torrents=engine, interval=0.1)


def add(m: Manager, swarm: Swarm, out: Path, files=None) -> int:
    """By magnet link, so the file list comes from the seeder too."""
    return m.add_torrent(swarm.magnet, out, files)


async def until(condition, seconds=30):
    async with asyncio.timeout(seconds):
        while not condition():  # noqa: ASYNC110
            await asyncio.sleep(0.05)


FILES = {"Show/one.mkv": 300_000, "Show/extra/two.txt": 40_000}


async def test_downloads_from_a_magnet_and_stops(tmp_path):
    swarm, out = Swarm(tmp_path, FILES), tmp_path / "out"
    async with manager(tmp_path, Tunnel()) as m:
        events = m.subscribe_queue_events()
        job_id = add(m, swarm, out)
        await until(lambda: m.get(job_id).status in ("done", "failed"))
        job = m.get(job_id)
        assert (job.status, job.error) == ("done", None)
        assert m.swarm(job_id) is None  # no longer downloading
        assert job.path == out / "Show"
        for name in FILES:
            assert (out / name).read_bytes() == (swarm.root / name).read_bytes()
        assert sorted(p.name for p in out.iterdir()) == ["Show"]
        await until(lambda: not m._queue.torrents.busy)  # no seeding
        await until(lambda: events.qsize() >= 2)
        kinds = [events.get_nowait().kind for _ in range(events.qsize())]
        assert kinds[:2] == ["torrent_on", "torrent_off"]
        await m.remove(job_id, delete_file=True)
        assert not (out / "Show").exists()


async def test_only_the_chosen_files_and_nothing_of_the_users_is_touched(tmp_path):
    swarm, out = Swarm(tmp_path, FILES), tmp_path / "out"
    (out / "Show").mkdir(parents=True)
    (out / "Show" / "mine.txt").write_text("keep")
    info = torrent.read_torrent(swarm.data)
    chosen = [i for i, name, _ in info.files if name.endswith("two.txt")]
    async with manager(tmp_path, Tunnel()) as m:
        job_id = add(m, swarm, out, chosen)
        await until(lambda: m.get(job_id).status in ("done", "failed"))
        job = m.get(job_id)
        assert (job.status, job.error, job.path) == ("done", None, out / "Show (1)")
        assert (job.path / "extra" / "two.txt").stat().st_size == 40_000
        assert not (job.path / "one.mkv").exists()
        assert (out / "Show" / "mine.txt").read_text() == "keep"


async def test_waits_without_underpass_and_pauses_when_it_drops(tmp_path):
    swarm, out = Swarm(tmp_path, {"big.bin": 3_000_000}, rate=400_000), tmp_path / "out"
    tunnel = Tunnel(on=False)
    async with manager(tmp_path, tunnel) as m:
        events = m.subscribe_queue_events()
        job_id = m.add_torrent(swarm.data, out)
        # the seeder is named in a magnet link only, so tell the job about it
        m._db.update(job_id, url=swarm.magnet)
        await asyncio.sleep(1)
        assert m.get(job_id).status == "queued" and not out.exists()
        tunnel.connected = True
        await until(lambda: m.get(job_id).downloaded > 100_000)
        tunnel.connected = False
        await until(lambda: m.get(job_id).status == "queued")
        assert not m._queue.torrents.busy
        kinds = [events.get_nowait().kind for _ in range(events.qsize())]
        assert kinds == ["torrent_on", "torrent_paused"]
        tunnel.connected = True
        await until(lambda: m.get(job_id).status in ("done", "failed"))
        assert m.get(job_id).status == "done"
        assert (out / "big.bin").read_bytes() == (swarm.root / "big.bin").read_bytes()


async def test_pause_cancel_and_duplicates(tmp_path):
    swarm, out = Swarm(tmp_path, {"big.bin": 3_000_000}, rate=200_000), tmp_path / "out"
    async with manager(tmp_path, Tunnel()) as m:
        job_id = add(m, swarm, out)
        with pytest.raises(ValueError, match="already"):
            add(m, swarm, out)
        await until(lambda: m.get(job_id).downloaded > 0)
        await m.pause(job_id)
        assert m.get(job_id).status == "paused" and not m._queue.torrents.busy
        await m.cancel(job_id)
        assert not list(out.iterdir())


async def test_file_list_of_a_magnet(tmp_path):
    swarm = Swarm(tmp_path, FILES)
    async with manager(tmp_path, Tunnel()) as m:
        assert m.read_torrent(swarm.magnet).files == ()
        info = await asyncio.wait_for(m.torrent_metadata(swarm.magnet), 30)
        assert sorted((n, s) for _, n, s in info.files) == sorted(FILES.items())
        assert m.read_torrent(swarm.magnet).files == info.files  # kept


@pytest.mark.parametrize("bad", ["magnet:?dn=x", "http://a.example/", b"nonsense", b"de"])
def test_bad_input_is_refused(bad):
    read = torrent.read_torrent if isinstance(bad, bytes) else torrent.read_magnet
    with pytest.raises(TorrentError):
        read(bad)


def test_what_the_desktop_hands_over(tmp_path):
    file = tmp_path / "a b.torrent"
    file.write_bytes(b"d4:spam4:eggse")
    assert opened.request("magnet:?xt=urn:btih:1") == {
        "type": "torrent",
        "magnet": "magnet:?xt=urn:btih:1",
    }
    assert opened.request("--background") is None
    message = opened.request(file.as_uri())
    assert opened.source(message) == b"d4:spam4:eggse"
    assert opened.source({"data": "ZGU="}) == b"de"
    with pytest.raises(TorrentError):
        opened.source({"path": "/etc/passwd"})


@pytest.mark.parametrize("by_magnet", [False, True])
async def test_the_dialog_adds_the_ticked_files(qapp, tmp_path, by_magnet):
    swarm = Swarm(tmp_path, FILES)
    async with manager(tmp_path, Tunnel()) as m:
        settings = Settings(tmp_path / "gui.ini")
        settings.folder = tmp_path / "out"
        dialog = TorrentDialog(AppService(m, settings), swarm.magnet if by_magnet else swarm.data)
        await until(lambda: len(dialog.rows) == 2)
        dialog.rows[0].box.setChecked(False)
        dialog.accept()
        (job,) = m.list()
        assert job.kind == "torrent" and len(job.files.split(",")) == 1
        await m.cancel(job.id)


def test_seeders_and_speed_in_plain_words():
    assert course.seeders_text(None) == ""
    assert course.seeders_text(Swarm_()) == "Looking for seeders"
    assert course.seeders_text(Swarm_(1, 2, 1)) == "1 seeder"
    assert course.seeders_text(Swarm_(8, 20, 120)) == "8 of 120 seeders"
    assert "more seeders" in course.speed_hint(Swarm_(), 0, 0)
    assert "Few seeders" in course.speed_hint(Swarm_(2, 3, 2), 100_000, 0)
    assert "speed limit" in course.speed_hint(Swarm_(30, 40, 90), 1_000_000, 1_048_576)
    assert "as the seeders send" in course.speed_hint(Swarm_(30, 40, 90), 1_000_000, 0)


@pytest.mark.parametrize("size", [(1880, 998), (1280, 800), (940, 998), (620, 998), (560, 420)])
def test_a_notice_covers_neither_the_link_field_nor_the_buttons(qapp, tmp_path, size):
    service = AppService(Manager(tmp_path / "db"), Settings(tmp_path / "gui.ini"))
    window = MainWindow(service)
    window.resize(*size)
    window.show()
    qapp.processEvents()
    window.statusBar().showMessage("Torrent mode on ✓")
    qapp.processEvents()
    notice, shore = window.toast.geometry(), window.top_bar
    assert window.backdrop.rect().contains(notice)
    for part in (shore.link, shore.line, shore.all_btn, shore.tune):
        assert not notice.intersects(part.geometry())
    window.close()


def test_names_in_words_and_extras_folded_away():
    assert readable("Old.Sailing.Film.2160p.mp4") == "Old Sailing Film 2160p"
    assert readable("Some Show (2001)") == "Some Show (2001)"
    total = 3_000_000_034
    assert is_extra("a/readme.txt", 34, 3_000_000_000, total)
    assert not is_extra("a/film.mp4", 3_000_000_000, 3_000_000_000, total)
    assert not is_extra("a/film.srt", 900, 3_000_000_000, total)
    assert not is_extra("a/two.txt", 40_000, 300_000, 340_000)


async def test_seeders_are_counted_before_the_download_and_nothing_is_kept(tmp_path):
    swarm, out = Swarm(tmp_path, FILES), tmp_path / "out"
    heard = []
    async with manager(tmp_path, Tunnel()) as m:
        await m.torrent_metadata(swarm.magnet)
        task = asyncio.ensure_future(m.watch_swarm(swarm.magnet, heard.append))
        await until(lambda: heard and heard[-1].seeds == 1)
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        await until(lambda: not m._queue.torrents.busy)
        assert m.list() == [] and not out.exists()
        assert not list((tmp_path / "torrents").glob("*.look"))


async def test_the_picker_lies_over_the_window_and_fits_it(qapp, tmp_path):
    swarm = Swarm(tmp_path, FILES)
    async with manager(tmp_path, Tunnel(on=False)) as m:
        window = MainWindow(AppService(m, Settings(tmp_path / "gui.ini")))
        for size in ((1280, 800), (560, 420)):
            window.resize(*size)
            window.show()
            window.open_torrent(swarm.data)
            qapp.processEvents()
            (sheet,) = window.backdrop.findChildren(TorrentDialog)
            assert not sheet.isWindow() and sheet.geometry() == window.backdrop.rect()
            for part in (sheet.ok, sheet.folder):
                assert sheet.rect().contains(part.mapTo(sheet, part.rect().bottomRight()))
            sheet.reject()
            sheet.setParent(None)
        window.close()
