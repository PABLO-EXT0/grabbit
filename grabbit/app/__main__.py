"""Desktop app: python -m grabbit.app"""

import asyncio
import signal
import sys
from contextlib import suppress

import qasync
from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication

from grabbit.core.api import Manager
from grabbit.core.osutil import data_dir

from .service import AppService, Settings
from .window import MainWindow


def dark_theme(app: QApplication) -> None:
    app.setStyle("Fusion")
    palette = QPalette()
    Role = QPalette.ColorRole
    for role, color in {
        Role.Window: "#202124",
        Role.WindowText: "#e8eaed",
        Role.Base: "#17181a",
        Role.AlternateBase: "#202124",
        Role.Text: "#e8eaed",
        Role.PlaceholderText: "#9aa0a6",
        Role.Button: "#2d2e31",
        Role.ButtonText: "#e8eaed",
        Role.ToolTipBase: "#2d2e31",
        Role.ToolTipText: "#e8eaed",
        Role.Highlight: "#2f65ca",
        Role.HighlightedText: "#ffffff",
        Role.Link: "#8ab4f8",
    }.items():
        palette.setColor(role, QColor(color))
    for role in (Role.WindowText, Role.Text, Role.ButtonText):
        palette.setColor(QPalette.ColorGroup.Disabled, role, QColor("#6f7377"))
    app.setPalette(palette)


async def run(manager: Manager, settings: Settings, stop: asyncio.Event) -> None:
    """Show the window and download until it is closed or `stop` is set."""
    # Qt must not quit by itself: running jobs have to be put back in the queue first.
    QApplication.setQuitOnLastWindowClosed(False)
    window = MainWindow(AppService(manager, settings))
    window.closed.connect(stop.set)
    async with manager:
        window.show()
        watcher = asyncio.create_task(window.watch())
        try:
            await stop.wait()
        finally:
            watcher.cancel()
            await asyncio.wait([watcher])
            window.close()


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("Grabbit")
    app.setDesktopFileName("grabbit")
    dark_theme(app)
    loop = qasync.QEventLoop(app)
    asyncio.set_event_loop(loop)
    with loop:
        stop = asyncio.Event()
        with suppress(NotImplementedError):  # not available on Windows
            for signum in (signal.SIGINT, signal.SIGTERM):
                loop.add_signal_handler(signum, stop.set)
        loop.run_until_complete(run(Manager(), Settings(data_dir() / "gui.ini"), stop))
    return 0


if __name__ == "__main__":
    sys.exit(main())
