"""A magnet link or a .torrent file, before it joins the list: what it holds, and where to."""

import asyncio
import logging
import sqlite3

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialogButtonBox,
    QHeaderView,
    QLabel,
    QTreeWidget,
    QTreeWidgetItem,
)

from grabbit.core.__main__ import human, printable

from .dialogs import _Form
from .service import AppService

log = logging.getLogger(__name__)

NO_TUNNEL = (
    "Connect Underpass to see the files. You can also add it now: it starts once you connect."
)


class TorrentDialog(_Form):
    def __init__(self, service: AppService, source: str | bytes, parent=None):
        """Raises TorrentError or ValueError when `source` can't be read."""
        super().__init__("Add torrent", parent)
        self.service, self.source = service, source
        self.info = service.manager.read_torrent(source)
        name = QLabel(printable(self.info.name))
        name.setTextFormat(Qt.TextFormat.PlainText)  # a stranger's words, never markup
        name.setWordWrap(True)
        self.files = QTreeWidget()
        self.files.setHeaderLabels(["File", "Size"])
        self.files.setRootIsDecorated(False)
        header = self.files.header()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.files.setMinimumHeight(220)
        self.state = QLabel()
        self.state.setObjectName("meta")
        self.state.setWordWrap(True)
        self.state.setTextFormat(Qt.TextFormat.PlainText)
        self.form.addRow(name)
        self.form.addRow(self.files)
        self.form.addRow(self.state)
        self.folder = self.folder_row("&Save to", str(service.settings.folder))
        self.form.addRow(self.buttons)
        self.ok = self.buttons.button(QDialogButtonBox.StandardButton.Ok)
        self.ok.setText("Download")
        self.files.itemChanged.connect(self._count)
        self.task: asyncio.Task | None = None
        if self.info.files:
            self._fill()
        else:
            self.state.setText(NO_TUNNEL)
            self.task = asyncio.ensure_future(self._ask())

    async def _ask(self) -> None:
        """A magnet link names no files: the other side of the swarm has to be asked."""
        manager = self.service.manager
        try:
            while not await manager.underpass():
                self.state.setText(NO_TUNNEL)
                await asyncio.sleep(1)
            self.state.setText("Finding the files…")
            self.info = await manager.torrent_metadata(self.source)
        except asyncio.CancelledError:
            raise
        except Exception as error:  # whatever went wrong, the user has to hear about it
            log.warning("could not list a torrent's files", exc_info=True)
            self.state.setText(printable(str(error)))
            return
        self._fill()

    def _fill(self) -> None:
        self.files.blockSignals(True)
        for index, path, size in self.info.files:
            item = QTreeWidgetItem([printable(path), human(size)])
            item.setData(0, Qt.ItemDataRole.UserRole, (index, size))
            item.setCheckState(0, Qt.CheckState.Checked)
            self.files.addTopLevelItem(item)
        self.files.blockSignals(False)
        self._count()

    def chosen(self) -> list[int] | None:
        """The ticked files' numbers; None for all of them, or while they are unknown."""
        items = [self.files.topLevelItem(i) for i in range(self.files.topLevelItemCount())]
        ticked = [
            item.data(0, Qt.ItemDataRole.UserRole)[0]
            for item in items
            if item.checkState(0) == Qt.CheckState.Checked
        ]
        return None if len(ticked) == len(items) else ticked

    def _count(self, *_) -> None:
        picked, total = 0, 0
        for i in range(self.files.topLevelItemCount()):
            item = self.files.topLevelItem(i)
            if item.checkState(0) == Qt.CheckState.Checked:
                picked += 1
                total += item.data(0, Qt.ItemDataRole.UserRole)[1]
        self.state.setText(
            f"{picked} of {self.files.topLevelItemCount()} files, {human(total)}. "
            "Downloads only through Underpass, and stops sharing when done."
        )
        self.ok.setEnabled(picked > 0)

    def accept(self) -> None:
        try:
            self.service.manager.add_torrent(self.source, self.folder.text().strip(), self.chosen())
        except (ValueError, OSError, RuntimeError, sqlite3.Error) as error:
            self.state.setText(printable(f"Could not add it: {error}"))
            return
        except Exception as error:  # TorrentError
            self.state.setText(printable(str(error)))
            return
        super().accept()

    def done(self, result: int) -> None:
        if self.task:
            self.task.cancel()
        super().done(result)
