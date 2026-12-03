"""The "Add playlist" dialog: list a page's videos, pick some, queue each as a download."""

import asyncio
import logging
import sqlite3

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
)

from grabbit.core import playlist
from grabbit.core.__main__ import printable

from .dialogs import _Form
from .service import AppService

QUALITIES = (("Best", None), ("1080p", 1080), ("720p", 720), ("480p", 480))
CHECKED, UNCHECKED = Qt.CheckState.Checked, Qt.CheckState.Unchecked

log = logging.getLogger(__name__)


def duration_text(seconds: float) -> str:
    minutes, seconds = divmod(int(seconds), 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02}:{seconds:02}" if hours else f"{minutes}:{seconds:02}"


class PlaylistDialog(_Form):
    """The OK button first lists the videos, then adds the checked ones."""

    def __init__(self, service: AppService, parent, url: str = ""):
        super().__init__("Add playlist", parent)  # parent: the MainWindow
        self.service = service
        self.found: playlist.Playlist | None = None
        self.task: asyncio.Task | None = None
        self.listing = False
        self.url = QLineEdit(url)
        self.url.setPlaceholderText("https://…")
        self.list = QListWidget()
        self.list.setMinimumHeight(240)
        self.select_all = QPushButton("Select &all")
        self.select_none = QPushButton("Select n&one")
        selection = QHBoxLayout()
        for button in (self.select_all, self.select_none):
            button.setAutoDefault(False)
            selection.addWidget(button)
        selection.addStretch()
        self.quality = QComboBox()
        for label, height in QUALITIES:
            self.quality.addItem(label, height)
        self.status = QLabel()
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        self.form.addRow("&URL", self.url)
        videos = QLabel("&Videos")
        videos.setBuddy(self.list)
        self.form.addRow(videos, self.list)
        self.form.addRow("", selection)
        self.form.addRow("&Quality", self.quality)
        self.folder = self.folder_row("&Save to", str(service.settings.folder))
        self.form.addRow(self.status)
        self.form.addRow(self.buttons)
        self.url.textChanged.connect(self._forget)  # bound methods only: see MainWindow
        self.list.itemChanged.connect(self._update)
        self.select_all.clicked.connect(self._select_all)
        self.select_none.clicked.connect(self._select_none)
        self._update()
        if url:
            self.accept()

    def accept(self) -> None:
        if self.found:
            self._add()
        elif not self.listing and (url := self.url.text().strip()):
            self.listing = True
            self.status.setText("Listing videos…")
            self._update()
            self.task = asyncio.ensure_future(self._load(url))
            # The window keeps it, so quitting can wait until yt-dlp is gone.
            self.parent().listings.add(self.task)
            self.task.add_done_callback(self.parent().listings.discard)

    def done(self, result: int) -> None:
        self._stop()
        super().done(result)

    async def _load(self, url: str) -> None:
        # Cancellation passes straight through: the dialog may be gone by then.
        try:
            found = await playlist.list_playlist(url)
        except Exception as error:  # whatever went wrong, the user has to hear about it
            if not isinstance(error, playlist.PlaylistError):
                log.exception("listing a playlist failed")
            self.listing = False
            self.status.setText(printable(str(error)))
            self._update()
            return
        self.listing = False
        self._fill(found)

    def _fill(self, found: playlist.Playlist) -> None:
        self.found = found
        self.list.blockSignals(True)
        for entry in found.entries:
            text = printable(entry.title or playlist.file_name(entry, numbered=False))
            if entry.duration:
                text += f" — {duration_text(entry.duration)}"
            item = QListWidgetItem(text, self.list)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(CHECKED)
        self.list.blockSignals(False)
        if found.single:
            self.status.setText("This is a single video, not a playlist.")
        elif found.more:
            self.status.setText(f"Showing the first {playlist.LIMIT} videos; there are more.")
        else:
            self.status.setText(printable(found.title))
        self._update()

    def _stop(self) -> None:
        self.listing = False
        if self.task:
            self.task.cancel()

    def _forget(self) -> None:
        """The address changed: what was listed belongs to the old one."""
        self._stop()
        self.found = None
        self.list.clear()
        self.status.clear()
        self._update()

    def _checked(self) -> list[int]:
        return [r for r in range(self.list.count()) if self.list.item(r).checkState() == CHECKED]

    def _check_all(self, state) -> None:
        for row in range(self.list.count()):
            self.list.item(row).setCheckState(state)

    def _select_all(self) -> None:
        self._check_all(CHECKED)

    def _select_none(self) -> None:
        self._check_all(UNCHECKED)

    def _update(self) -> None:
        ok = self.buttons.button(QDialogButtonBox.StandardButton.Ok)
        count = len(self._checked())
        if not self.found:
            ok.setText("List videos")
            ok.setEnabled(not self.listing)
        else:
            plural = "" if count == 1 else "s"
            ok.setText("Add this video" if self.found.single else f"Add {count} download{plural}")
            ok.setEnabled(count > 0)
        for widget in (self.list, self.select_all, self.select_none):
            widget.setEnabled(bool(self.found))

    def _add(self) -> None:
        title = None if self.found.single else self.found.title
        for row in self._checked():
            try:
                self.service.add_entry(
                    self.found.entries[row],
                    title,
                    self.folder.text().strip(),
                    self.quality.currentData(),
                )
            except (ValueError, OSError, RuntimeError, sqlite3.Error) as error:
                self.status.setText(printable(f"Could not add the download: {error}"))
                return
            self.list.item(row).setCheckState(UNCHECKED)  # added: not again on a retry
        super().accept()
