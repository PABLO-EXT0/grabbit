"""Proof that a torrent session bound to Underpass's interface never uses another one.

    sudo .venv/bin/python -I tests/netns_torrent.py

In throwaway network namespaces: a computer with a normal connection (eth0) and a tunnel
(underpass0), and the same "internet" address behind both. A download runs through the tunnel,
the tunnel is deleted half way, and not one packet may then reach the normal side. Needs root,
`ip` and `nft`.
"""

import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

PEER = "203.0.113.10"
PREFIX = f"gt{os.getpid()}"
CLIENT, TUNNEL, NORMAL = (f"{PREFIX}-{n}" for n in ("pc", "vpn", "lan"))


def run(*command: str, data: str | None = None) -> str:
    return subprocess.run(command, input=data, check=True, capture_output=True, text=True).stdout


def inside(space: str, *command: str, data: str | None = None) -> str:
    return run("ip", "netns", "exec", space, *command, data=data)


def network() -> None:
    for space in (CLIENT, TUNNEL, NORMAL):
        run("ip", "netns", "add", space)
        run("ip", "-n", space, "link", "set", "lo", "up")
    for device, far, net in (("eth0", NORMAL, 8), ("underpass0", TUNNEL, 9)):
        run("ip", "link", "add", device, "netns", CLIENT, "type", "veth",
            "peer", "name", "far", "netns", far)  # fmt: skip
        run("ip", "-n", CLIENT, "addr", "add", f"10.{net}.0.1/24", "dev", device)
        run("ip", "-n", CLIENT, "link", "set", device, "up")
        run("ip", "-n", far, "addr", "add", f"10.{net}.0.2/24", "dev", "far")
        run("ip", "-n", far, "link", "set", "far", "up")
        run("ip", "-n", far, "addr", "add", f"{PEER}/32", "dev", "far")
        inside(far, "nft", "-f", "-", data=(
            "table inet t { chain in {\ntype filter hook input priority 0;\n"
            f"ip daddr {PEER} counter\n }}\n }}\n"
        ))  # fmt: skip
    # as Underpass lays it out: the normal default route stays, a table ahead of it wins
    run("ip", "-n", CLIENT, "route", "add", "default", "via", "10.8.0.2")
    run("ip", "-n", CLIENT, "route", "add", "default", "via", "10.9.0.2", "table", "5511")
    run("ip", "-n", CLIENT, "rule", "add", "pref", "8993", "lookup", "main",
        "suppress_prefixlength", "0")  # fmt: skip
    run("ip", "-n", CLIENT, "rule", "add", "pref", "8994", "lookup", "5511")


def packets(space: str) -> int:
    words = inside(space, "nft", "list", "table", "inet", "t").split()
    return int(words[words.index("packets") + 1])


def seed(folder: str) -> None:
    import libtorrent as lt

    session = lt.session(
        {
            "listen_interfaces": f"{PEER}:6881",
            "enable_dht": False,
            "enable_lsd": False,
            "upload_rate_limit": 500_000,
            "ignore_limits_on_local_network": False,
        }
    )
    params = lt.add_torrent_params()
    params.ti = lt.torrent_info(str(Path(folder) / "f.torrent"))
    params.save_path = folder
    params.flags &= ~(lt.torrent_flags.auto_managed | lt.torrent_flags.paused)
    session.add_torrent(params)
    time.sleep(120)


def leech(folder: str, device: str) -> None:
    """The app's own engine, with the settings it really uses; only the peer is named."""
    import libtorrent as lt

    from grabbit.core.torrent import Engine, Store

    engine = Engine(Store(Path(folder) / "store"), device, allow_local=True)
    session = engine._join()
    params = lt.add_torrent_params()
    params.ti = lt.torrent_info(str(Path(folder) / "f.torrent"))
    params.save_path = str(Path(folder) / "out")
    params.flags &= ~(lt.torrent_flags.auto_managed | lt.torrent_flags.paused)
    params.trackers = [f"http://{PEER}:8000/announce", f"udp://{PEER}:8001/announce"]
    handle = session.add_torrent(params)
    handle.connect_peer((PEER, 6881))
    for line in sys.stdin:  # "status", or "again" to make it try everything anew
        if line.strip() == "again":
            handle.connect_peer((PEER, 6881))
            handle.force_reannounce()
            handle.force_dht_announce()
        print(handle.status().total_done, flush=True)


def main() -> None:
    import libtorrent as lt

    with tempfile.TemporaryDirectory() as folder:
        (Path(folder) / "f.bin").write_bytes(os.urandom(8 << 20))
        storage = lt.file_storage()
        lt.add_files(storage, str(Path(folder) / "f.bin"))
        made = lt.create_torrent(storage, 16384)
        lt.set_piece_hashes(made, folder)
        (Path(folder) / "f.torrent").write_bytes(lt.bencode(made.generate()))
        children = []

        def child(space: str, *args: str, **pipes) -> subprocess.Popen:
            command = ["ip", "netns", "exec", space, sys.executable, "-I", "-W", "ignore"]
            children.append(subprocess.Popen([*command, __file__, *args], text=True, **pipes))
            return children[-1]

        try:
            network()
            child(TUNNEL, "seed", folder)
            child(NORMAL, "seed", folder)
            time.sleep(1)
            app = child(CLIENT, "leech", folder, "underpass0",
                        stdin=subprocess.PIPE, stdout=subprocess.PIPE)  # fmt: skip

            def done(word: str = "status") -> int:
                app.stdin.write(word + "\n")
                app.stdin.flush()
                return int(app.stdout.readline())

            end = time.monotonic() + 40
            while done() < 500_000:
                assert time.monotonic() < end, "nothing arrived through the tunnel"
                time.sleep(0.2)
            assert packets(NORMAL) == 0, "traffic on the normal connection while connected"
            assert done() < 8 << 20, "finished before the tunnel could be cut"
            run("ip", "-n", CLIENT, "link", "del", "underpass0")
            time.sleep(1)
            before = done("again")
            time.sleep(6)
            after = done("again")
            assert packets(NORMAL) == 0, f"{packets(NORMAL)} packets leaked"
            assert after == before, "data still arrived without the tunnel"
            print("ok: nothing left outside the tunnel")
        finally:
            for process in children:
                process.kill()
                process.wait()
            for space in (CLIENT, TUNNEL, NORMAL):
                subprocess.run(["ip", "netns", "del", space], capture_output=True)


if __name__ == "__main__":
    if sys.argv[1:2] == ["seed"]:
        seed(sys.argv[2])
    elif sys.argv[1:2] == ["leech"]:
        leech(*sys.argv[2:4])
    else:
        main()
