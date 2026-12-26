import os
import time

import libtorrent as lt

os.makedirs("data/Test show", exist_ok=True)
for name, size in {"episode 1.mp4": 30 << 20, "episode 2.mp4": 20 << 20, "notes.txt": 2000}.items():
    with open(f"data/Test show/{name}", "wb") as out:
        out.write(os.urandom(size))
files = lt.file_storage()
lt.add_files(files, "data/Test show")
torrent = lt.create_torrent(files)
lt.set_piece_hashes(torrent, "data")
info = lt.torrent_info(lt.bdecode(lt.bencode(torrent.generate())))
session = lt.session({
    "listen_interfaces": "203.0.113.5:6881", "enable_dht": False, "enable_lsd": False,
    "enable_upnp": False, "enable_natpmp": False, "upload_rate_limit": 150 * 1024,
    "allow_multiple_connections_per_ip": True,
})
params = lt.add_torrent_params()
params.ti, params.save_path = info, "data"
handle = session.add_torrent(params)
with open("magnet.txt", "w") as out:
    out.write(f"magnet:?xt=urn:btih:{info.info_hash()}&dn=Test+show&x.pe=203.0.113.5:6881")
while True:
    status = handle.status()
    print(f"{time.time():.0f} sent={status.total_payload_upload} peers={len(handle.get_peer_info())}", flush=True)
    time.sleep(2)
