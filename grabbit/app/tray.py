"""The system tray icon: keeps Grabbit at hand while its window is closed."""

from pathlib import Path

from PySide6.QtCore import QObject
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QMenu, QSystemTrayIcon

ICON = Path(__file__).with_name("icon.png")


def app_icon() -> QIcon:
    """Window and tray icon. Small sizes have their own drawing: scaled down, the blocks blur."""
    icon = QIcon(str(ICON))
    for size in (16, 24, 32):
        icon.addFile(str(ICON.with_name("icons") / f"app-{size}.png"))
    return icon


class Tray(QObject):
    def __init__(self, window, show):
        super().__init__(window)
        self.window, self.show = window, show
        self.menu = QMenu(window)
        self.menu.addAction("Show Grabbit").triggered.connect(self._show)
        self.menu.addSeparator()
        self.menu.addAction("Add links from clipboard").triggered.connect(self._clipboard)
        if hasattr(window, "profile_menu"):
            self.menu.addMenu(window.profile_menu(self.menu))
        self.menu.addSeparator()
        self.menu.addAction("Quit").triggered.connect(window.quit)
        self.icon = QSystemTrayIcon(app_icon(), self)
        self.icon.setToolTip("Grabbit")
        self.icon.setContextMenu(self.menu)
        self.icon.activated.connect(self.activated)
        window.close_to_tray = True
        self.icon.show()

    def activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason != QSystemTrayIcon.ActivationReason.Trigger:
            return
        if self.window.isVisible() and not self.window.isMinimized():
            self.window.hide()
        else:
            self._show()

    def _show(self) -> None:
        self.show()

    def _clipboard(self) -> None:
        self.show()
        self.window.add_from_clipboard()
