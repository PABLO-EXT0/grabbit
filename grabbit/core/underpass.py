"""Whether Underpass is connected, so that torrents only ever run through it.

Underpass's Linux helper answers `status` on a socket only its own user may open. Torrents
are tied to the tunnel's network interface as well (see `torrent.py`), so a tunnel that drops
between two looks still leaks nothing.
"""

import asyncio
import json
import socket
import time

from .osutil import WINDOWS

SOCKET = "/run/underpass/helper.sock"
DEVICE = "underpass0"
FRESH = 1.0  # seconds an answer is used before asking again


class Underpass:
    def __init__(self, path: str = SOCKET, device: str = DEVICE):
        self.path, self.device = path, device
        self._on = False
        self._asked = float("-inf")

    @property
    def connected(self) -> bool:
        """The helper last said "on", and the tunnel's interface is there right now."""
        return self._on and _exists(self.device)

    async def refresh(self) -> None:
        if time.monotonic() - self._asked < FRESH:
            return
        self._asked = time.monotonic()
        self._on = await asyncio.to_thread(self._ask)

    def _ask(self) -> bool:
        if WINDOWS:  # Underpass is not there yet
            return False
        try:
            with socket.socket(socket.AF_UNIX) as sock:
                sock.settimeout(2)
                sock.connect(self.path)
                sock.sendall(b'{"op":"status"}\n')
                with sock.makefile("rb") as stream:
                    reply = json.loads(stream.readline(65536))
            return reply.get("state") == "on"
        except (OSError, ValueError, AttributeError):
            return False


def _exists(device: str) -> bool:
    try:
        socket.if_nametoindex(device)
    except OSError:
        return False
    return True
