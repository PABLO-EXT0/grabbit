"""The "Send to" menu: only the apps that can use at least one of the picked files."""

from __future__ import annotations

from functools import partial
from pathlib import Path

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QMenu, QMessageBox, QWidget

from grabbit.core import handoff


def fill(menu: QMenu, paths: list[Path], parent: QWidget) -> None:
    for app in handoff.APPS:
        fitting = [path for path in paths if app.accepts(path)]
        if not fitting:
            continue
        text = app.name
        if len(fitting) < len(paths):
            text = f"{app.name} ({len(fitting)} of {len(paths)}, {app.takes} only)"
        action = menu.addAction(text)
        action.triggered.connect(partial(_send, app, fitting, parent))


def menu_for(paths: list[Path], parent: QWidget, owner: QWidget | None = None) -> QMenu:
    """`parent` speaks up if something goes wrong; `owner` is what the menu goes away with."""
    menu = QMenu("Send to", owner or parent)
    fill(menu, paths, parent)
    return menu


def _send(app: handoff.App, paths: list[Path], parent: QWidget, *_) -> None:
    gone = [path for path in paths if not path.is_file()]
    paths = [path for path in paths if path not in gone]
    if not paths:
        _tell(parent, "The file is not there any more. It was moved, renamed or deleted.")
        return
    program = handoff.launcher(app)
    if program is None:
        _offer(app, parent)
        return
    try:
        handoff.send(program, paths)
    except OSError:
        _tell(parent, f"{app.name} did not start. Try fewer files, or open {app.name} first.")


def _tell(parent: QWidget, text: str) -> None:
    box = QMessageBox(QMessageBox.Icon.Information, "Grabbit", text, parent=parent)
    box.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
    box.open()


def _offer(app: handoff.App, parent: QWidget) -> None:
    box = QMessageBox(
        QMessageBox.Icon.Question,
        "Grabbit",
        f"Grabbit can't find {app.name}. If it is installed, open it once and try again.",
        parent=parent,
    )
    get = box.addButton(f"Get {app.name}", QMessageBox.ButtonRole.AcceptRole)
    box.addButton("Cancel", QMessageBox.ButtonRole.RejectRole)
    box.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
    get.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(app.get)))
    box.open()
