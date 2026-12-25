"""Torrents, through libtorrent, only ever over one network interface (Underpass's).

Three things keep a torrent off the normal connection: the queue runs one only while
Underpass says it is connected, the session is halted the moment it stops being, and every
socket is bound to the tunnel's interface, so that without it there is no way out
(`tests/netns_torrent.py` proves that one). Nothing is seeded: a finished torrent leaves the
session at once. A download is written into "<name>.part/" and moved out when complete.
"""

import asyncio
import os
import shutil
import threading
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from urllib.parse import parse_qs, urlsplit

from .errors import describe
from .probe import safe_name
from .segmenter import part_path, unique_path

MAX_TORRENT = 10 << 20  # no honest .torrent file is larger
POLL = 0.5
# Home and carrier networks: Underpass sends these around the tunnel, so no peer may be there.
LOCAL = (
    ("0.0.0.0", "0.255.255.255"),
    ("10.0.0.0", "10.255.255.255"),
    ("100.64.0.0", "100.127.255.255"),
    ("127.0.0.0", "127.255.255.255"),
    ("169.254.0.0", "169.254.255.255"),
    ("172.16.0.0", "172.31.255.255"),
    ("192.168.0.0", "192.168.255.255"),
    ("224.0.0.0", "255.255.255.255"),
    ("::", "::1"),
    ("fc00::", "fdff:ffff:ffff:ffff:ffff:ffff:ffff:ffff"),
    ("fe80::", "febf:ffff:ffff:ffff:ffff:ffff:ffff:ffff"),
)


class TorrentError(Exception):
    """A torrent that can't be read or downloaded; the message is for the user."""


@dataclass(frozen=True)
class Swarm:
    """Who a running torrent is getting from."""

    seeds: int = 0  # connected, with all of it
    peers: int = 0  # connected, seeders among them
    known: int = 0  # seeders heard of, from trackers or other peers


# libtorrent's own values are made for a small machine that shares for weeks. A torrent here
# leaves as soon as it is complete, so it finds its peers quickly and keeps them busy.
FAST = {
    "connection_speed": 100,  # peers tried each second
    "torrent_connect_boost": 100,  # tried at once when a torrent starts
    "peer_connect_timeout": 7,
    "max_out_request_queue": 1500,  # blocks asked of one peer ahead of time
    "request_queue_time": 5,
    "max_peer_recv_buffer_size": 5 << 20,
    "recv_socket_buffer_size": 1 << 20,
    "mixed_mode_algorithm": 0,  # TCP keeps its pace next to uTP inside a tunnel
    "strict_end_game_mode": False,  # the last pieces don't wait for one slow peer
}


class Halted(TorrentError):
    """The tunnel went away."""


@dataclass(frozen=True)
class Info:
    key: str  # the info hash, naming the torrent in the list and on disk
    name: str
    files: tuple[tuple[int, str, int], ...] = ()  # (index, path, size); empty while unknown
    magnet: str = ""


def _lt():
    try:
        import libtorrent
    except ImportError as error:
        raise TorrentError("This build of Grabbit can't download torrents.") from error
    return libtorrent


def available() -> bool:
    try:
        _lt()
    except TorrentError:
        return False
    return True


def is_magnet(text: str) -> bool:
    return text.strip().lower().startswith("magnet:?")


def _key(hashes) -> str:
    return str(hashes.v1 if hashes.has_v1() else hashes.v2)


def read_magnet(uri: str) -> Info:
    lt = _lt()
    uri = uri.strip()
    try:
        if not is_magnet(uri) or len(uri) > 65536:
            raise ValueError
        params = lt.parse_magnet_uri(uri)
        if not (params.info_hashes.has_v1() or params.info_hashes.has_v2()):
            raise ValueError
    except (RuntimeError, ValueError) as error:
        raise TorrentError("That magnet link can't be read.") from error
    key = _key(params.info_hashes)
    named = parse_qs(urlsplit(uri).query).get("dn", [""])[0]
    return Info(key, safe_name(named) or f"Torrent {key[:8]}", magnet=uri)


def _load(data: bytes):
    lt = _lt()
    if len(data) > MAX_TORRENT:
        raise TorrentError("That .torrent file is too large.")
    try:
        return lt.torrent_info(lt.bdecode(data))
    except Exception as error:  # whatever libtorrent makes of a bad file
        raise TorrentError("That .torrent file can't be read.") from error


def read_torrent(data: bytes) -> Info:
    lt = _lt()
    ti = _load(data)
    storage = ti.layout()
    files = tuple(
        (i, storage.file_path(i), storage.file_size(i))
        for i in range(storage.num_files())
        if not _skipped(lt, storage, i)
    )
    if not files:
        raise TorrentError("That torrent holds no files.")
    return Info(_key(ti.info_hashes()), ti.name(), files, lt.make_magnet_uri(ti))


def _skipped(lt, storage, index: int) -> bool:
    """Padding is not a file, and a link could point anywhere."""
    odd = lt.file_storage.flag_pad_file | lt.file_storage.flag_symlink
    return bool(storage.file_flags(index) & odd)


