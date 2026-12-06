"""Desktop app: python -m grabbit.app [--background | --version]"""

import asyncio
import logging
import signal
import sys
from contextlib import suppress
from html import escape

import qasync
from PySide6.QtGui import QColor, QIcon, QPalette
from PySide6.QtNetwork import QNetworkInformation
from PySide6.QtWidgets import QApplication, QSystemTrayIcon

from grabbit import __version__
from grabbit.core import update
from grabbit.core.api import Manager
from grabbit.core.logs import setup_logging
from grabbit.core.osutil import data_dir, notify
from grabbit.host.host import request

from . import ipc_server
from .service import AppService, Settings
from .theme import STYLESHEET
from .tray import ICON, Tray
from .updates import Updater
from .window import MainWindow

log = logging.getLogger("grabbit.app")


def dark_theme(app: QApplication) -> None:
    app.setStyle("Fusion")
    palette = QPalette()
    Role = QPalette.ColorRole
    for role, color in {
        Role.Window: "#131210",
        Role.WindowText: "#f1ebdf",
        Role.Base: "#0e0d0b",
        Role.AlternateBase: "#131210",
        Role.Text: "#f1ebdf",
        Role.PlaceholderText: "#aaa398",
        Role.Button: "#1c1b18",
        Role.ButtonText: "#f1ebdf",
        Role.ToolTipBase: "#1c1b18",
        Role.ToolTipText: "#f1ebdf",
        Role.Highlight: "#cda866",
        Role.HighlightedText: "#1c1506",
        Role.Link: "#cda866",
    }.items():
        palette.setColor(role, QColor(color))
    for role in (Role.WindowText, Role.Text, Role.ButtonText):
        palette.setColor(QPalette.ColorGroup.Disabled, role, QColor("#6f6a61"))
    app.setPalette(palette)
    app.setStyleSheet(STYLESHEET)


async def run(
    manager: Manager, settings: Settings, stop: asyncio.Event, *, background: bool = False
) -> None:
    """Show the window and download until it is closed or `stop` is set.

    Only one instance runs: a second one asks the first to show itself (unless it was
    started in the background) and returns. With a system tray, closing the window only
    hides it and `background` starts hidden; without one, `background` starts minimized.
    """
    lock = ipc_server.claim()
    if lock is None:
        if not background:
            with suppress(OSError, ValueError):  # the other one is just starting or quitting
                await asyncio.to_thread(request, {"type": "show"})
        return
    # Qt must not quit by itself: running jobs have to be put back in the queue first.
    QApplication.setQuitOnLastWindowClosed(False)
    service = AppService(manager, settings)
    window = MainWindow(service)
    window.closed.connect(stop.set)

    def show() -> None:
        window.showNormal()
        window.raise_()
        window.activateWindow()

    def playlist(url: str) -> None:
        show()
        window.open_playlist(url)

    tray = Tray(window, show) if QSystemTrayIcon.isSystemTrayAvailable() else None
    if tray:
        tray.icon.messageClicked.connect(window.open_notified)
    if QNetworkInformation.loadDefaultBackend():
        window.network = QNetworkInformation.instance()
        window.apply_metered()  # before the queue starts anything

    def tell(title: str, text: str) -> None:
        if tray and QSystemTrayIcon.supportsMessages():
            tray.icon.showMessage(title, escape(text, quote=False), tray.icon.icon())
        else:
            notify(title, text)

    window.notify.connect(tell)
    updater = Updater(window, service, update.installed())
    if tray:
        tray.menu.insertAction(tray.menu.actions()[1], updater.action)
    # Logging out must not be blocked by a window that only wants to hide.
    app = QApplication.instance()
    app.commitDataRequest.connect(window.allow_close)
    with lock:
        async with manager, ipc_server.serve(service, show, playlist):
            await service.forget_hidden()
            if not background:
                window.show()
            elif tray is None:
                window.showMinimized()
            watcher = asyncio.create_task(window.watch())
            checking = asyncio.create_task(updater.watch())
            try:
                await stop.wait()
            finally:
                watcher.cancel()
                checking.cancel()
                await asyncio.wait([watcher, checking, *updater.cancel()])
                app.commitDataRequest.disconnect(window.allow_close)
                window.quit()
                await window.close_playlists()
                if tray:
                    tray.icon.hide()


def _log_to_file() -> None:
    if sys.stderr:  # a windowed Windows program has none
        logging.basicConfig(level=logging.INFO)  # to the terminal too
    try:
        setup_logging(data_dir() / "logs" / "grabbit.log")
    except OSError:  # a full or read-only disk must not keep the app from starting
        log.warning("cannot write the log file", exc_info=True)
    sys.excepthook = lambda *error: log.critical("unhandled error", exc_info=error)
    log.info("Grabbit starting")


def main() -> int:
    if "--version" in sys.argv[1:]:  # the updater asks a new build this before installing it
        if sys.stdout:  # a windowed Windows program has none; exiting with 0 answers too
            print(__version__)
        return 0
    app = QApplication(sys.argv)
    app.setApplicationName("Grabbit")
    app.setDesktopFileName("grabbit")
    app.setWindowIcon(QIcon(str(ICON)))
    _log_to_file()
    dark_theme(app)
    loop = qasync.QEventLoop(app)
    asyncio.set_event_loop(loop)
    with loop:
        stop = asyncio.Event()
        with suppress(NotImplementedError):  # not available on Windows
            for signum in (signal.SIGINT, signal.SIGTERM):
                loop.add_signal_handler(signum, stop.set)
        settings = Settings(data_dir() / "gui.ini")
        background = "--background" in sys.argv[1:]
        loop.run_until_complete(run(Manager(), settings, stop, background=background))
    return 0


if __name__ == "__main__":
    sys.exit(main())
