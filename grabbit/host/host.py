#!/usr/bin/env python3
"""Native messaging host: passes the browser extension's requests on to the running app.

stdin/stdout carry 4-byte length-prefixed JSON, so nothing else may be printed.
"""

import hmac
import json
import os
import secrets
import socket
import struct
import subprocess
import sys
import time
from pathlib import Path
from typing import BinaryIO

from grabbit.core.osutil import WINDOWS, data_dir, start_detached, updating

MAX_MESSAGE = 1 << 20
START_TIMEOUT = 20.0
REPLY_TIMEOUT = 30.0
HANDSHAKE_TIMEOUT = 5.0
USE_TCP = WINDOWS  # Python has no unix sockets there
NOT_RUNNING = (FileNotFoundError, ConnectionRefusedError)


def socket_path() -> Path:
    """Where the app listens: one JSON line in, one JSON line out.

    With USE_TCP the file holds the app's port on 127.0.0.1 and a secret instead of
    being a socket; both ends prove they know the secret before anything else is said.
    """
    return Path(os.environ.get("XDG_RUNTIME_DIR") or data_dir()) / "grabbit.sock"


def request(message: object) -> dict:
    """Ask the running app. Raises one of NOT_RUNNING if there is none."""
    with _connect() as sock:
        sock.settimeout(REPLY_TIMEOUT)
        sock.sendall(json.dumps(message).encode() + b"\n")
        with sock.makefile("rb") as stream:
            reply = json.loads(stream.readline(MAX_MESSAGE))
    if not isinstance(reply, dict):
        raise ValueError("unexpected reply")
    return reply


def proof(token: str, side: str, client: str, server: str) -> str:
    return hmac.new(token.encode(), f"{side}:{client}:{server}".encode(), "sha256").hexdigest()


def _connect() -> socket.socket:
    if USE_TCP:
        return _connect_tcp()
    sock = socket.socket(socket.AF_UNIX)
    try:
        sock.settimeout(REPLY_TIMEOUT)
        sock.connect(str(socket_path()))
    except BaseException:
        sock.close()
        raise
    return sock


def _connect_tcp() -> socket.socket:
    """Anyone may take over a port the app left behind, so it has to prove itself first."""
    sock = None
    try:
        endpoint = json.loads(socket_path().read_text(encoding="utf-8"))
        token = str(endpoint["token"])
        sock = socket.create_connection(("127.0.0.1", int(endpoint["port"])), HANDSHAKE_TIMEOUT)
        nonce = secrets.token_hex(16)
        sock.sendall(json.dumps({"nonce": nonce}).encode() + b"\n")
        with sock.makefile("rb") as stream:
            hello = json.loads(stream.readline(1024))
        theirs = str(hello["nonce"])
        if not hmac.compare_digest(str(hello["proof"]), proof(token, "server", nonce, theirs)):
            raise ValueError("not Grabbit")
        mine = {"proof": proof(token, "client", nonce, theirs)}
        sock.sendall(json.dumps(mine).encode() + b"\n")
    except (OSError, ValueError, KeyError, TypeError) as error:
        if sock:
            sock.close()
        # nothing of the request has been sent, so this is as good as no app
        raise ConnectionRefusedError(f"Grabbit is not listening: {error}") from error
    return sock


def start_app() -> subprocess.Popen:
    if not getattr(sys, "frozen", False):
        command = [sys.executable, "-m", "grabbit.app"]
    elif WINDOWS:  # the host is a console program of its own beside the app
        command = [str(Path(sys.executable).with_name("Grabbit.exe"))]
    else:  # in a packaged build the executable is the app itself
        command = [sys.executable]
    return start_detached([*command, "--background"])


