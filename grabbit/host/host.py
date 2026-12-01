#!/usr/bin/env python3
"""Native messaging host: passes the browser extension's requests on to the running app.

stdin/stdout carry 4-byte length-prefixed JSON, so nothing else may be printed.
"""

import json
import os
import socket
import struct
import subprocess
import sys
import time
from pathlib import Path
from typing import BinaryIO

from grabbit.core.osutil import data_dir

MAX_MESSAGE = 1 << 20
START_TIMEOUT = 20.0
REPLY_TIMEOUT = 30.0
NOT_RUNNING = (FileNotFoundError, ConnectionRefusedError)


def socket_path() -> Path:
    """Where the app listens: one JSON line in, one JSON line out."""
    return Path(os.environ.get("XDG_RUNTIME_DIR") or data_dir()) / "grabbit.sock"


def request(message: object) -> dict:
    """Ask the running app. Raises one of NOT_RUNNING if there is none."""
    with socket.socket(socket.AF_UNIX) as sock:
        sock.settimeout(REPLY_TIMEOUT)
        sock.connect(str(socket_path()))
        sock.sendall(json.dumps(message).encode() + b"\n")
        with sock.makefile("rb") as stream:
            reply = json.loads(stream.readline(MAX_MESSAGE))
    if not isinstance(reply, dict):
        raise ValueError("unexpected reply")
    return reply


def start_app() -> subprocess.Popen:
    # Own session and no inherited pipes: the app must outlive us and never write to the browser.
    # in a packaged build the executable is the app itself
    module = [] if getattr(sys, "frozen", False) else ["-m", "grabbit.app"]
    return subprocess.Popen(
        [sys.executable, *module, "--background"],
        start_new_session=True,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def forward(message: dict) -> dict:
    """`request`, starting the app first if it is not running."""
    try:
        try:
            return request(message)
        except NOT_RUNNING:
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
    if kind == "add":
        return forward(message)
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


def main(args: list[str]) -> None:
    allowed = os.environ.get("GRABBIT_ALLOWED_ORIGINS")
    serve(sys.stdin.buffer, sys.stdout.buffer, args, allowed)


if __name__ == "__main__":
    main(sys.argv[1:])