class Store:
    """The .torrent file of each torrent in the list, so resuming asks nobody for it again."""

    def __init__(self, folder: Path):
        self.folder = folder

    def path(self, key: str) -> Path:
        return self.folder / f"{key}.torrent"

    def save(self, key: str, data: bytes) -> None:
        self.folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        temporary = self.path(key).with_suffix(".new")
        temporary.write_bytes(data)
        os.replace(temporary, self.path(key))

    def load(self, key: str) -> bytes | None:
        try:
            return self.path(key).read_bytes()
        except FileNotFoundError:
            return None

    def forget(self, key: str) -> None:
        self.path(key).unlink(missing_ok=True)


class Engine:
    """One libtorrent session, there only while something uses it."""

    def __init__(self, store: Store, device: str, *, allow_local: bool = False, **settings):
        self.store, self.device = store, device
        self.allow_local = allow_local  # tests talk to themselves
        self.settings = settings  # tests turn the DHT off
        self._session = None
        self._users = 0
        self.halted = False
        self.swarms: dict[int, Swarm] = {}  # by job, while it downloads
        self._downloading: set[str] = set()  # their info hashes

    @property
    def busy(self) -> bool:
        return self._users > 0

    def halt(self) -> None:
        """Stop all torrent traffic now; whoever is using the session gets `Halted`."""
        if self._session and not self.halted:
            self.halted = True
            self._session.pause()

    def _join(self):
        lt = _lt()
        if self._session is None:
            device = self.device
            self._session = lt.session(
                {
                    "listen_interfaces": f"{device}:6881",
                    "outgoing_interfaces": device,
                    "enable_upnp": False,  # both talk past the tunnel
                    "enable_natpmp": False,
                    "enable_lsd": False,
                    "enable_dht": True,
                    "dht_bootstrap_nodes": "dht.libtorrent.org:25401,"
                    "router.bittorrent.com:6881,dht.transmissionbt.com:6881",
                    "announce_to_all_tiers": True,
                    "announce_to_all_trackers": True,
                    "stop_tracker_timeout": 1,
                    "alert_mask": 0,
                    **FAST,
                    **self.settings,
                }
            )
            if not self.allow_local:
                blocked = lt.ip_filter()
                for first, last in LOCAL:
                    blocked.add_rule(first, last, 1)
                self._session.set_ip_filter(blocked)
            self.halted = False
        elif self.halted:
            raise Halted("Underpass disconnected.")
        self._users += 1
        return self._session

    def _leave(self) -> None:
        self._users -= 1
        if self._users:
            return
        session, self._session, self.halted = self._session, None, False
        session.pause()
        closing = [session]
        del session
        # letting go of a session waits for it to end: not on the event loop
        threading.Thread(target=closing.clear, daemon=True).start()

    def _check(self, handle) -> object:
        if self.halted:
            raise Halted("Underpass disconnected.")
        status = handle.status()
        if status.errc.value():
            raise TorrentError(f"The torrent stopped: {status.errc.message()}")
        return status

    async def metadata(self, magnet: str) -> Info:
        """Ask the swarm what a magnet link holds, downloading none of it. Kept in the store."""
        lt = _lt()
        wanted = read_magnet(magnet)
        if data := self.store.load(wanted.key):
            return read_torrent(data)
        session = self._join()
        folder = self.store.folder / f"{wanted.key}.metadata"
        handle = None
        try:
            params = lt.parse_magnet_uri(wanted.magnet)
            folder.mkdir(mode=0o700, parents=True, exist_ok=True)
            params.save_path = str(folder)
            params.flags &= ~(lt.torrent_flags.auto_managed | lt.torrent_flags.paused)
            # a little may arrive before this returns; it goes with the folder
            handle = session.add_torrent(params)
            while not self._check(handle).has_metadata:  # noqa: ASYNC110 - libtorrent
                await asyncio.sleep(POLL)
            data = b"d4:info" + bytes(handle.torrent_file().info_section()) + b"e"
            info = read_torrent(data)
            self.store.save(info.key, data)
            return info
        finally:
            if handle is not None:
                session.remove_torrent(handle)
            session = None  # `_leave` lets go of it, away from this thread
            self._leave()
            shutil.rmtree(folder, ignore_errors=True)

    async def look(self, data: bytes, magnet: str, report) -> None:
        """Say who has a torrent, keeping none of it, until cancelled."""
        lt = _lt()
        info = read_torrent(data)
        if info.key in self._downloading:
            return
        session = self._join()
        folder = self.store.folder / f"{info.key}.look"
        handle = None
        try:
            # the link as it was given keeps its trackers and peers; the kept file doesn't
            params = lt.parse_magnet_uri(magnet or info.magnet)
            params.ti = _load(data)
            folder.mkdir(mode=0o700, parents=True, exist_ok=True)
            params.save_path = str(folder)
            params.flags &= ~(lt.torrent_flags.auto_managed | lt.torrent_flags.paused)
            # A peer that wants nothing is dropped by the others, so this one wants it, but
            # slowly (room for the greetings), into a folder that is deleted.
            params.download_limit = 4096
            handle = session.add_torrent(params)
            while info.key not in self._downloading:
                report(_swarm(self._check(handle)))
                await asyncio.sleep(POLL)
        finally:
            # a download that began meanwhile holds the same handle: leave it alone
            if handle is not None and info.key not in self._downloading:
                session.remove_torrent(handle)
            session = handle = None
            self._leave()
            shutil.rmtree(folder, ignore_errors=True)

    async def download(
        self, db, job, client, *, retries, backoff, interval, report, limiters=()
    ) -> None:
        """Run a queue job until the chosen files are complete and in place."""
        lt = _lt()
        wanted = read_magnet(job.url)
        session = self._join()
        handle = None
        try:
            self._downloading.add(wanted.key)
            self.swarms[job.id] = Swarm()
            if self.store.load(wanted.key) is None:  # a magnet link added without its files
                await self.metadata(job.url)
            data = self.store.load(wanted.key)
            params = lt.parse_magnet_uri(wanted.magnet)
            params.ti = _load(data)
            final = job.path or self._reserve(db, job, read_torrent(data).name)
            part_path(final).mkdir(parents=True, exist_ok=True)
            params.save_path = str(part_path(final))
            params.flags &= ~(lt.torrent_flags.auto_managed | lt.torrent_flags.paused)
            params.file_priorities = _priorities(lt, params.ti, chosen_files(job.files))
            handle = session.add_torrent(params)
            saved = float("-inf")
            loop = asyncio.get_running_loop()
            while True:
                status = self._check(handle)
                done, size = status.total_wanted_done, status.total_wanted
                checking = status.state in (
                    lt.torrent_status.checking_files,
                    lt.torrent_status.checking_resume_data,
                )
                rates = [bucket.rate for bucket in limiters if bucket.rate]
                handle.set_download_limit(min(rates, default=0))
                self.swarms[job.id] = _swarm(status)
                report(done, size, float(status.download_payload_rate))
                if loop.time() - saved >= interval:
                    saved = loop.time()
                    db.update(job.id, size=size, downloaded=done)
                if status.is_finished and not checking and done >= size:
                    break
                await asyncio.sleep(POLL)
            session.remove_torrent(handle)  # no seeding
            handle = None
        finally:
            if handle is not None:
                session.remove_torrent(handle)
            session = handle = None  # `_leave` lets go of them, away from this thread
            self.swarms.pop(job.id, None)
            self._downloading.discard(wanted.key)
            self._leave()
        db.update(job.id, size=size, downloaded=size)
        _move_out(part_path(final), final, _load(data))

    def _reserve(self, db, job, name: str) -> Path:
        folder = job.dest if job.dest.endswith(os.sep) else os.path.dirname(job.dest)
        os.makedirs(folder, exist_ok=True)
        name = safe_name(name) or f"Torrent {job.id}"
        final = unique_path(Path(folder) / name, db.claimed_paths(job.id))
        part_path(final).mkdir(parents=True, exist_ok=True)
        db.update(job.id, path=final)
        return final


