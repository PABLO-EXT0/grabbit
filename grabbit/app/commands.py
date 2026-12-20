"""The Ctrl+K command palette: type to filter, Enter to run."""

from collections.abc import Callable

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QVBoxLayout,
)

Command = tuple[str, Callable[[], None]]


class CommandPalette(QDialog):
    """Modal quick-launch dialog filtered live from the given commands."""

    def __init__(self, commands: list[Command], parent=None):
        super().__init__(parent)
        self.setWindowTitle("Command palette")
        self.setObjectName("palette")
        self.setMinimumWidth(480)
        self.commands = commands

        self.hint = QLabel("Commands · ↑/↓ to navigate, Enter to run")
        self.hint.setObjectName("micro")

        self.search = QLineEdit()
        self.search.setPlaceholderText("Type a command…")
        self.search.setAccessibleName("Command")

        self.list = QListWidget()
        self.list.setMinimumHeight(260)
        self.list.setSpacing(2)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(8)
        layout.addWidget(self.hint)
        layout.addWidget(self.search)
        layout.addWidget(self.list)

        self.search.textChanged.connect(self._filter)
        self.search.returnPressed.connect(self.run)
        self.list.itemActivated.connect(self._activated)
        self.search.installEventFilter(self)
        self._filter("")

    def _filter(self, text: str) -> None:
        words = text.casefold().split()
        self.list.clear()
        for index, (title, _) in enumerate(self.commands):
            if all(word in title.casefold() for word in words):
                item = QListWidgetItem(title)
                item.setData(Qt.ItemDataRole.UserRole, index)
                self.list.addItem(item)
        if self.list.count():
            self.list.setCurrentRow(0)

    def eventFilter(self, obj, event) -> bool:
        if obj is self.search and event.type() == event.Type.KeyPress:
            step = {Qt.Key.Key_Down: 1, Qt.Key.Key_Up: -1}.get(event.key())
            if step and self.list.count():
                next_row = self.list.currentRow() + step
                clamped = max(0, min(self.list.count() - 1, next_row))
                self.list.setCurrentRow(clamped)
                return True
        return super().eventFilter(obj, event)

    def titles(self) -> list[str]:
        return [self.list.item(i).text() for i in range(self.list.count())]

    def run(self) -> None:
        if item := self.list.currentItem():
            self._activated(item)

    def _activated(self, item: QListWidgetItem) -> None:
        action = self.commands[item.data(Qt.ItemDataRole.UserRole)][1]
        self.accept()
        action()  # after closing: the command may open its own dialog
