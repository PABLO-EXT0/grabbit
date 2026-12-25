"""Everything OS-specific in the core lives here (Linux/POSIX and Windows)."""

import os
import re
import shutil
import signal
import subprocess
import sys
import time
from contextlib import suppress
from html import escape
from pathlib import Path
from typing import IO

if sys.platform == "win32":
    import msvcrt
else:
    import fcntl

WINDOWS = sys.platform == "win32"
BINARY = getattr(os, "O_BINARY", 0)  # without it Windows rewrites newlines in os.write
if WINDOWS:  # a program planted in the current folder must not be taken for ffmpeg or yt-dlp
    os.environ["NoDefaultCurrentDirectoryInExePath"] = "1"
_DEVICES = re.compile(
    r"(?i)(con|prn|aux|nul|conin\$|conout\$|(com|lpt)[0-9\u00b9\u00b2\u00b3]) *(\..*)?"
)


def windows_root(env=os.environ) -> Path:
    """%LOCALAPPDATA%\\Grabbit: the program, the extension and `data` live below it."""
    return Path(env.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / "Grabbit"


if WINDOWS:  # yt-dlp looks for Deno on PATH; last, so that the user's own programs come first
    os.environ["PATH"] = os.pathsep.join(
        filter(None, (os.environ.get("PATH"), str(windows_root() / "tools")))
    )


def data_dir() -> Path:
    if home := os.environ.get("GRABBIT_HOME"):
        return Path(home)
    if WINDOWS:
        return windows_root() / "data"
    base = os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share"
    return Path(base) / "grabbit"


BELOW_NORMAL = 0x00004000  # BELOW_NORMAL_PRIORITY_CLASS
MARKER_LIFE = 600.0  # seconds; a helper that died must not block Grabbit for good


def update_marker() -> Path:
    return data_dir() / "updating"


def updating() -> bool:
    """True while grabbit.core.update's helper is replacing the program."""
    try:
        return time.time() - update_marker().stat().st_mtime < MARKER_LIFE
    except OSError:
        return False


def try_lock(path: Path) -> IO | None:
    """Exclusive lock, released by close() or by the process dying. None if already held."""
    path.parent.mkdir(parents=True, exist_ok=True)
    handle = open(path, "ab")
    try:
        if WINDOWS:
            handle.seek(0)  # msvcrt locks from the current position
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:  # BlockingIOError on POSIX, PermissionError on Windows
        handle.close()
        return None
    return handle


def pwrite_all(fd: int, data: bytes, offset: int) -> None:
    view = memoryview(data)
    while view:
        if WINDOWS:  # no pwrite; fine because every write runs on the one event-loop thread
            os.lseek(fd, offset, os.SEEK_SET)
            written = os.write(fd, view)
        else:
            written = os.pwrite(fd, view, offset)
        view, offset = view[written:], offset + written


def portable_name(name: str) -> str:
    """A file name the platform accepts; on Windows `:` would even mean a hidden stream."""
    if not WINDOWS:
        return name
    name = re.sub(r'[<>:"|?*]', "_", name).rstrip(". ")
    return "_" + name if _DEVICES.fullmatch(name) else name


def replace(source: Path, target: Path) -> None:
    """os.replace that waits out the virus scanner holding a new file open on Windows."""
    for delay in (0.1, 0.3, 0.6, 1.0):
        try:
            return os.replace(source, target)
        except PermissionError:
            if not WINDOWS:
                raise
            time.sleep(delay)
    os.replace(source, target)


def quiet() -> dict:
    """Popen arguments that keep a console program from opening a window on Windows."""
    return {"creationflags": subprocess.CREATE_NO_WINDOW} if WINDOWS else {}


def low_priority() -> dict:
    """Popen arguments that start a CPU-hungry child below normal priority (Windows)."""
    return {"creationflags": subprocess.CREATE_NO_WINDOW | BELOW_NORMAL} if WINDOWS else {}


def lower_priority(pid: int) -> None:
    """Nice a freshly spawned child (POSIX; Windows uses `low_priority()` at spawn)."""
    if not WINDOWS:
        with suppress(OSError, AttributeError):
            os.setpriority(os.PRIO_PROCESS, pid, 15)


def own_session() -> dict:
    """Popen arguments giving a child its own group, so `kill_group` takes its children too."""
    if WINDOWS:  # a hidden console, which the child's own children inherit
        return {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW}
    return {"start_new_session": True}


def start_detached(command: list[str], **popen) -> subprocess.Popen:
    """Start a program that outlives us and never writes to our pipes."""
    options = dict.fromkeys(("stdin", "stdout", "stderr"), subprocess.DEVNULL) | popen
    if WINDOWS:  # browsers keep the native host in a job and kill all of it afterwards
        flags = own_session()["creationflags"] | subprocess.CREATE_BREAKAWAY_FROM_JOB
        with suppress(PermissionError):  # a job that does not allow leaving it
            return subprocess.Popen(command, creationflags=flags, **options)
    return subprocess.Popen(command, **own_session(), **options)


def find_tool(name: str) -> str | None:
    """A program on PATH, or one beside Grabbit or in %LOCALAPPDATA%\\Grabbit\\tools."""
    if found := shutil.which(name):
        return found
    # beside this program: the app's own folder when packaged, else the environment's bin folder,
    # where the yt-dlp dependency puts its program
    folders = [Path(sys.executable).parent]
    if WINDOWS:
        folders.append(windows_root() / "tools")  # survives upgrades
    file = f"{name}.exe" if WINDOWS else name
    return next((str(f / file) for f in folders if (f / file).is_file()), None)


def kill_group(pid: int) -> None:
    """Kill a process started in its own session, together with its children."""
    if WINDOWS:  # /T takes the children along
        command = ["taskkill", "/F", "/T", "/PID", str(pid)]
        with suppress(OSError):
            subprocess.run(command, capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)
        return
    with suppress(ProcessLookupError):
        os.killpg(pid, signal.SIGKILL)


def notify(title: str, body: str, icon: str = "") -> None:
    """A desktop notification through notify-send, where that is installed."""
    if program := shutil.which("notify-send"):
        # Notification servers read markup in the body, and file names come from servers.
        picture = [f"--icon={icon}"] if icon else []  # else the desktop may show one it kept
        command = [program, "--app-name=Grabbit", *picture, "--", title, escape(body, quote=False)]
        with suppress(OSError):
            subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


sync_data = getattr(os, "fdatasync", os.fsync)  # macOS has no fdatasync