def forward(message: dict) -> dict:
    """`request`, starting the app first if it is not running."""
    try:
        try:
            return request(message)
        except NOT_RUNNING:
            if updating():  # starting the old program would stop the install
                return _error("Grabbit is updating. Try again in a moment.")
            app = start_app()
        deadline = time.monotonic() + START_TIMEOUT
        while True:
            time.sleep(0.2)
            try:
                return request(message)
            except NOT_RUNNING:
                # exit code 0 means another instance was already starting: keep waiting for it
                if app.poll() not in (None, 0) or time.monotonic() > deadline:
                    log = data_dir() / "logs" / "grabbit.log"
                    return _error(f"Grabbit did not start. See {log} for the reason.")
    # Never resend after connecting: the download may already be queued.
    except (OSError, ValueError) as error:
        return _error(f"No answer from Grabbit: {error}")


def extension_manifest() -> Path | None:
    """The manifest in the folder the installer filled, which Chrome loads from."""
    if not getattr(sys, "frozen", False):
        return None
    # <root>/app/<program> beside <root>/extension, on Windows <root>/chrome-extension
    folder = "chrome-extension" if WINDOWS else "extension"
    return Path(sys.executable).parent.parent / folder / "manifest.json"


def extension_version() -> str | None:
    try:
        version = json.loads(extension_manifest().read_text(encoding="utf-8"))["version"]
    except (AttributeError, OSError, ValueError, KeyError, TypeError):
        return None
    return version if isinstance(version, str) else None


def _error(text: str) -> dict:
    return {"ok": False, "error": text}


def _handle(body: bytes) -> dict:
    try:
        message = json.loads(body)
    except (ValueError, RecursionError):
        return _error("The message is not valid JSON.")
    kind = message.get("type") if isinstance(message, dict) else None
    if kind == "ping":
        return {"ok": True}
    if kind == "version":
        return {"ok": True, "extension": extension_version()}
    if kind == "torrent":  # never a path: a browser may not make the app read a file
        return forward({k: message[k] for k in ("type", "magnet", "data") if k in message})
    if kind in ("add", "add_many", "playlist", "prioritize_site") or (
        # the extension's once-a-minute look says start=false: it must not open a closed app
        kind == "links_wanted" and message.get("peek") and message.get("start") is not False
    ):
        return forward(message)
    if kind in (
        "status",
        "links_wanted",
        "link",
        "link_failed",
        "queue_status",
        "abandon",
        "qualities",  # the app asked for these, so it is running
        "picked",
    ):  # a poll: never worth starting the app for
        try:
            return request(message)
        except NOT_RUNNING:
            return _error("Grabbit is not running.")
        except (OSError, ValueError) as error:
            return _error(f"No answer from Grabbit: {error}")
    return _error("Unknown request.")


def serve(stdin: BinaryIO, stdout: BinaryIO, args: list[str], allowed: str | None) -> None:
    """Answer messages until stdin closes.

    A browser passes who is calling in `args`; `allowed` is the install script's list.
    Neither being there means a person running this by hand.
    """
    trusted = (not args and allowed is None) or bool(set(args) & set((allowed or "").split()))

    def reply(message: dict) -> None:
        body = json.dumps(message).encode()
        stdout.write(struct.pack("=I", len(body)) + body)
        stdout.flush()

    while len(header := stdin.read(4)) == 4:
        size = struct.unpack("=I", header)[0]
        if size > MAX_MESSAGE:
            reply(_error("The message is too large."))
            return
        body = stdin.read(size)
        if len(body) < size:
            return
        reply(_handle(body) if trusted else _error("This extension is not allowed to use Grabbit."))


def allowed_origins() -> str | None:
    """Set by the Linux wrapper script; on Windows, a file the installer puts beside the host."""
    allowed = os.environ.get("GRABBIT_ALLOWED_ORIGINS")
    if allowed is None and getattr(sys, "frozen", False):
        file = Path(sys.executable).with_name("allowed-origins.txt")
        if file.is_file():
            return file.read_text(encoding="utf-8-sig")
    return allowed


def main(args: list[str]) -> None:
    serve(sys.stdin.buffer, sys.stdout.buffer, args, allowed_origins())


if __name__ == "__main__":
    main(sys.argv[1:])
