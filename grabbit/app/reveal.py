"""Open the folder a file is in, with the file selected, in the desktop's file manager."""

import os
import subprocess
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QUrl

from grabbit.core.osutil import WINDOWS

SERVICE = "org.freedesktop.FileManager1"  # Files, Dolphin, Nemo, Thunar, Caja and others
OBJECT = "/org/freedesktop/FileManager1"


def select_file(path: Path, failed: Callable[[], None]) -> None:
    """Show `path` selected in its folder. `failed` is called if nothing here can do that."""
    if WINDOWS:
        try:  # one string: Explorer wants the quotes after the comma, not around the switch
            subprocess.Popen(f'explorer /select,"{os.path.normpath(path)}"')
        except OSError:
            failed()
        return
    try:
        from PySide6.QtDBus import QDBusConnection, QDBusMessage, QDBusPendingCallWatcher
    except ImportError:
        failed()
        return
    bus = QDBusConnection.sessionBus()
    if not bus.isConnected():
        failed()
        return
    call = QDBusMessage.createMethodCall(SERVICE, OBJECT, SERVICE, "ShowItems")
    uri = QUrl.fromLocalFile(str(path)).toString(QUrl.ComponentFormattingOption.FullyEncoded)
    call.setArguments([[uri], ""])
    watcher = QDBusPendingCallWatcher(bus.asyncCall(call))
    _waiting.add(watcher)

    def answered(*_) -> None:
        _waiting.discard(watcher)
        if watcher.isError():
            failed()

    watcher.finished.connect(answered)


_waiting: set = set()  # held until the file manager answers
