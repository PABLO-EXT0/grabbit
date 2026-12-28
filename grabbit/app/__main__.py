"""Desktop app: python -m grabbit.app [--background | --version]"""

import asyncio
import gc
import logging
import os
import signal
import sys
from contextlib import suppress
from html import escape

import qasync
from PySide6.QtCore import QTimer
from PySide6.QtGui import QIcon
from PySide6.QtNetwork import QNetworkInformation
from PySide6.QtWidgets import QApplication, QSystemTrayIcon

from grabbit import __version__
from grabbit.core import update
from grabbit.core.api import Manager
from grabbit.core.logs import setup_logging
from grabbit.core.osutil import WINDOWS, data_dir, notify
from grabbit.core.toolbox import toolbox
from grabbit.core.torrent import TorrentError
from grabbit.host.host import request

from . import ipc_server, opened, theme
from .service import AppService, Settings
from .tray import ICON, Tray, app_icon
from .updates import Updater
from .window import MainWindow, apply_palette

log = logging.getLogger("grabbit.app")
GC_INTERVAL_MS = 30_000


def _start_main_thread_gc(app: QApplication) -> QTimer:
    """Collect cycles on Qt's main thread, avoiding worker-thread Shiboken GC races.

    Shiboken 6.12 can race while it queues Qt wrappers found in worker-thread collection.
    Automatic collection is disabled, but cyclic garbage is reclaimed every 30 seconds.
    """
    gc.disable()
    timer = QTimer(app)
    timer.setInterval(GC_INTERVAL_MS)
    collecting = False

    def collect() -> None:
        nonlocal collecting
        if collecting:
            return  # Qt can process nested events during object finalization.
        collecting = True
        try:
            gc.collect()
        finally:
            collecting = False

    timer.timeout.connect(collect)
    timer.start()
    return timer


def first_theme(app: QApplication) -> None:
    """The first look, before the settings are read; the window follows the saved theme."""
    apply_palette(app, theme.set_mode("auto"))


async def run(
    manager: Manager,
    settings: Settings,
    stop: asyncio.Event,
    *,
    background: bool = False,
    torrents: list[dict] = [],  # noqa: B006 - only read
) -> None:
    """Show the window and download until it is closed or `stop` is set.

    Only one instance runs: a second one asks the first to show itself (unless it was
    started in the background) and returns. With a system tray, closing the window only
    hides it and `background` starts hidden; without one, `background` starts minimized.
    """
    lock = ipc_server.claim()
    if lock is None:
        if torrents:
            for message in torrents:
                with suppress(OSError, ValueError):
                    await asyncio.to_thread(request, message)
        elif not background:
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

    def torrent(source: str | bytes) -> None:
        show()
        window.open_torrent(source)

    tray = Tray(window, show) if QSystemTrayIcon.isSystemTrayAvailable() else None
    if tray:
        tray.icon.messageClicked.connect(window.open_notified)
    if QNetworkInformation.loadDefaultBackend():
        window.network = QNetworkInformation.instance()
        window.apply_metered()  # before the queue starts anything

    def tell(title: str, text: str) -> None:
        if tray and QSystemTrayIcon.supportsMessages():
            # the full drawing from its file: the desktop may have kept an older icon by name
            tray.icon.showMessage(title, escape(text, quote=False), QIcon(str(ICON)))
        else:
            notify(title, text, str(ICON))

    window.notify.connect(tell)
    updater = Updater(window, service, update.installed())
    if tray:
        tray.menu.insertAction(tray.menu.actions()[1], updater.action)
    if WINDOWS and update.installed() and not os.environ.get("GRABBIT_NO_TOOL_DOWNLOAD"):
        toolbox.enable(lambda text: window.statusBar().showMessage(text, 8000))
    # Logging out must not be blocked by a window that only wants to hide.
    app = QApplication.instance()
    app.commitDataRequest.connect(window.allow_close)
    with lock:
        async with manager, ipc_server.serve(service, show, playlist, torrent):
            await service.forget_hidden()
            if not background:
                window.show()
            elif tray is None:
                window.showMinimized()
            for message in torrents:
                try:
                    torrent(opened.source(message))
                except TorrentError as error:
                    window.statusBar().showMessage(str(error), 10000)
            watcher = asyncio.create_task(window.watch())
            checking = asyncio.create_task(updater.watch())
            fetching = asyncio.create_task(toolbox.ensure_all())
            try:
                await stop.wait()
            finally:
                watcher.cancel()
                checking.cancel()
                fetching.cancel()
                ending = [watcher, checking, fetching, *updater.cancel(), *toolbox.cancel()]
                await asyncio.wait(ending)
                app.commitDataRequest.disconnect(window.allow_close)
                window.quit()
                await window.close_playlists()
                await window.pictures.close()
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
    _gc_timer = _start_main_thread_gc(app)
    app.setApplicationName("Grabbit")
    app.setDesktopFileName("grabbit")
    app.setWindowIcon(app_icon())
    _log_to_file()
    first_theme(app)
    loop = qasync.QEventLoop(app)
    asyncio.set_event_loop(loop)
    try:
        with loop:
            stop = asyncio.Event()
            with suppress(NotImplementedError):  # not available on Windows
                for signum in (signal.SIGINT, signal.SIGTERM):
                    loop.add_signal_handler(signum, stop.set)
            settings = Settings(data_dir() / "gui.ini")
            background = "--background" in sys.argv[1:]
            torrents = [m for m in map(opened.request, sys.argv[1:]) if m]
            app_run = run(Manager(), settings, stop, background=background, torrents=torrents)
            loop.run_until_complete(app_run)
    finally:
        # Process exits immediately; never re-enable worker-thread collection on exit.
        _gc_timer.stop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
