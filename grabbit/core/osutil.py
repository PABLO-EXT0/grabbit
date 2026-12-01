"""Everything OS-specific in the core lives here (Linux/POSIX today)."""

import fcntl
import os
import shutil
import signal
import subprocess
from contextlib import suppress
from html import escape
from pathlib import Path
from typing import IO


def data_dir() -> Path:
    if home := os.environ.get("GRABBIT_HOME"):
        return Path(home)
    base = os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share"
    return Path(base) / "grabbit"


def try_lock(path: Path) -> IO | None:
    """Exclusive lock, released by close() or by the process dying. None if already held."""
    path.parent.mkdir(parents=True, exist_ok=True)
    handle = open(path, "ab")
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        handle.close()
        return None
    return handle


def pwrite_all(fd: int, data: bytes, offset: int) -> None:
    view = memoryview(data)
    while view:
        written = os.pwrite(fd, view, offset)
        view, offset = view[written:], offset + written


def kill_group(pid: int) -> None:
    """Kill a process started in its own session, together with its children."""
    with suppress(ProcessLookupError):
        os.killpg(pid, signal.SIGKILL)


def notify(title: str, body: str) -> None:
    """A desktop notification through notify-send, where that is installed."""
    if program := shutil.which("notify-send"):
        # Notification servers read markup in the body, and file names come from servers.
        command = [program, "--app-name=Grabbit", "--", title, escape(body, quote=False)]
        with suppress(OSError):
            subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


sync_data = getattr(os, "fdatasync", os.fsync)  # macOS has no fdatasync
