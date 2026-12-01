"""The main window: a table of downloads and a toolbar."""

import asyncio
import inspect
import logging
import os
import sqlite3
from html import escape

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QAction, QDesktopServices, QKeySequence
from PySide6.QtWidgets import (
    QAbstractItemView,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QTableWidget,
    QTableWidgetItem,
)

from grabbit.core.__main__ import human, percent, printable, size_text
from grabbit.core.api import Event, Job
from grabbit.core.probe import filename_from
from grabbit.core.streams import output_name

from .dialogs import AddDialog, SettingsDialog
from .service import FINISHED, AppService

NAME, SIZE, PROGRESS, SPEED, ETA, STATUS = range(6)
HEADINGS = ("Name", "Size", "Progress", "Speed", "ETA", "Status")
WIDTHS = (280, 100, 160, 100, 80, 160)
STEPS = 1000  # progress bar resolution; byte counts would overflow its 32-bit range

PAUSABLE = {"queued", "running"}
RESUMABLE = {"paused", "failed"}
CANCELLABLE = PAUSABLE | RESUMABLE

log = logging.getLogger(__name__)


class MainWindow(QMainWindow):
    closed = Signal()

    def __init__(self, service: AppService):
        super().__init__()
        self.service = service
        self.events: dict[int, Event] = {}  # latest per job, for speed and ETA
        self.statuses: dict[int, str] = {}
        self.ytdlp_ids: set[int] = set()  # failed jobs yt-dlp can be offered for
        self._tasks: set[asyncio.Task] = set()
        self.setWindowTitle("Grabbit")
        self.resize(960, 480)

        self.table = QTableWidget(0, len(HEADINGS))
        self.table.setHorizontalHeaderLabels(HEADINGS)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setShowGrid(False)
        self.table.setTabKeyNavigation(False)
        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setStretchLastSection(True)
        for column, width in enumerate(WIDTHS):
            self.table.setColumnWidth(column, width)
        self.table.itemSelectionChanged.connect(self._update_actions)
        self.setCentralWidget(self.table)

        toolbar = self.addToolBar("Downloads")
        toolbar.setMovable(False)
        toolbar.toggleViewAction().setEnabled(False)

        # Handlers are bound methods, never lambdas: a closure over self would keep the window
        # alive for ever, and Qt then crashes while tearing it down at exit.
        def action(text: str, shortcut: str, handler) -> QAction:
            created = QAction(text, self)
            created.setShortcut(QKeySequence(shortcut))
            created.setToolTip(f"{text} ({shortcut})")
            created.triggered.connect(handler)
            toolbar.addAction(created)
            return created

        self.add_action = action("Add URL", "Ctrl+N", self._add)
        toolbar.addSeparator()
        self.pause_action = action("Pause", "Ctrl+P", self._pause)
        self.resume_action = action("Resume", "Ctrl+R", self._resume)
        self.cancel_action = action("Cancel", "Ctrl+K", self._cancel)
        self.remove_action = action("Remove", "Del", self._remove)
        self.ytdlp_action = action("Use yt-dlp", "Ctrl+Y", self._use_ytdlp)
        self.folder_action = action("Open folder", "Ctrl+O", self._open_folder)
        toolbar.addSeparator()
        self.settings_action = action("Settings", "Ctrl+,", self._settings)
        quit_action = QAction("Quit", self)
        quit_action.setShortcut(QKeySequence("Ctrl+Q"))
        quit_action.triggered.connect(self.close)
        self.addAction(quit_action)

        store = service.settings.store
        if geometry := store.value("window/geometry"):
            self.restoreGeometry(geometry)
        if header := store.value("window/columns"):
            self.table.horizontalHeader().restoreState(header)
        self._update_actions()

    def closeEvent(self, event) -> None:
        store = self.service.settings.store
        store.setValue("window/geometry", self.saveGeometry())
        store.setValue("window/columns", self.table.horizontalHeader().saveState())
        store.sync()
        super().closeEvent(event)
        self.closed.emit()

    # --- showing the jobs

    async def watch(self, interval: float = 0.5) -> None:
        """Keep the table current until cancelled."""
        events = self.service.manager.subscribe()
        try:
            while True:
                try:
                    self.refresh()
                except sqlite3.OperationalError:  # e.g. database busy; try again shortly
                    log.warning("refresh failed", exc_info=True)
                # Polling as well: other processes change jobs without sending us events.
                try:
                    event = await asyncio.wait_for(events.get(), interval)
                    self.events[event.job_id] = event
                    while not events.empty():
                        event = events.get_nowait()
                        self.events[event.job_id] = event
                except TimeoutError:
                    pass
        finally:
            self.service.manager.unsubscribe(events)

    def refresh(self) -> None:
        jobs = self.service.jobs()
        self.statuses = {job.id: job.status for job in jobs}
        self.ytdlp_ids = {job.id for job in jobs if self.service.manager.can_use_ytdlp(job)}
        for row in reversed(range(self.table.rowCount())):
            if self._id(row) not in self.statuses:
                self.table.removeRow(row)
        rows = {self._id(row): row for row in range(self.table.rowCount())}
        for job in jobs:
            row = rows[job.id] if job.id in rows else self._append(job.id)
            self._show(row, job)
        self._update_actions()

    def _id(self, row: int) -> int:
        return self.table.item(row, NAME).data(Qt.ItemDataRole.UserRole)

    def _append(self, job_id: int) -> int:
        row = self.table.rowCount()
        self.table.insertRow(row)
        for column in range(len(HEADINGS)):
            self.table.setItem(row, column, QTableWidgetItem())
        self.table.item(row, NAME).setData(Qt.ItemDataRole.UserRole, job_id)
        bar = QProgressBar()
        bar.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.table.setCellWidget(row, PROGRESS, bar)
        return row

    def _show(self, row: int, job: Job) -> None:
        event = self.events.get(job.id)
        live = event if event and event.status == job.status == "running" else None
        downloaded = live.downloaded if live else job.downloaded
        name = printable(_name(job))
        status = printable(f"{job.status}: {job.error}" if job.error else job.status)
        hint = status
        if job.id in self.ytdlp_ids:
            hint += "\nSelect it and press “Use yt-dlp” to try the web page instead."
        values = {
            NAME: (name, f"{name}\n{printable(job.url)}"),
            SIZE: (size_text(job), ""),
            SPEED: (f"{human(live.speed)}/s" if live and live.speed > 0 else "", ""),
            ETA: (_duration(live.eta) if live and live.eta is not None else "", ""),
            STATUS: (status, hint),
        }
        for column, (text, tooltip) in values.items():
            item = self.table.item(row, column)
            item.setText(text)
            # Forced rich text with escaping: server text can't smuggle in markup.
            markup = escape(tooltip)
            item.setToolTip(f"<qt>{markup.replace(chr(10), '<br>')}</qt>" if tooltip else "")
        bar = self.table.cellWidget(row, PROGRESS)
        ratio = percent(downloaded, job.size, job.status)
        # A 0..0 range is Qt's "busy" bar: running with an unknown size.
        bar.setRange(0, 0 if ratio is None and job.status == "running" else STEPS)
        bar.setValue(int(STEPS * min(ratio or 0, 1)))
        if ratio is None:
            bar.setFormat("?")
        elif job.kind == "stream" and job.size:
            bar.setFormat(f"{downloaded}/{job.size} segments")
        else:
            bar.setFormat("%p%")

    # --- actions

    def _selected(self, allowed: set[str] | None = None) -> list[int]:
        rows = sorted(index.row() for index in self.table.selectionModel().selectedRows())
        ids = [self._id(row) for row in rows]
        return [i for i in ids if allowed is None or self.statuses.get(i) in allowed]

    def _update_actions(self) -> None:
        if not hasattr(self, "settings_action"):  # selection signals during construction
            return
        selected = self._selected()
        self.pause_action.setEnabled(bool(self._selected(PAUSABLE)))
        self.resume_action.setEnabled(bool(self._selected(RESUMABLE)))
        self.cancel_action.setEnabled(bool(self._selected(CANCELLABLE)))
        self.remove_action.setEnabled(bool(selected))
        self.folder_action.setEnabled(len(selected) == 1)
        self.ytdlp_action.setEnabled(bool(self.ytdlp_ids.intersection(selected)))

    def _add(self) -> None:
        self._open(AddDialog)

    def _settings(self) -> None:
        self._open(SettingsDialog)

    def _open(self, dialog_type) -> None:
        dialog = dialog_type(self.service, self)
        dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        dialog.accepted.connect(self.refresh)
        dialog.open()  # not exec(): a nested event loop does not mix with asyncio

    def _pause(self) -> None:
        self._start(self.service.manager.pause, self._selected(PAUSABLE))

    def _resume(self) -> None:
        self._start(self.service.manager.resume, self._selected(RESUMABLE))

    def _use_ytdlp(self) -> None:
        ids = [i for i in self._selected() if i in self.ytdlp_ids]
        self._start(self.service.manager.use_ytdlp, ids)

    def _cancel(self) -> None:
        self._confirm_loss(
            self.service.manager.cancel,
            self._selected(CANCELLABLE),
            "Cancel the download and delete what was downloaded so far?",
        )

    def _remove(self) -> None:
        self._confirm_loss(
            self.service.remove,
            self._selected(),
            "Remove from the list and delete the unfinished data? Finished files are kept.",
        )

    def _confirm_loss(self, operation, ids: list[int], question: str) -> None:
        """Run `operation`, asking first if it would throw away partly downloaded data."""
        jobs = map(self.service.manager.get, ids)
        if not any(job.status not in FINISHED and job.downloaded for job in jobs):
            self._start(operation, ids)
            return
        self._unconfirmed = (operation, ids)  # the box is window-modal, so only one waits
        Button = QMessageBox.StandardButton
        box = QMessageBox(
            QMessageBox.Icon.Warning, "Grabbit", question, Button.Yes | Button.Cancel, self
        )
        box.setDefaultButton(Button.Cancel)
        box.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        box.button(Button.Yes).clicked.connect(self._confirmed)
        box.open()

    def _confirmed(self) -> None:
        self._start(*self._unconfirmed)

    def _start(self, operation, ids: list[int]) -> None:
        task = asyncio.ensure_future(self._apply(operation, ids))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _apply(self, operation, ids: list[int]) -> None:
        for job_id in ids:
            try:
                result = operation(job_id)
                if inspect.isawaitable(result):
                    await result
            except (KeyError, ValueError, OSError, sqlite3.Error) as error:
                self.statusBar().showMessage(printable(f"Could not do that: {error}"), 10000)
        self.refresh()

    def _open_folder(self) -> None:
        for job_id in self._selected():
            job = self.service.manager.get(job_id)
            if job.path:
                folder = str(job.path.parent)
            elif job.dest.endswith(os.sep) or os.path.isdir(job.dest):
                folder = job.dest
            else:
                folder = os.path.dirname(job.dest)
            folder = os.path.normpath(folder)
            if not (os.path.isdir(folder) and QDesktopServices.openUrl(QUrl.fromLocalFile(folder))):
                self.statusBar().showMessage(printable(f"Could not open {folder}"), 10000)


def _name(job: Job) -> str:
    if job.path:
        return job.path.name
    if job.dest.endswith(os.sep) or os.path.isdir(job.dest):
        return filename_from(None, job.url) if job.kind == "file" else output_name(job.url)
    return os.path.basename(job.dest)


def _duration(seconds: float) -> str:
    minutes, seconds = divmod(int(seconds), 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02}:{seconds:02}" if hours else f"{minutes}:{seconds:02}"
