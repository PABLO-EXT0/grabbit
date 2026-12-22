"""Make a child process, and what it starts, die with Grabbit, even when Grabbit is killed.

Linux and other POSIX: a small shell holds a pipe whose only writer is Grabbit. When Grabbit
goes, however it goes, the pipe closes and the shell kills the child's process group (the child
must have its own, see `osutil.own_session`). Windows: the child is put in a Job Object that
kills its members when its last handle, which only Grabbit holds, is closed.
"""

import logging
import subprocess
from collections.abc import Callable
from contextlib import suppress

from ..osutil import WINDOWS

log = logging.getLogger(__name__)

_WATCH = 'read -r line || kill -s KILL -- "-$1"'
_KILL_ON_JOB_CLOSE = 0x2000
_EXTENDED_LIMITS = 9  # JobObjectExtendedLimitInformation
_SET_QUOTA_AND_TERMINATE = 0x0100 | 0x0001


def tie(pid: int) -> Callable[[], None]:
    """Tie the process `pid` to this one. Call the result once it has ended.

    Best effort: where it cannot be done, the download still runs."""
    try:
        return _tie_windows(pid) if WINDOWS else _tie_posix(pid)
    except OSError as error:
        log.warning("could not tie process %s to Grabbit: %r", pid, error)
        return lambda: None


def _tie_posix(pid: int) -> Callable[[], None]:
    watcher = subprocess.Popen(
        ["/bin/sh", "-c", _WATCH, "sh", str(pid)],
        stdin=subprocess.PIPE,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,  # a Ctrl-C meant for Grabbit must not end the watch first
    )

    def untie() -> None:
        watcher.kill()  # before the pipe closes, or it would take that for Grabbit's death
        watcher.wait()
        with suppress(OSError):
            watcher.stdin.close()

    return untie


def _tie_windows(pid: int) -> Callable[[], None]:
    import ctypes
    from ctypes import wintypes

    class Basic(ctypes.Structure):
        _fields_ = [
            ("PerProcessUserTimeLimit", ctypes.c_int64),
            ("PerJobUserTimeLimit", ctypes.c_int64),
            ("LimitFlags", wintypes.DWORD),
            ("MinimumWorkingSetSize", ctypes.c_size_t),
            ("MaximumWorkingSetSize", ctypes.c_size_t),
            ("ActiveProcessLimit", wintypes.DWORD),
            ("Affinity", ctypes.c_size_t),
            ("PriorityClass", wintypes.DWORD),
            ("SchedulingClass", wintypes.DWORD),
        ]

    class Extended(ctypes.Structure):
        _fields_ = [
            ("BasicLimitInformation", Basic),
            ("IoInfo", ctypes.c_uint64 * 6),
            ("ProcessMemoryLimit", ctypes.c_size_t),
            ("JobMemoryLimit", ctypes.c_size_t),
            ("PeakProcessMemoryUsed", ctypes.c_size_t),
            ("PeakJobMemoryUsed", ctypes.c_size_t),
        ]

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateJobObjectW.restype = wintypes.HANDLE
    kernel.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
    kernel.SetInformationJobObject.argtypes = [
        wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD,
    ]  # fmt: skip
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]

    job = kernel.CreateJobObjectW(None, None)  # not inheritable
    if not job:
        raise ctypes.WinError(ctypes.get_last_error())
    process = None
    try:
        limits = Extended()
        limits.BasicLimitInformation.LimitFlags = _KILL_ON_JOB_CLOSE
        process = kernel.OpenProcess(_SET_QUOTA_AND_TERMINATE, False, pid)
        if not (
            process
            and kernel.SetInformationJobObject(
                job, _EXTENDED_LIMITS, ctypes.byref(limits), ctypes.sizeof(limits)
            )
            and kernel.AssignProcessToJobObject(job, process)
        ):
            raise ctypes.WinError(ctypes.get_last_error())
    except OSError:
        kernel.CloseHandle(job)
        raise
    finally:
        if process:
            kernel.CloseHandle(process)
    return lambda: kernel.CloseHandle(job)
