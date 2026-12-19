"""The main window: a table of downloads and a toolbar."""

import asyncio
import inspect
import logging
import os
import sqlite3
import time
import weakref
from dataclasses import replace
from datetime import date
from functools import partial
from html import escape

from PySide6.QtCore import QRectF, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import (
    QAction,
    QActionGroup,
    QBrush,
    QColor,
    QDesktopServices,
    QKeySequence,
    QLinearGradient,
    QPainter,
    QPainterPath,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from grabbit.core.__main__ import human, percent, printable, size_text
from grabbit.core.api import Event, Job
from grabbit.core.clipboard import downloadable_urls, extract_urls

from . import joblist, power, theme
from .batch import BatchDialog
from .commands import CommandPalette
from .dialogs import AddDialog, QualityDialog, SettingsDialog, chosen_height
from .pages import CompressPage, HistoryPage, SchedulerPage, SettingsPage
from .playlist_dialog import PlaylistDialog, duration_text
from .service import FINISHED, AppService
from .widgets import SpeedGraph

NAME, SIZE, PROGRESS, SPEED, ETA, STATUS, ADDED = range(7)
HEADINGS = ("Name", "Size", "Progress", "Speed", "ETA", "Status", "Added")
WIDTHS = (280, 90, 230, 90, 70, 160, 100)
SORT_COLUMNS = {NAME: "name", SIZE: "size", ADDED: "added"}
CHIPS = (("all", "All"), ("active", "Active"), ("done", "Done"), ("failed", "Failed"))
RANK = Qt.ItemDataRole.UserRole + 1  # a row's place in the chosen order
FILE_POLL = 2.0  # seconds between looks at the disk (polling: no dependency, works on any mount)
STEPS = 1000  # progress bar resolution; byte counts would overflow its 32-bit range

PAUSABLE = {"queued", "running"}
RESUMABLE = {"paused", "failed"}
CANCELLABLE = PAUSABLE | RESUMABLE
REPEATABLE = {"done", "failed", "cancelled"}

log = logging.getLogger(__name__)


SHEEN_MS = 33  # one frame of the sheen, about 30 a second
SHEEN_STEP = 0.012  # the share of a bar the sheen moves per frame: one sweep in about 2.7 s
_sheen_bars: "weakref.WeakSet[_Bar]" = weakref.WeakSet()  # the bars that are moving now
_sheen_phase = 0.0  # where the sheen is across its sweep, 0 to 1
_sheen_timer: QTimer | None = None  # one timer for every bar, started only while one runs


def _sheen_tick() -> None:
    global _sheen_phase
    _sheen_phase = (_sheen_phase + SHEEN_STEP) % 1.0
    for bar in list(_sheen_bars):
        bar.update()
    if not _sheen_bars and _sheen_timer is not None:
        _sheen_timer.stop()


def _sheen_start() -> None:
    global _sheen_timer
    if _sheen_timer is None:
        _sheen_timer = QTimer()
        _sheen_timer.setInterval(SHEEN_MS)
        _sheen_timer.timeout.connect(_sheen_tick)
    if not _sheen_timer.isActive():
        _sheen_timer.start()


class _Bar(QProgressBar):
    """A thin gold bar with a sheen that sweeps across it while the download runs.

    Painted by hand so the gradient and the sheen can move; the text is never shown.
    """

    def __init__(self) -> None:
        super().__init__()
        self._state = "queued"

    def set_state(self, status: str) -> None:
        """Colour the bar for the job's status; only a running bar animates."""
        self._state = status
        if status == "running":
            _sheen_bars.add(self)
            _sheen_start()
        else:
            _sheen_bars.discard(self)
        self.update()

    def paintEvent(self, event) -> None:
        p = theme.current()
        base = {"done": p.success, "paused": p.warning}.get(self._state, p.accent)
        top = {"done": p.success, "paused": p.warning}.get(self._state, p.accent_hover)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        track = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        radius = track.height() / 2
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(p.elevated))
        painter.drawRoundedRect(track, radius, radius)
        if self.maximum() == 0:  # busy: unknown size, so a fixed block moves along the track
            block = track.width() * 0.3
            left = track.left() + (track.width() + block) * _sheen_phase - block
            width = block
        else:
            share = (self.value() - self.minimum()) / max(1, self.maximum() - self.minimum())
            left = track.left()
            width = max(track.width() * share, min(track.height(), track.width()))
        chunk = QRectF(left, track.top(), width, track.height())
        clip = QPainterPath()
        clip.addRoundedRect(track, radius, radius)
        painter.save()
        painter.setClipPath(clip)
        gradient = QLinearGradient(chunk.left(), 0, chunk.right(), 0)
        gradient.setColorAt(0, QColor(base))
        gradient.setColorAt(1, QColor(top))
        painter.setBrush(QBrush(gradient))
        painter.drawRoundedRect(chunk, radius, radius)
        if self._state == "running":
            band = track.height() * 4
            sheen_left = chunk.left() + (chunk.width() + band) * _sheen_phase - band
            sheen = QLinearGradient(sheen_left, 0, sheen_left + band, 0)
            sheen.setColorAt(0, QColor(255, 255, 255, 0))
            sheen.setColorAt(0.5, QColor(255, 255, 255, 110))
            sheen.setColorAt(1, QColor(255, 255, 255, 0))
            painter.setBrush(QBrush(sheen))
            painter.drawRect(QRectF(sheen_left, track.top(), band, track.height()))
        painter.restore()
        painter.end()


