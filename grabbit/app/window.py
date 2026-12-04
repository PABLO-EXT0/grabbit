"""The main window: a table of downloads and a toolbar."""

import asyncio
import inspect
import logging
import os
import sqlite3
import time
from html import escape

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QAction, QColor, QDesktopServices, QKeySequence
from PySide6.QtWidgets import (
    QAbstractItemView,
    QMainWindow,
    QMenu,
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
from .playlist_dialog import PlaylistDialog, duration_text
from .service import FINISHED, AppService
from .theme import MUTED, STATUS_COLORS, WARNING

NAME, SIZE, PROGRESS, SPEED, ETA, STATUS = range(6)
HEADINGS = ("Name", "Size", "Progress", "Speed", "ETA", "Status")
WIDTHS = (280, 100, 160, 100, 80, 160)
FILE_POLL = 2.0  # seconds between looks at the disk (polling: no dependency, works on any mount)
STEPS = 1000  # progress bar resolution; byte counts would overflow its 32-bit range

PAUSABLE = {"queued", "running"}
RESUMABLE = {"paused", "failed"}
CANCELLABLE = PAUSABLE | RESUMABLE

log = logging.getLogger(__name__)


class MainWindow(QMainWindow):
    closed = Signal()
    notify = Signal(str, str)  # title, text: something the user may be waiting for

    def __init__(self, service: AppService):
        super().__init__()
        self.service = service
        self.events: dict[int, Event] = {}  # latest per job, for speed and ETA
        self.statuses: dict[int, str] = {}
        self._drawn: dict[int, tuple] = {}  # what each row shows, to redraw only changes
        self.missing: set[int] = set()  # finished jobs whose file is gone from the disk
        self.ytdlp_ids: set[int] = set()  # failed jobs yt-dlp can be offered for
        self.close_to_tray = False  # set once there is a tray icon to bring the window back
        self._quitting = False
        self._seen: dict[int, str] | None = None  # statuses at the last refresh
        self._tasks: set[asyncio.Task] = set()
        self.listings: set[asyncio.Task] = set()  # playlists being listed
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

        self.toolbar = toolbar = self.addToolBar("Downloads")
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
        self.playlist_action = action("Add playlist", "Ctrl+L", self._add_playlist)
        toolbar.addSeparator()
        self.pause_action = action("Pause", "Ctrl+P", self._pause)
        self.resume_action = action("Resume", "Ctrl+R", self._resume)
        self.cancel_action = action("Cancel", "Ctrl+K", self._cancel)
        self.remove_action = action("Remove", "Del", self._remove)
        self.ytdlp_action = action("Use yt-dlp", "Ctrl+Y", self._use_ytdlp)
        self.redownload_action = action("Re-download", "Ctrl+D", self._redownload)
        self.file_action = action("Open file", "Ctrl+Shift+O", self._open_file)
        self.folder_action = action("Show in folder", "Ctrl+O", self._open_folder)
        self.table.cellDoubleClicked.connect(self._double_clicked)
        self.table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._context_menu)
        toolbar.addSeparator()
        self.settings_action = action("Settings", "Ctrl+,", self._settings)
        quit_action = QAction("Quit", self)
        quit_action.setShortcut(QKeySequence("Ctrl+Q"))
        quit_action.triggered.connect(self.quit)
        self.addAction(quit_action)

        store = service.settings.store
        if geometry := store.value("window/geometry"):
            self.restoreGeometry(geometry)
        if header := store.value("window/columns"):
            self.table.horizontalHeader().restoreState(header)
        self._update_actions()

    def quit(self) -> None:
        """Close for good, ending the app, even when closing only hides to the tray."""
        self._quitting = True
        self.close()

    def allow_close(self, *_) -> None:
        """The session is ending: let the window close."""
        self._quitting = True

    def closeEvent(self, event) -> None:
        store = self.service.settings.store
        store.setValue("window/geometry", self.saveGeometry())
        store.setValue("window/columns", self.table.horizontalHeader().saveState())
        store.sync()
        if self.close_to_tray and not self._quitting:
            event.ignore()
            self.hide()
            if not store.value("tray/explained"):
                store.setValue("tray/explained", 1)
                self.notify.emit(
                    "Grabbit is still running",
                    "Downloads continue. Use the tray icon to open it or to quit.",
                )
            return
        for dialog in self.findChildren(PlaylistDialog):
            dialog.reject()  # stops a listing in progress
        super().closeEvent(event)
        self.closed.emit()

    # --- showing the jobs

    async def check_files(self) -> None:
        """Look at the download folders: unfinished jobs that lost their file are cancelled."""
        try:
            self.missing = await self.service.manager.check_files()
        except (sqlite3.Error, OSError):  # try again at the next poll
            log.warning("file check failed", exc_info=True)
        self.refresh()

    async def watch(self, interval: float = 0.5, files_every: float = FILE_POLL) -> None:
        """Keep the table current until cancelled."""
        events = self.service.manager.subscribe()
        last_check = 0.0
        try:
            while True:
                if time.monotonic() - last_check >= files_every:
                    last_check = time.monotonic()
                    await self.check_files()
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
        self.missing &= self.statuses.keys()
        self.ytdlp_ids = {job.id for job in jobs if self.service.manager.can_use_ytdlp(job)}
        # With thousands of rows, repainting each new one as it is filled takes a minute.
        bulk = self.statuses.keys() != self._drawn.keys()  # rows come or go
        if bulk:
            self.table.setUpdatesEnabled(False)
        try:
            self._sync(jobs)
        finally:
            if bulk:
                self.table.setUpdatesEnabled(True)
        self._update_actions()
        self._announce(jobs)

    def _sync(self, jobs: list[Job]) -> None:
        for row in reversed(range(self.table.rowCount())):
            if self._id(row) not in self.statuses:
                self._drawn.pop(self._id(row), None)
                self.table.removeRow(row)
        rows = {self._id(row): row for row in range(self.table.rowCount())}
        new = [job.id for job in jobs if job.id not in rows]
        if new:
            first = self.table.rowCount()
            self.table.setRowCount(first + len(new))
            for row, job_id in enumerate(new, first):
                self._fill_row(row, job_id)
                rows[job_id] = row
        for job in jobs:
            event = self.events.get(job.id)
            drawn = (job, event, job.id in self.missing, job.id in self.ytdlp_ids)
            if self._drawn.get(job.id) != drawn:
                self._show(rows[job.id], job)
                self._drawn[job.id] = drawn

    def _announce(self, jobs: list[Job]) -> None:
        """Notify about jobs that finished or failed since the last look."""
        before, self._seen = self._seen, self.statuses
        if before is None:  # what happened before the window existed is old news
            return
        for job in jobs:
            if before.get(job.id) == job.status:
                continue
            if job.status == "done":
                self.notify.emit("Download finished", printable(_name(job)))
            elif job.status == "failed":
                self.notify.emit("Download failed", printable(f"{_name(job)}: {job.error}"))

    def _id(self, row: int) -> int:
        return self.table.item(row, NAME).data(Qt.ItemDataRole.UserRole)

    def _fill_row(self, row: int, job_id: int) -> None:
        for column in range(len(HEADINGS)):
            self.table.setItem(row, column, QTableWidgetItem())
        self.table.item(row, NAME).setData(Qt.ItemDataRole.UserRole, job_id)
        bar = QProgressBar()
        bar.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.table.setCellWidget(row, PROGRESS, bar)

    def _show(self, row: int, job: Job) -> None:
        event = self.events.get(job.id)
        live = event if event and event.status == job.status == "running" else None
        downloaded = live.downloaded if live else job.downloaded
        name = printable(_name(job))
        status = printable(f"{job.status}: {job.error}" if job.error else job.status)
        if job.id in self.missing:
            status = "done: file missing"
        hint = status
        if job.id in self.missing:
            hint += "\nThe file was deleted or moved. Re-download it, or remove the entry."
        if job.id in self.ytdlp_ids:
            hint += "\nSelect it and press “Use yt-dlp” to try the web page instead."
        values = {
            NAME: (name, f"{name}\n{printable(job.url)}"),
            SIZE: (size_text(job), ""),
            SPEED: (f"{human(live.speed)}/s" if live and live.speed > 0 else "", ""),
            ETA: (duration_text(live.eta) if live and live.eta is not None else "", ""),
            STATUS: (status, hint),
        }
        for column, (text, tooltip) in values.items():
            item = self.table.item(row, column)
            item.setText(text)
            if column == STATUS:
                color = WARNING if job.id in self.missing else STATUS_COLORS.get(job.status, MUTED)
                item.setForeground(QColor(color))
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
        done = self._selected({"done"})
        self.file_action.setEnabled(len(done) == len(selected) == 1 and done[0] not in self.missing)
        self.redownload_action.setEnabled(bool(self.missing.intersection(selected)))
        self.folder_action.setEnabled(len(selected) == 1)
        self.ytdlp_action.setEnabled(bool(self.ytdlp_ids.intersection(selected)))

    def _add(self) -> None:
        self._open(AddDialog)

    def _settings(self) -> None:
        self._open(SettingsDialog)

    def _add_playlist(self) -> None:
        self.open_playlist()

    def open_playlist(self, url: str = "") -> PlaylistDialog:
        """Show the playlist dialog; with a `url` it starts listing at once."""
        return self._present(PlaylistDialog(self.service, self, url))

    async def close_playlists(self) -> None:
        """Wait until every listing, and the yt-dlp it runs, has stopped."""
        for dialog in self.findChildren(PlaylistDialog):
            dialog.reject()
        if self.listings:
            await asyncio.wait(self.listings)

    def _open(self, dialog_type) -> None:
        self._present(dialog_type(self.service, self))

    def _present(self, dialog):
        dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        dialog.accepted.connect(self.refresh)
        dialog.open()  # not exec(): a nested event loop does not mix with asyncio
        return dialog

    def _pause(self) -> None:
        self._start(self.service.manager.pause, self._selected(PAUSABLE))

    def _resume(self) -> None:
        self._start(self.service.manager.resume, self._selected(RESUMABLE))

    def _redownload(self) -> None:
        self._start(
            self.service.manager.redownload, [i for i in self._selected() if i in self.missing]
        )

    def select_job(self, job_id: int) -> None:
        for row in range(self.table.rowCount()):
            if self._id(row) == job_id:
                self.table.selectRow(row)

    def _context_menu(self, position) -> None:
        row = self.table.rowAt(position.y())
        if row < 0:
            return
        if self._id(row) not in self._selected():
            self.table.selectRow(row)
        self._update_actions()
        menu = QMenu(self)
        for act in (
            self.file_action,
            self.folder_action,
            self.redownload_action,
            self.remove_action,
        ):
            menu.addAction(act)
        menu.popup(self.table.viewport().mapToGlobal(position))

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

    def _open_file(self) -> None:
        for job_id in self._selected({"done"}):
            self._open_job(job_id)

    def _double_clicked(self, row: int, column: int) -> None:
        if self.statuses.get(self._id(row)) == "done":
            self._open_job(self._id(row))

    def _open_job(self, job_id: int) -> None:
        path = self.service.manager.get(job_id).path
        self._open_path(path, path.is_file())

    def _open_path(self, path, exists: bool) -> None:
        """Hand a file or folder to the desktop's default program."""
        if not (exists and QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))):
            self.statusBar().showMessage(printable(f"Could not open {path}"), 10000)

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
            self._open_path(folder, os.path.isdir(folder))


def _name(job: Job) -> str:
    if job.path:
        return job.path.name
    if job.dest.endswith(os.sep) or os.path.isdir(job.dest):
        return filename_from(None, job.url) if job.kind == "file" else output_name(job.url)
    return os.path.basename(job.dest)