def _swarm(status) -> Swarm:
    known = max(status.num_complete, status.list_seeds, status.num_seeds)
    return Swarm(status.num_seeds, status.num_peers, known)


def chosen_files(text: str | None) -> set[int] | None:
    """The file numbers a job was added with; None means all of them."""
    return None if text is None else {int(i) for i in text.split(",") if i}


def _priorities(lt, ti, chosen: set[int] | None) -> list[int]:
    storage = ti.layout()
    return [
        0 if _skipped(lt, storage, i) or (chosen is not None and i not in chosen) else 4
        for i in range(storage.num_files())
    ]


def _move_out(staging: Path, final: Path, ti) -> None:
    """Put the finished content under its final name and drop what was only scaffolding."""
    top = PurePosixPath(ti.layout().file_path(0)).parts[0]
    source = staging / top
    try:
        if os.path.lexists(final) and not os.path.lexists(source):  # moved, then a crash
            pass
        elif os.path.lexists(final):
            raise TorrentError(f"{final.name} appeared while downloading; nothing was replaced.")
        else:
            os.rename(source, final)
    except OSError as error:
        raise TorrentError(describe(error, str(final.parent))) from error
    shutil.rmtree(staging, ignore_errors=True)


def delete_files(path: Path, data: bytes | None) -> None:
    """Delete what a finished torrent saved, and nothing the user put beside it."""
    if path.is_file() or path.is_symlink():
        path.unlink(missing_ok=True)
        return
    if data is None or not path.is_dir():
        return
    folders = set()
    for _, name, _ in read_torrent(data).files:
        parts = PurePosixPath(name).parts[1:]
        if not parts or ".." in parts:
            continue
        target = path.joinpath(*parts)
        target.unlink(missing_ok=True)
        folders.update(target.parents)
    inside = [f for f in folders if f == path or path in f.parents]
    for folder in sorted(inside, key=lambda f: len(f.parts), reverse=True):
        try:
            folder.rmdir()
        except OSError:  # not empty: something of the user's is in it
            pass