class _Cell(QWidget):
    """Holds a bar so it sits in the middle of its row, with its percentage at the right."""

    def __init__(self) -> None:
        super().__init__()
        self.bar = _Bar()
        self.bar.setTextVisible(False)
        self.label = QLabel()
        self.label.setObjectName("pct")
        self.label.setMinimumWidth(78)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 0, 8, 0)
        layout.addWidget(self.bar, 1, alignment=Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(self.label)


class _NameItem(QTableWidgetItem):
    """Sorting the table by the name column puts the rows in the order of their rank."""

    def __lt__(self, other) -> bool:
        return self.data(RANK) < other.data(RANK)


def apply_palette(app: QApplication, palette: theme.Palette) -> None:
    """Style the whole application from a palette."""
    from PySide6.QtGui import QPalette

    theme.use(palette)
    app.setStyle("Fusion")
    qt = QPalette()
    Role = QPalette.ColorRole
    for role, color in {
        Role.Window: palette.surface,
        Role.WindowText: palette.text,
        Role.Base: palette.bg,
        Role.AlternateBase: palette.surface,
        Role.Text: palette.text,
        Role.PlaceholderText: palette.muted,
        Role.Button: palette.elevated,
        Role.ButtonText: palette.text,
        Role.ToolTipBase: palette.surface,
        Role.ToolTipText: palette.text,
        Role.Highlight: palette.accent,
        Role.HighlightedText: palette.on_accent,
        Role.Link: palette.accent_ink,
    }.items():
        qt.setColor(role, QColor(color))
    for role in (Role.WindowText, Role.Text, Role.ButtonText):
        qt.setColor(QPalette.ColorGroup.Disabled, role, QColor(palette.muted))
    app.setPalette(qt)
    app.setStyleSheet(theme.stylesheet(palette))


CLIP_REOFFER = 60.0  # seconds before a dismissed copied link may be offered again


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
        self.view = service.settings.view
        self.network = None  # a QNetworkInformation, where the system has one
        self.held = False
        self.finished_notice: int | None = None  # the job the latest notification is about
        self.notify.connect(self._forget_notice)  # first, so it runs before the notice shows
        self.listings: set[asyncio.Task] = set()  # playlists being listed
        self.setWindowTitle("Grabbit")
        self.resize(1100, 600)

        self.table = QTableWidget(0, len(HEADINGS))
        self.table.setHorizontalHeaderLabels(HEADINGS)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setShowGrid(False)
        self.table.setTabKeyNavigation(False)
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(theme.ROW_HEIGHT)
        header = self.table.horizontalHeader()
        for column, width in enumerate(WIDTHS):
            self.table.setColumnWidth(column, width)
        header.setSortIndicatorShown(True)
        header.sectionClicked.connect(self._sort_by)
        self.table.itemSelectionChanged.connect(self._update_actions)
        downloads = QWidget()
        layout = QVBoxLayout(downloads)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self._header())
        layout.addLayout(self._filter_row())
        layout.addWidget(self.table)
        self.pages = QStackedWidget()
        self.scheduler = SchedulerPage(service)
        self.history = HistoryPage(service)
        self.compress_page = CompressPage(service)
        self.settings_page = SettingsPage(service)
        for page in (
            downloads,
            self.scheduler,
            self.history,
            self.compress_page,
            self.settings_page,
        ):
            # Ignored: a tall page must not keep the window from being made short.
            page.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
            self.pages.addWidget(page)
        central = QWidget()
        central.setObjectName("root")  # the gold glow behind the glass panels
        outer = QHBoxLayout(central)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        outer.addWidget(self._sidebar())
        outer.addWidget(self.pages, 1)
        self.setCentralWidget(central)
        self.setAcceptDrops(True)
        self._pending_links: list[str] = []  # copied links waiting for a click on the notice
        self._clip_seen: dict[str, float] = {}  # link -> when it was last offered
        self._own_copy: str | None = None
        self._last_sample = 0.0
        self._applied_theme = ""
        self.palette_dialog: CommandPalette | None = None
        self.summary = QLabel()
        self.summary.setTextFormat(Qt.TextFormat.PlainText)
        self.active_first = QCheckBox("Active &first")
        self.active_first.setChecked(self.view.active_first)
        self.active_first.toggled.connect(self._filtered)
        self.statusBar().addPermanentWidget(self.summary)
        self.statusBar().addPermanentWidget(self.active_first)

        self.toolbar = toolbar = self.addToolBar("Downloads")
        toolbar.setMovable(False)
        toolbar.toggleViewAction().setEnabled(False)

        # Handlers are bound methods, never lambdas: a closure over self would keep the window
        # alive for ever, and Qt then crashes while tearing it down at exit.
        def action(text: str, shortcut: str, handler, menu=None) -> QAction:
            created = QAction(text, self)
            created.setShortcut(QKeySequence(shortcut))
            created.setToolTip(f"{text} ({shortcut})" if shortcut else text)
            created.triggered.connect(handler)
            (menu or toolbar).addAction(created)
            self.addAction(created)  # the shortcut works while its menu is closed
            return created

        self.add_action = action("+ Add", "Ctrl+N", self._add)
        self.batch_action = action("Paste links", "Ctrl+Shift+N", self._add_many)
        self.playlist_action = action("Playlist", "Ctrl+L", self._add_playlist)
        toolbar.addSeparator()
        self.pause_action = action("Pause", "Ctrl+P", self._pause)
        self.resume_action = action("Resume", "Ctrl+R", self._resume)
        self.cancel_action = action(
            "Cancel", "Ctrl+Shift+K", self._cancel
        )  # Ctrl+K opens the palette
        self.remove_action = action("Remove", "Del", self._remove)
        toolbar.addSeparator()
        self.profile_box = QComboBox()
        self.profile_box.setAccessibleName("Speed profile")
        self.profile_box.setToolTip("Speed limit")
        self.profile_box.activated.connect(self._profile_chosen)
        toolbar.addWidget(self.profile_box)
        self.palette_action = action("Commands", "Ctrl+K", self.open_palette)
        toolbar.addSeparator()
        self.more = more = QMenu(self)
        self.file_action = action("Open file", "Ctrl+Shift+O", self._open_file, more)
        self.folder_action = action("Show in folder", "Ctrl+O", self._open_folder, more)
        self.rename_action = action("Rename…", "F2", self._rename, more)
        self.copy_action = action("Copy link", "Ctrl+Shift+C", self._copy_link, more)
        self.source_action = action("Open source page", "", self._open_source, more)
        self.redownload_action = action("Download again", "Ctrl+D", self._redownload, more)
        self.quality_action = action("Change quality…", "", self._change_quality, more)
        self.quality_redownload_action = action(
            "Download again with quality…", "", self._redownload_quality, more
        )
        self.ytdlp_action = action("Use yt-dlp", "Ctrl+Y", self._use_ytdlp, more)
        more.addSeparator()
        self.pause_all_action = action("Pause all", "", self._pause_all, more)
        self.resume_all_action = action("Resume all", "", self._resume_all, more)
        self.clear_action = action("Clear completed…", "", self._clear_completed, more)
        self.watch_action = action("Watch clipboard", "", self._watch_toggled, more)
        self.watch_action.setCheckable(True)
        self.watch_action.setChecked(service.settings.clipboard_watch)
        self.sidebar_watch.setChecked(service.settings.clipboard_watch)
        QApplication.clipboard().dataChanged.connect(self._clipboard_changed)
        more_button = QToolButton()
        more_button.setText("More")
        more_button.setMenu(more)
        more_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        toolbar.addWidget(more_button)
        toolbar.addSeparator()
        self.table.cellDoubleClicked.connect(self._double_clicked)
        self.table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._context_menu)
        self.settings_action = action("Settings", "Ctrl+,", self._settings)
        quit_action = QAction("Quit", self)
        quit_action.setShortcut(QKeySequence("Ctrl+Q"))
        quit_action.triggered.connect(self.quit)
        self.addAction(quit_action)

        store = service.settings.store
        if geometry := store.value("window/geometry"):
            self.restoreGeometry(geometry)
        if state := store.value("window/columns2"):
            header.restoreState(state)
        header.setStretchLastSection(False)
        header.setSectionResizeMode(STATUS, QHeaderView.ResizeMode.Stretch)
        self._show_sort()
        self._update_actions()
        self._apply_theme()
        self._fill_profiles()

    def _header(self) -> QWidget:
        """The live speed (big), a few counts, and the sparkline."""
        header = QWidget()
        header.setObjectName("header")
        row = QHBoxLayout(header)
        row.setContentsMargins(16, 10, 16, 10)
        text = QVBoxLayout()
        text.setSpacing(0)
        caption = QLabel("DOWNLOAD SPEED")
        caption.setObjectName("micro")
        self.kpi = QLabel("0 B/s")
        self.kpi.setObjectName("kpi")
        self.kpi_meta = QLabel("Idle")
        self.kpi_meta.setObjectName("meta")
        for widget in (caption, self.kpi, self.kpi_meta):
            text.addWidget(widget)
        self.graph = SpeedGraph()
        row.addLayout(text)
        row.addWidget(self.graph, 1)
        return header

    def _sidebar(self) -> QWidget:
        side = QWidget()
        side.setObjectName("sidebar")
        side.setFixedWidth(theme.SIDEBAR_WIDTH)
        layout = QVBoxLayout(side)
        layout.setContentsMargins(0, 12, 0, 12)
        layout.setSpacing(2)
        brand = QLabel("Grabbit")
        brand.setObjectName("title")
        brand.setContentsMargins(16, 0, 0, 8)
        layout.addWidget(brand)
        self.nav = QButtonGroup(self)
        self.nav_button: dict[str, QPushButton] = {}
        for key, label in (
            ("downloads", "Downloads"),
            ("queue", "Queue"),
            ("scheduler", "Scheduler"),
            ("history", "History"),
            ("compress", "Compress"),
            ("settings", "Settings"),
        ):
            button = QPushButton(label)
            button.setObjectName("nav")
            button.setCheckable(True)
            button.setAutoDefault(False)
            button.setProperty("page", key)
            self.nav.addButton(button)
            self.nav_button[key] = button
            layout.addWidget(button)
        self.nav_button["downloads"].setChecked(True)
        self.nav.buttonClicked.connect(self._navigated)
        layout.addStretch()
        self.sidebar_watch = QCheckBox("Watch clipboard")
        self.sidebar_watch.setContentsMargins(16, 0, 0, 0)
        self.sidebar_watch.toggled.connect(self._sidebar_watch_toggled)
        self.schedule_label = QLabel("")
        self.schedule_label.setObjectName("meta")
        self.schedule_label.setContentsMargins(16, 0, 0, 0)
        layout.addWidget(self.sidebar_watch)
        layout.addWidget(self.schedule_label)
        return side

    def _filter_row(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setContentsMargins(12, 8, 12, 8)
        self.chips = QButtonGroup(self)
        self.chip: dict[str, QPushButton] = {}
        for key, label in CHIPS:
            chip = QPushButton(label)
            chip.setObjectName("chip")
            chip.setCheckable(True)
            chip.setAutoDefault(False)
            chip.setProperty("status", key)
            chip.setChecked(key == self.view.status)
            self.chips.addButton(chip)
            self.chip[key] = chip
            row.addWidget(chip)
        row.addStretch()
        self.type_box = QComboBox()
        self.type_box.setAccessibleName("Type")
        self.type_box.addItem("All types", "")
        for kind in joblist.TYPES:
            self.type_box.addItem(kind, kind)
        self.type_box.setCurrentIndex(self.type_box.findData(self.view.type))
        self.site_box = QComboBox()
        self.site_box.setAccessibleName("Site")
        self.site_box.setMinimumWidth(140)
        self._fill_sites([self.view.site] if self.view.site else [])
        self.search = QLineEdit()
        self.search.setAccessibleName("Search")
        self.search.setPlaceholderText("Search title or link")
        self.search.setClearButtonEnabled(True)
        self.search.setMaximumWidth(240)
        for widget in (self.type_box, self.site_box, self.search):
            row.addWidget(widget)
        self.chips.buttonClicked.connect(self._filtered)
        self.type_box.currentIndexChanged.connect(self._filtered)
        self.site_box.currentIndexChanged.connect(self._filtered)
        self.search.textChanged.connect(self._filtered)
        return row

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
        store.setValue("window/columns2", self.table.horizontalHeader().saveState())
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
        queue_events = self.service.manager.subscribe_queue_events()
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
                while not queue_events.empty():
                    self.queue_event(queue_events.get_nowait())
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
            self.service.manager.unsubscribe_queue_events(queue_events)

    def apply_metered(self) -> None:
        """Hold the queue while the user wants to wait out a metered connection."""
        held = bool(
            self.network and self.service.settings.pause_metered and self.network.isMetered()
        )
        if held != self.held:
            self.held = held
            self.service.manager.hold(held)

    def refresh(self) -> None:
        self.apply_metered()  # polled: covers the setting and the network changing
        self._apply_theme()
        self._fill_profiles()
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
            self._arrange(jobs)
        finally:
            if bulk:
                self.table.setUpdatesEnabled(True)
        self._update_actions()
        self._summarize(jobs)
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
            drawn = (
                job,
                event,
                job.id in self.missing,
                job.id in self.ytdlp_ids,
                date.today(),
                int(self.service.manager.rate_limit_wait(job) + 0.99),
            )
            if self._drawn.get(job.id) != drawn:
                self._show(rows[job.id], job)
                self._drawn[job.id] = drawn

    def _arrange(self, jobs: list[Job]) -> None:
        """Order the rows, hide what the filters leave out and count for the chips."""
        for key, count in joblist.counts(jobs, self.view).items():
            self.chip[key].setText(f"{dict(CHIPS)[key]} ({count})")
        self._fill_sites(sorted({joblist.site_of(job) for job in jobs} - {""}))
        order = [job.id for job in joblist.arrange(jobs, self.view)]
        if [self._id(row) for row in range(self.table.rowCount())] != order:
            rank = {job_id: place for place, job_id in enumerate(order)}
            for row in range(self.table.rowCount()):
                self.table.item(row, NAME).setData(RANK, rank[self._id(row)])
            self.table.sortItems(NAME)
            self._show_sort()
        shown = {job.id for job in jobs if joblist.matches(job, self.view)}
        for row in range(self.table.rowCount()):
            self.table.setRowHidden(row, self._id(row) not in shown)

    def _fill_sites(self, sites: list[str]) -> None:
        box = self.site_box
        if box.count() and [box.itemData(i) for i in range(1, box.count())] == sites:
            return
        if self.view.site and self.view.site not in sites:  # its last download is gone
            self.view = replace(self.view, site="")
        box.blockSignals(True)
        box.clear()
        box.addItem("All sites", "")
        for site in sites:
            box.addItem(printable(site), site)
        box.setCurrentIndex(max(0, box.findData(self.view.site)))
        box.blockSignals(False)

    def _filtered(self, *_) -> None:
        self.view = replace(
            self.view,
            status=self.chips.checkedButton().property("status"),
            type=self.type_box.currentData(),
            site=self.site_box.currentData(),
            search=self.search.text(),
            active_first=self.active_first.isChecked(),
        )
        self.service.settings.view = self.view
        self.refresh()

    def _sort_by(self, column: int) -> None:
        if key := SORT_COLUMNS.get(column):
            # Names read upwards; the newest and the biggest come first.
            ascending = not self.view.ascending if key == self.view.sort else key == "name"
            self.view = replace(self.view, sort=key, ascending=ascending)
            self.service.settings.view = self.view
            self.refresh()
        self._show_sort()  # a click on any other column must not move the arrow

    def _show_sort(self) -> None:
        column = next(c for c, key in SORT_COLUMNS.items() if key == self.view.sort)
        order = Qt.SortOrder.AscendingOrder if self.view.ascending else Qt.SortOrder.DescendingOrder
        self.table.horizontalHeader().setSortIndicator(column, order)

    def _summarize(self, jobs: list[Job]) -> None:
        running = [job.id for job in jobs if job.status == "running"]
        speed = sum(e.speed for i in running if (e := self.events.get(i)) and e.status == "running")
        text = f"{len(running)} active"
        if speed > 0:
            text += f", {human(speed)}/s"
        if self.held:
            text = "Waiting: metered connection"
        self.summary.setText(text)
        self.kpi.setText(f"{human(speed)}/s" if speed > 0 else "0 B/s")
        queued = sum(job.status == "queued" for job in jobs)
        self.kpi_meta.setText(
            f"{len(running)} active, {queued} queued" if running or queued else "Idle"
        )
        if time.monotonic() - self._last_sample >= 0.9:  # one sample a second
            self._last_sample = time.monotonic()
            self.graph.push(speed if running else 0)

    def _forget_notice(self, *_) -> None:
        self.finished_notice = None

    def open_notified(self) -> None:
        """The notification was clicked: offer the copied links, or open the file announced."""
        if self._pending_links:
            self.open_batch("\n".join(self._pending_links))
            return
        if self.finished_notice in self.statuses:
            self._open_job(self.finished_notice)

    def _announce(self, jobs: list[Job]) -> None:
        """Notify about jobs that finished or failed since the last look."""
        before, self._seen = self._seen, self.statuses
        if before is None:  # what happened before the window existed is old news
            return
        for job in jobs:
            if before.get(job.id) == job.status:
                continue
            if job.status == "done":
                self.notify.emit("Download finished", printable(joblist.name(job)))
                self.finished_notice = job.id
            elif job.status == "failed":
                self.notify.emit("Download failed", printable(f"{joblist.name(job)}: {job.error}"))

    def _id(self, row: int) -> int:
        return self.table.item(row, NAME).data(Qt.ItemDataRole.UserRole)

    def _fill_row(self, row: int, job_id: int) -> None:
        for column in range(len(HEADINGS)):
            self.table.setItem(row, column, _NameItem() if column == NAME else QTableWidgetItem())
        self.table.item(row, NAME).setData(RANK, row)
        self.table.item(row, NAME).setData(Qt.ItemDataRole.UserRole, job_id)
        self.table.setCellWidget(row, PROGRESS, _Cell())

    def _show(self, row: int, job: Job) -> None:
        event = self.events.get(job.id)
        live = event if event and event.status == job.status == "running" else None
        downloaded = live.downloaded if live else job.downloaded
        name = printable(joblist.name(job))
        status = printable(f"{job.status}: {job.error}" if job.error else job.status)
        if job.status == "queued" and job.link_state in ("need", "asked"):
            status = "waiting for browser link"
        wait = self.service.manager.rate_limit_wait(job)
        if wait > 0:
            status = f"Site is rate-limiting - resuming in {int(wait + 0.99)}s"
        if job.id in self.missing:
            status = "done: file missing"
        hint = status
        if job.id in self.missing:
            hint += "\nThe file was deleted or moved. Download it again, or remove the entry."
        if job.id in self.ytdlp_ids:
            hint += "\nSelect it and press “Use yt-dlp” to try the web page instead."
        values = {
            NAME: (name, f"{name}\n{printable(job.url)}"),
            SIZE: (size_text(job), ""),
            SPEED: (f"{human(live.speed)}/s" if live and live.speed > 0 else "", ""),
            ETA: (duration_text(live.eta) if live and live.eta is not None else "", ""),
            STATUS: (status, hint),
            ADDED: (joblist.added_text(job.created_at), ""),
        }
        for column, (text, tooltip) in values.items():
            item = self.table.item(row, column)
            item.setText(text)
            if column == STATUS:
                color = (
                    theme.current().warning
                    if job.id in self.missing
                    else theme.status_color(job.status)
                )
                item.setForeground(QColor(color))
            # Forced rich text with escaping: server text can't smuggle in markup.
            markup = escape(tooltip)
            item.setToolTip(f"<qt>{markup.replace(chr(10), '<br>')}</qt>" if tooltip else "")
        cell = self.table.cellWidget(row, PROGRESS)
        bar = cell.bar
        ratio = percent(downloaded, job.size, job.status)
        # A 0..0 range is Qt's "busy" bar: running with an unknown size.
        bar.setRange(0, 0 if ratio is None and job.status == "running" else STEPS)
        bar.setValue(int(STEPS * min(ratio or 0, 1)))
        bar.set_state(job.status)
        if ratio is None:
            bar.setFormat("?")
        elif job.kind == "stream" and job.size:
            bar.setFormat(f"{downloaded}/{job.size} segments")
        else:
            bar.setFormat("%p%")
        cell.label.setText(bar.text())

    # --- theme, speed profiles, pages

    def _apply_theme(self) -> None:
        mode = self.service.manager.settings.theme
        palette = theme.resolve(mode)
        key = f"{mode}/{palette.name}"
        if key == self._applied_theme:
            return
        self._applied_theme = key
        apply_palette(QApplication.instance(), palette)
        self._drawn.clear()  # row colours follow the palette
        self.graph.update()

    def _fill_profiles(self) -> None:
        settings = self.service.manager.settings
        names = [p.name for p in settings.profiles]
        box = self.profile_box
        if [box.itemData(i) for i in range(box.count())] != names:
            box.clear()
            for profile in settings.profiles:
                limit = f" ({human(profile.limit)}/s)" if profile.limit else ""
                box.addItem(f"Speed: {profile.name}{limit}", profile.name)
        index = box.findData(settings.active_profile)
        if index >= 0 and box.currentIndex() != index:
            box.setCurrentIndex(index)
        for action in getattr(self, "profile_actions", ()):
            action.setChecked(action.data() == settings.active_profile)

    def _profile_chosen(self, index: int) -> None:
        self.set_profile(self.profile_box.itemData(index))

    def set_profile(self, name: str) -> None:
        try:
            self.service.manager.set_active_profile(name)
        except ValueError as error:
            self.statusBar().showMessage(printable(f"Could not switch: {error}"), 10000)
        self._fill_profiles()

    def profile_menu(self, parent) -> QMenu:
        """A submenu to pick the speed profile from (used by the tray)."""
        menu = QMenu("Speed profile", parent)
        group = QActionGroup(menu)
        self.profile_actions = []
        for profile in self.service.manager.settings.profiles:
            item = menu.addAction(profile.name)
            item.setCheckable(True)
            item.setData(profile.name)
            item.triggered.connect(self._profile_action)
            group.addAction(item)
            self.profile_actions.append(item)
        self._fill_profiles()
        return menu

    def _profile_action(self) -> None:
        if (item := self.sender()) is not None:
            self.set_profile(item.data())

    PAGES = {"downloads": 0, "queue": 0, "scheduler": 1, "history": 2, "compress": 3, "settings": 4}

    def _navigated(self, button) -> None:
        self.show_page(button.property("page"))

    def show_page(self, key: str) -> None:
        """Switch the sidebar page; Queue is the list filtered to unfinished downloads."""
        self.nav_button[key].setChecked(True)
        self.pages.setCurrentIndex(self.PAGES[key])
        if key in ("downloads", "queue"):
            self.chip["active" if key == "queue" else "all"].setChecked(True)
            self._filtered()
        if key == "history":
            self.history.reload()
        if key == "compress":
            self.compress_page.reload()

    # --- palette, batch add, drops, clipboard

    def commands(self) -> list[tuple[str, object]]:
        manager = self.service.manager
        found = [
            ("Add download", self._add),
            ("Add many links", self._add_many),
            ("Add links from clipboard", self.add_from_clipboard),
            ("Pause all", self._pause_all),
            ("Resume all", self._resume_all),
            ("Open settings", partial(self.show_page, "settings")),
            ("Open scheduler", partial(self.show_page, "scheduler")),
            ("Open history", partial(self.show_page, "history")),
            ("Search history", self._search_history),
            ("Open compress", partial(self.show_page, "compress")),
        ]
        for profile in manager.settings.profiles:
            found.append(
                (f"Switch speed profile: {profile.name}", partial(self.set_profile, profile.name))
            )
        return found

    def open_palette(self) -> CommandPalette:
        self.palette_dialog = dialog = CommandPalette(self.commands(), self)
        dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        dialog.open()
        return dialog

    def _search_history(self) -> None:
        self.show_page("history")
        self.history.search.setFocus()

    def _add_many(self) -> None:
        self.open_batch()

    def open_batch(self, text: str = "") -> BatchDialog:
        self._pending_links = []
        return self._present(BatchDialog(self.service, self, text))

    def add_from_clipboard(self) -> None:
        links = extract_urls(QApplication.clipboard().text())
        self.open_batch("\n".join(links))

    def dragEnterEvent(self, event) -> None:
        if event.mimeData().hasUrls() or event.mimeData().hasText():
            event.acceptProposedAction()

    def dropEvent(self, event) -> None:
        links = self.dropped_links(event.mimeData())
        if links:
            event.acceptProposedAction()
            self.open_batch("\n".join(links))

    @staticmethod
    def dropped_links(mime) -> list[str]:
        """The web addresses in dropped links or text; files from the disk are ignored."""
        text = "\n".join(url.toString() for url in mime.urls() if url.scheme() in ("http", "https"))
        if mime.hasText():
            text += "\n" + mime.text()
        return extract_urls(text)

    def _watch_toggled(self, checked: bool) -> None:
        self.service.settings.clipboard_watch = checked
        self.sidebar_watch.setChecked(checked)

    def _sidebar_watch_toggled(self, checked: bool) -> None:
        self.service.settings.clipboard_watch = checked
        if self.watch_action.isChecked() != checked:
            self.watch_action.setChecked(checked)

    def _clipboard_changed(self) -> None:
        if not self.service.settings.clipboard_watch:
            return
        text = QApplication.clipboard().text()
        if text == self._own_copy:  # copied from inside Grabbit (Copy link)
            return
        now = time.monotonic()
        found = [
            url
            for url in downloadable_urls(text)
            if now - self._clip_seen.get(url, -CLIP_REOFFER) >= CLIP_REOFFER
        ]
        if not found:
            return
        self._clip_seen.update(dict.fromkeys(found, now))
        self.offer_links(found)

    def offer_links(self, links: list[str]) -> None:
        """Ask whether to download copied links: at once if the window is in use, else by notice."""
        if self.isActiveWindow():
            self.open_batch("\n".join(links))
            return
        self._pending_links = links
        self.notify.emit(
            "Download copied link?" if len(links) == 1 else f"Download {len(links)} copied links?",
            "Click to add.",
        )
        self.finished_notice = None

    # --- the queue ran dry, or the schedule opened or closed

    def queue_event(self, event) -> None:
        if event.kind == "schedule_on":
            self.schedule_label.setText("Schedule: running")
        elif event.kind == "schedule_off":
            self.schedule_label.setText("Schedule: waiting")
        elif event.kind == "finished":
            self.perform_finish(event.action)

    def perform_finish(self, action: str) -> None:
        if action == "notify":
            self.notify.emit("Queue finished", "All downloads are done.")
        elif action == "open_folder":
            folder = str(self.service.settings.folder)
            self._open_path(folder, os.path.isdir(folder))
        elif action == "shutdown":
            self.confirm_shutdown()

    def confirm_shutdown(self, seconds: int = 60) -> QMessageBox:
        Button = QMessageBox.StandardButton
        box = QMessageBox(
            QMessageBox.Icon.Warning,
            "Grabbit",
            f"All downloads finished. Shutting down in {seconds} seconds.",
            Button.Yes | Button.Cancel,
            self,
        )
        box.button(Button.Yes).setText("Shut down now")
        box.setDefaultButton(Button.Cancel)
        box.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        box.button(Button.Yes).clicked.connect(self._shut_down)
        self._shutdown_timer = QTimer(box)
        self._shutdown_timer.setSingleShot(True)
        self._shutdown_timer.timeout.connect(self._shut_down)
        self._shutdown_timer.start(seconds * 1000)
        box.finished.connect(self._shutdown_timer.stop)
        box.open()
        self.shutdown_box = box
        return box

    def _shut_down(self) -> None:
        if not power.shutdown():
            self.statusBar().showMessage("Could not shut down the computer.", 10000)

    # --- actions

    def _selected(self, allowed: set[str] | None = None) -> list[int]:
        rows = sorted(index.row() for index in self.table.selectionModel().selectedRows())
        ids = [self._id(row) for row in rows if not self.table.isRowHidden(row)]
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
        self.rename_action.setEnabled(self.file_action.isEnabled())
        self.copy_action.setEnabled(bool(selected))
        self.source_action.setEnabled(len(selected) == 1 and bool(self._source(selected[0])))
        self.redownload_action.setEnabled(bool(self._selected(REPEATABLE)))
        self.quality_action.setEnabled(
            len(selected) == 1
            and self.service.manager.can_change_quality(self.service.manager.get(selected[0]))
        )
        self.quality_redownload_action.setEnabled(
            len(selected) == 1
            and self.service.manager.can_redownload_quality(self.service.manager.get(selected[0]))
        )
        self.folder_action.setEnabled(len(selected) == 1)
        everything = set(self.statuses.values())
        self.pause_all_action.setEnabled(bool(everything & PAUSABLE))
        self.resume_all_action.setEnabled("paused" in everything)
        self.clear_action.setEnabled("done" in everything)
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
        self._confirm_loss(
            self.service.manager.redownload,
            self._selected(REPEATABLE),
            "Start over and delete what was downloaded so far?",
        )

    def _change_quality(self) -> None:
        ids = self._selected()
        if len(ids) == 1:
            self._open_quality_dialog(ids[0], redownload=False)

    def _redownload_quality(self) -> None:
        ids = self._selected({"done"})
        if len(ids) == 1:
            self._open_quality_dialog(ids[0], redownload=True)

    def _open_quality_dialog(self, job_id: int, *, redownload: bool) -> None:
        job = self.service.manager.get(job_id)
        allowed = (
            self.service.manager.can_redownload_quality(job)
            if redownload
            else self.service.manager.can_change_quality(job)
        )
        if not allowed:
            self.statusBar().showMessage(
                "Quality selection isn't available for this download.", 10000
            )
            self.refresh()
            return
        dialog = QualityDialog(job.max_height, redownload=redownload, parent=self)
        dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        dialog.accepted.connect(partial(self._apply_quality, job_id, dialog, redownload))
        dialog.open()

    def _apply_quality(self, job_id: int, dialog: QualityDialog, redownload: bool) -> None:
        quality = chosen_height(dialog.quality)
        operation = (
            partial(self.service.manager.redownload_quality, max_height=quality)
            if redownload
            else partial(self.service.manager.change_quality, max_height=quality)
        )
        self._start(operation, [job_id])

    def _all(self, allowed: set[str]) -> list[int]:
        return [job_id for job_id, status in self.statuses.items() if status in allowed]

    def _pause_all(self) -> None:
        self._start(self.service.manager.pause, self._all(PAUSABLE))

    def _resume_all(self) -> None:
        self._start(self.service.manager.resume, self._all({"paused"}))

    def select_job(self, job_id: int) -> None:
        for row in range(self.table.rowCount()):
            if self._id(row) != job_id:
                continue
            if self.table.isRowHidden(row):  # show everything rather than select out of sight
                self.chip["all"].setChecked(True)
                self.type_box.setCurrentIndex(0)
                self.site_box.setCurrentIndex(0)
                self.search.clear()
                self._filtered()
                self.select_job(job_id)
            else:
                self.table.selectRow(row)
            return

    def _context_menu(self, position) -> None:
        row = self.table.rowAt(position.y())
        if row < 0:
            return
        if self._id(row) not in self._selected():
            self.table.selectRow(row)
        self._update_actions()
        menu = QMenu(self)
        menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        menu.addActions(
            [
                self.file_action,
                self.folder_action,
                self.rename_action,
                self.copy_action,
                self.source_action,
                self.redownload_action,
                self.quality_action,
                self.quality_redownload_action,
                self.ytdlp_action,
            ]
        )
        menu.addSeparator()
        menu.addActions(
            [self.pause_action, self.resume_action, self.cancel_action, self.remove_action]
        )
        menu.popup(self.table.viewport().mapToGlobal(position))

    def _rename(self) -> None:
        [job_id] = self._selected({"done"})
        box = QInputDialog(self)
        box.setWindowTitle("Rename")
        box.setLabelText("New name (the extension stays):")
        box.setTextValue(self.service.manager.get(job_id).path.stem)
        box.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self._renaming = job_id  # the box is window-modal, so only one waits
        box.textValueSelected.connect(self._renamed)
        box.open()

    def _renamed(self, name: str) -> None:
        self._start(partial(self.service.manager.rename, name=name), [self._renaming])

    def _copy_link(self) -> None:
        jobs = map(self.service.manager.get, self._selected())
        self._own_copy = "\n".join(job.page_url or job.url for job in jobs)
        QApplication.clipboard().setText(self._own_copy)

    def _source(self, job_id: int) -> str:
        """The web page this download was found on, if it is one that may be opened."""
        page = self.service.manager.get(job_id).page_url or ""
        return page if page.startswith(("http://", "https://")) else ""

    def _open_source(self) -> None:
        for job_id in self._selected():
            if (page := self._source(job_id)) and not QDesktopServices.openUrl(QUrl(page)):
                self.statusBar().showMessage(printable(f"Could not open {page}"), 10000)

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
        ids = self._selected()
        jobs = [self.service.manager.get(job_id) for job_id in ids]
        if any(job.status == "done" and job.id not in self.missing for job in jobs):
            question = f"Remove {len(ids)} download{'' if len(ids) == 1 else 's'} from the list?"
            if any(job.status not in FINISHED and job.downloaded for job in jobs):
                question += " Unfinished data is deleted."
            self._ask_removal(ids, question)
            return
        self._confirm_loss(
            self.service.remove,
            ids,
            "Remove from the list and delete the unfinished data?",
        )

    def _clear_completed(self) -> None:
        ids = self._all({"done"})
        self._ask_removal(ids, f"Remove all {len(ids)} finished downloads from the list?")

    def _ask_removal(self, ids: list[int], question: str) -> None:
        """Ask before taking finished downloads off the list; their files stay unless ticked."""
        Button = QMessageBox.StandardButton
        box = QMessageBox(
            QMessageBox.Icon.Question, "Grabbit", question, Button.Yes | Button.Cancel, self
        )
        box.button(Button.Yes).setText("Remove")
        box.setDefaultButton(Button.Cancel)
        # Held here too: PySide does not keep a check box that is only passed to setCheckBox.
        check = QCheckBox("Also delete the downloaded files", box)
        box.setCheckBox(check)
        box.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self._removal = (ids, check)  # the box is window-modal, so only one waits
        box.button(Button.Yes).clicked.connect(self._removal_confirmed)
        box.open()

    def _removal_confirmed(self) -> None:
        ids, check = self._removal
        remove = partial(self.service.remove, delete_file=check.isChecked())
        self._start(remove, ids)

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
