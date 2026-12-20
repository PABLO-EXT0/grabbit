"""The "Add playlist" dialog: list a page's videos, pick some, queue each as a download."""

import asyncio
import logging
import math
import shutil
import sqlite3
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QDialogButtonBox,
    QDoubleSpinBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QSpinBox,
)

from grabbit.core import playlist
from grabbit.core.__main__ import printable

from .dialogs import _Form, chosen_height, quality_box
from .service import AppService

CHECKED, UNCHECKED = Qt.CheckState.Checked, Qt.CheckState.Unchecked

log = logging.getLogger(__name__)


def duration_text(seconds: float) -> str:
    minutes, seconds = divmod(int(seconds), 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02}:{seconds:02}" if hours else f"{minutes}:{seconds:02}"


class PlaylistDialog(_Form):
    """The OK button first lists the videos, then adds the checked ones."""

    def __init__(self, service: AppService, parent, url: str = ""):
        super().__init__("Add playlist or channel", parent)  # parent: the MainWindow
        self.service = service
        self.found: playlist.Playlist | None = None
        self.task: asyncio.Task | None = None
        self.listing = False
        self.url = QLineEdit(url)
        self.url.setPlaceholderText("https://…")
        self.limit = QComboBox()
        for limit in playlist.LIMITS:
            self.limit.addItem(f"{limit} videos", limit)
        self.limit.setCurrentIndex(max(0, self.limit.findData(service.settings.playlist_limit)))
        self.filter = QLineEdit()
        self.filter.setPlaceholderText("Part of a title")
        self.filter.setClearButtonEnabled(True)
        self.selection_mode = QComboBox()
        self.selection_mode.addItem("Manual selection", "manual")
        self.selection_mode.addItem("First N videos", "first")
        self.selection_mode.addItem("Storage budget", "budget")
        self.first_n = QSpinBox()
        self.first_n.setRange(1, playlist.LIMITS[-1])
        self.first_n.setValue(50)
        self.budget = QDoubleSpinBox()
        self.budget.setRange(0.1, 100000)
        self.budget.setDecimals(1)
        self.budget.setSingleStep(0.5)
        self.budget.setValue(5.0)
        self.budget.setSuffix(" GB")
        self.budget_label = QLabel()
        self.budget_label.setWordWrap(True)
        self.list = QListWidget()
        self.list.setUniformItemSizes(True)  # thousands of rows
        self.list.setMinimumHeight(240)
        self.select_all = QPushButton("Select &all")
        self.select_none = QPushButton("Select n&one")
        selection = QHBoxLayout()
        for button in (self.select_all, self.select_none):
            button.setAutoDefault(False)
            selection.addWidget(button)
        selection.addStretch()
        self.quality = quality_box(service.settings.quality)
        self.status = QLabel()
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        self.form.addRow("&URL", self.url)
        self.form.addRow("List &up to", self.limit)
        self.form.addRow("&Filter", self.filter)
        self.form.addRow("Select by", self.selection_mode)
        self.form.addRow("First", self.first_n)
        self.form.addRow("Budget", self.budget)
        self.form.addRow(self.budget_label)
        videos = QLabel("&Videos")
        videos.setBuddy(self.list)
        self.form.addRow(videos, self.list)
        self.form.addRow("", selection)
        self.form.addRow("&Quality", self.quality)
        self.folder = self.folder_row("&Save to", str(service.settings.folder))
        self.form.addRow(self.status)
        self.form.addRow(self.buttons)
        self.url.textChanged.connect(self._forget)  # bound methods only: see MainWindow
        self.limit.currentIndexChanged.connect(self._forget)
        self.filter.textChanged.connect(self._apply_filter)
        self.selection_mode.currentIndexChanged.connect(self._preset_changed)
        self.first_n.valueChanged.connect(self._preset_changed)
        self.budget.valueChanged.connect(self._preset_changed)
        self.quality.currentIndexChanged.connect(self._update)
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
            self.service.settings.playlist_limit = self.limit.currentData()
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
            manager = self.service.manager
            found = await playlist.list_playlist(
                url,
                self.limit.currentData(),
                browser=manager.cookies_from_browser,
                cookies_file=manager.cookies_file,
            )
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
        listed = self.service.listed()
        known = 0
        self.list.blockSignals(True)
        for entry in found.entries:
            text = printable(entry.title or playlist.file_name(entry, numbered=False))
            if entry.duration:
                text += f" — {duration_text(entry.duration)}"
            already = self.service.has_entry(entry, listed)
            if already:
                known += 1
                text += " (already in your downloads)"
            item = QListWidgetItem(text, self.list)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setData(Qt.ItemDataRole.UserRole, already)
            item.setCheckState(UNCHECKED if already else CHECKED)
        self.list.blockSignals(False)
        self.selection_mode.setCurrentIndex(self.selection_mode.findData("manual"))
        notes = []
        if found.single:
            notes.append("This is a single video, not a playlist.")
        else:
            count = len(found.entries)
            notes.append(f"{found.title}: {count} video{'' if count == 1 else 's'}.")
        if found.guessed:
            notes.append("Found by reading the page's links, so check the selection.")
        if found.more:
            notes.append(f"Showing the first {len(found.entries)}; there are more.")
            if self.limit.currentData() < playlist.LIMITS[-1]:
                notes.append("Raise “List up to” and list again to see them.")
        if known:
            notes.append(f"{known} already in your downloads, left unchecked.")
        notes.append(found.note)
        self.status.setText(printable(" ".join(filter(None, notes))))
        self._apply_filter()

    def _apply_filter(self) -> None:
        wanted = self.filter.text().strip().casefold()
        for row in range(self.list.count()):
            item = self.list.item(row)
            item.setHidden(wanted not in item.text().casefold())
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
        items = (self.list.item(row) for row in range(self.list.count()))
        checked = [row for row, item in enumerate(items) if item.checkState() == CHECKED]
        mode = self.selection_mode.currentData()
        if mode == "first":
            return [row for row in checked if row < self.first_n.value()]
        if mode == "budget":
            return self._budget_rows()[0]
        return [row for row in checked if not self.list.item(row).isHidden()]

    @staticmethod
    def estimate_bytes(entry: playlist.Entry, quality: int | None) -> int | None:
        size = getattr(entry, "size_bytes", None)
        if isinstance(size, int) and size > 0:
            return size
        duration = entry.duration
        if not isinstance(duration, int | float) or not math.isfinite(duration) or duration <= 0:
            return None
        mbps = {360: 0.8, 480: 1.5, 720: 3, 1080: 5, 2160: 12, 0: 0.16}.get(quality, 5)
        estimate = duration * mbps * 1_000_000 / 8
        return int(estimate) if math.isfinite(estimate) and estimate > 0 else None

    def _budget_rows(self) -> tuple[list[int], int, int]:
        cap = int(self.budget.value() * 1_000_000_000)
        selected, total, unknown, stopped = [], 0, 0, False
        for row in range(self.list.count()):
            item = self.list.item(row)
            if item.data(Qt.ItemDataRole.UserRole):
                continue
            size = self.estimate_bytes(self.found.entries[row], chosen_height(self.quality))
            if size is None:
                unknown += 1
                continue
            if stopped:
                continue
            if total + size > cap:
                stopped = True
                continue
            selected.append(row)
            total += size
        return selected, total, unknown

    @staticmethod
    def size_text(size: int) -> str:
        return f"{size / 1_000_000_000:.1f} GB"

    def _preset_changed(self, *_):
        if not self.found:
            self._update()
            return
        mode = self.selection_mode.currentData()
        rows = None
        if mode == "first":
            rows = set(range(min(self.first_n.value(), self.list.count())))
        elif mode == "budget":
            rows = set(self._budget_rows()[0])
        if rows is not None:
            self.list.blockSignals(True)
            for row in range(self.list.count()):
                item = self.list.item(row)
                if not item.data(Qt.ItemDataRole.UserRole):
                    item.setCheckState(CHECKED if row in rows else UNCHECKED)
            self.list.blockSignals(False)
            self.list.viewport().update()
        self._update()

    def _check_all(self, state) -> None:
        """Check or uncheck everything the filter shows."""
        self.list.blockSignals(True)  # one count at the end, not one per row
        for row in range(self.list.count()):
            if not self.list.item(row).isHidden():
                self.list.item(row).setCheckState(state)
        self.list.blockSignals(False)
        self.list.viewport().update()
        self._update()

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
            if self.selection_mode.currentData() == "budget":
                rows, estimated, unknown = self._budget_rows()
                self.budget_label.setText(
                    f"{len(rows)} selected · ~{self.size_text(estimated)}"
                    + (f" · {unknown} skipped: size unknown" if unknown else "")
                )
            else:
                self.budget_label.clear()
            plural = "" if count == 1 else "s"
            ok.setText("Add this video" if self.found.single else f"Add {count} download{plural}")
            ok.setEnabled(count > 0)
        for widget in (self.filter, self.list, self.select_all, self.select_none):
            widget.setEnabled(bool(self.found))
        self.selection_mode.setEnabled(bool(self.found) and not self.found.single)
        self.first_n.setVisible(bool(self.found) and self.selection_mode.currentData() == "first")
        self.budget.setVisible(bool(self.found) and self.selection_mode.currentData() == "budget")
        self.budget_label.setVisible(
            bool(self.found) and self.selection_mode.currentData() == "budget"
        )

    def _add(self) -> None:
        rows = self._checked()
        if not rows:
            return
        if self.found.single:
            self._commit_rows(rows)
            return
        sizes = [
            self.estimate_bytes(self.found.entries[row], chosen_height(self.quality))
            for row in rows
        ]
        estimated = sum(size or 0 for size in sizes)
        unknown = sum(size is None for size in sizes)
        details = [f"{len(rows)} download{'s' if len(rows) != 1 else ''} selected."]
        details.append(f"Estimated total: ~{self.size_text(estimated)}.")
        if unknown:
            details.append(f"Size unavailable for {unknown}; not included in the estimate.")
        try:
            destination = Path(self.folder.text().strip()).expanduser()
            while not destination.exists() and destination != destination.parent:
                destination = destination.parent
            free = shutil.disk_usage(destination).free
        except (OSError, ValueError):
            free = None
        if free is not None:
            details.append(f"Available destination space: {self.size_text(free)}.")
        details.append("Sizes are estimates, not a download limit.")
        confirm = QMessageBox(
            QMessageBox.Icon.Information,
            "Confirm playlist download",
            "\n".join(details),
            parent=self,
        )
        confirm.addButton("Back", QMessageBox.ButtonRole.RejectRole)
        download = confirm.addButton(f"Download {len(rows)}", QMessageBox.ButtonRole.AcceptRole)
        confirm.setDefaultButton(download)
        self._confirm = confirm
        confirm.buttonClicked.connect(lambda button: self._confirmed(button, download, rows))
        confirm.open()

    def _confirmed(self, button, download, rows):
        if button is download:
            self._commit_rows(rows)

    def _commit_rows(self, rows):
        title = None if self.found.single else self.found.title
        self.list.blockSignals(True)  # unchecking thousands must not recount thousands each
        try:
            added = self._add_rows(title, rows)
        finally:
            self.list.blockSignals(False)
        if added:
            super().accept()
        else:
            self.list.viewport().update()
            self._update()

    def _add_rows(self, title: str | None, rows: list[int]) -> bool:
        for row in rows:
            try:
                self.service.add_entry(
                    self.found.entries[row],
                    title,
                    self.folder.text().strip(),
                    chosen_height(self.quality),
                )
            except (ValueError, OSError, RuntimeError, sqlite3.Error) as error:
                self.status.setText(printable(f"Could not add the download: {error}"))
                return False
            self.list.item(row).setCheckState(UNCHECKED)  # added: not again on a retry
        return True
