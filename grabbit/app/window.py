"""The main window: the Now page (stage.py) with its list view, and the other pages."""

import asyncio
import inspect
import logging
import os
import shutil
import sqlite3
import time
import weakref
from dataclasses import replace
from datetime import date
from functools import partial
from html import escape
from urllib.parse import urlsplit

import shiboken6
from PySide6.QtCore import QPoint, QRectF, Qt, QTimer, QUrl, Signal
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
from PySide6.QtNetwork import QNetworkInformation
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
    QProxyStyle,
    QPushButton,
    QSizePolicy,
    QStackedWidget,
    QStyle,
    QTableWidget,
    QTableWidgetItem,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from grabbit.core import playlist
from grabbit.core.__main__ import human, percent, printable, size_text
from grabbit.core.api import Event, Job, link_kind
from grabbit.core.categories import category
from grabbit.core.clipboard import downloadable_urls, extract_urls
from grabbit.core.probe import filename_from
from grabbit.core.queue import site_rank
from grabbit.core.streams import kvs
from grabbit.core.torrent import TorrentError, is_magnet

from . import art, joblist, opened, pictures, power, sendto, theme
from .batch import BatchDialog
from .commands import CommandPalette
from .dialogs import (
    QUALITIES,
    AddDialog,
    DownloadSettingsDialog,
    PageQualityDialog,
    QualityDialog,
    SettingsDialog,
    chosen_height,
)
from .joblist import extract_links
from .pages import (
    CompressPage,
    HistoryPage,
    PlaylistsPage,
    SchedulerPage,
    SettingsPage,
    SitesLogsPage,
)
from .playlist_dialog import PlaylistDialog, duration_text
from .reveal import select_file
from .river.course import headline
from .saved_card import SavedCard, short
from .service import FINISHED, AppService
from .stage import NowPage, Shore
from .torrent_dialog import TorrentDialog
from .widgets import FlowLayout, JobInspectorDrawer

NAME, SIZE, PROGRESS, SPEED, ETA, STATUS, ADDED = range(7)
HEADINGS = ("Name", "Size", "Progress", "Speed", "ETA", "Status", "Added")
WIDTHS = (280, 100, 230, 100, 70, 160, 100)
COMPACT_HIDDEN_COLUMNS = (SIZE, ETA, ADDED)
SORT_COLUMNS = {NAME: "name", SIZE: "size", ADDED: "added"}
CHIPS = (("all", "All"), ("active", "Active"), ("done", "Done"), ("failed", "Failed"))
RANK = Qt.ItemDataRole.UserRole + 1  # a row's place in the chosen order
FILE_POLL = 2.0  # seconds between looks at the disk (polling: no dependency, works on any mount)
STEPS = 1000  # progress bar resolution; byte counts would overflow its 32-bit range
COMPACT_BREAKPOINT = 900
DETAILS_ROOM = 1420  # below this window width, the open details leave no room for every column

RIVER_PAGES = ("downloads", "history")  # they have a place on the river line
MENU_PAGES = (  # the others are reached from the button beside it
    ("playlists", "Playlists"),
    ("compress", "Compress"),
    ("sites", "Sites"),
    ("scheduler", "Schedule"),
    ("settings", "Settings"),
)
SPEED_PRESET_LABELS = (("quiet", "Quiet"), ("half", "Half"), ("full", "Full"))

TORRENT_NOTICES = {
    "torrent_on": "Torrent mode on ✓",
    "torrent_off": "Torrent mode off ✓",
    "torrent_paused": "Torrent mode paused: Underpass disconnected",
}
# in a narrow or low window there is only the strip along the bottom for a notice
SMALL_TOAST = "QLabel { padding: 5px 8px; border-radius: 13px; font-size: 13px; }"
PAUSABLE = {"queued", "running"}
RESUMABLE = {"paused", "failed"}
WAITING = {"queued", "paused", "failed"}  # what "Download this first" applies to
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


def _repolish(widget: QWidget) -> None:
    style = widget.style()
    style.unpolish(widget)
    style.polish(widget)
    widget.update()


def _format_free_disk(path: str | os.PathLike[str]) -> str:
    target = str(path)
    while target and not os.path.exists(target):
        parent = os.path.dirname(target)
        if parent == target:
            break
        target = parent
    try:
        free = shutil.disk_usage(target or "/").free
        return f"{human(free)} free"
    except OSError:
        return ""


class _Bar(QProgressBar):
    """A flat bar with a sheen that sweeps across it while the download runs.

    Painted by hand so the sheen can move; the text is never shown.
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
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        track = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        radius = 0.0
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(p.elevated))
        painter.drawRoundedRect(track, radius, radius)
        if self.maximum() > 0 and self.value() <= self.minimum():
            painter.end()
            return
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
        painter.setBrush(QColor(base))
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


class _Style(QProxyStyle):
    """Fusion without underlined letters (they were cut off); the Alt shortcuts stay."""

    def styleHint(self, hint, option=None, widget=None, returnData=None):
        if hint == QStyle.StyleHint.SH_UnderlineShortcut:
            return 0
        return super().styleHint(hint, option, widget, returnData)


def apply_palette(app: QApplication, palette: theme.Palette | None = None) -> None:
    """Style the whole application from a palette (default: the active one)."""
    from PySide6.QtGui import QPalette

    look = palette or theme.current()
    theme.load_fonts()
    sheet = theme.stylesheet(look)
    if app.property("_grabbit_palette") == look.name and app.styleSheet() == sheet:
        return
    app.setProperty("_grabbit_palette", look.name)
    if not app.property("_grabbit_style"):  # once: replacing a style in use crashes Qt
        app.setProperty("_grabbit_style", True)
        app.setStyle(_Style("Fusion"))
    qt = QPalette()
    Role = QPalette.ColorRole
    for role, color in {
        Role.Window: look.surface,
        Role.WindowText: look.text,
        Role.Base: look.bg,
        Role.AlternateBase: look.surface,
        Role.Text: look.text,
        Role.PlaceholderText: look.muted,
        Role.Button: look.elevated,
        Role.ButtonText: look.text,
        Role.ToolTipBase: look.surface,
        Role.ToolTipText: look.text,
        Role.Highlight: look.accent,
        Role.HighlightedText: look.on_accent,
        Role.Link: look.accent_ink,
    }.items():
        qt.setColor(role, QColor(color))
    for role in (Role.WindowText, Role.Text, Role.ButtonText):
        qt.setColor(QPalette.ColorGroup.Disabled, role, QColor(look.muted))
    app.setPalette(qt)
    app.setStyleSheet(sheet)
    art.repaint_icons()


class _Ground(QWidget):
    """The window's inside. It tells the window when it has a new size to lay out."""

    def __init__(self, arrange):
        super().__init__()
        self._arrange = weakref.WeakMethod(arrange)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if arrange := self._arrange():
            arrange()


CLIP_REOFFER = 60.0  # seconds before a dismissed copied link may be offered again


class MainWindow(QMainWindow):
    closed = Signal()
    notify = Signal(str, str)  # title, text: something the user may be waiting for

    PAGES = {
        "downloads": 0,
        "queue": 0,
        "history": 1,
        "playlists": 2,
        "compress": 3,
        "sites": 4,
        "scheduler": 5,
        "settings": 6,
    }

    def __init__(self, service: AppService):
        super().__init__()
        service.show_qualities = weakref.WeakMethod(self._ask_page_quality)
        self.service = service
        self.events: dict[int, Event] = {}  # latest per job, for speed and ETA
        self.statuses: dict[int, str] = {}
        self._drawn: dict[int, tuple] = {}  # what each row shows, to redraw only changes
        self.missing: set[int] = set()  # finished jobs whose file is gone from the disk
        self.ytdlp_ids: set[int] = set()  # failed jobs yt-dlp can be offered for
        self.close_to_tray = False  # set once there is a tray icon to bring the window back
        self._quitting = False
        self._seen: dict[int, str] | None = None  # statuses at the last refresh
        self._done_ids: set[int] | None = None  # done job ids at the last refresh
        self._tasks: set[asyncio.Task] = set()
        self.view = service.settings.view
        self.network = None  # a QNetworkInformation, where the system has one
        self.held = False
        self.finished_notice: int | None = None  # the job the latest notification is about
        self.notify.connect(self._forget_notice)  # first, so it runs before the notice shows
        self.saved_card: SavedCard | None = None  # made for the first taken-over download
        self.listings: set[asyncio.Task] = set()  # playlists being listed
        self._compact = False
        self.pictures = pictures.of(service)
        self.pictures.changed.connect(self._picture_found)
        self._jobs: list[Job] = []  # as of the last refresh
        self._logged: dict[int, tuple] | None = None  # what the log has already said
        self.focus_id = 0  # the download looked at closely
        self._typed_quality: int | None = None  # chosen for the links in the field
        self._typed = ""  # what the field held when its links were last looked at
        self._lookup: asyncio.Task | None = None  # asks the page of the typed link
        self._looked_up: dict[str, playlist.Playlist] = {}  # and what it said
        self._added: list[int] = []  # to say where they stand in line
        self._say_added = QTimer(self)
        self._say_added.setSingleShot(True)
        self._say_added.setInterval(1200)
        self._say_added.timeout.connect(self._tell_added)
        self._disk_checked = 0.0
        self._disk = ""

        self.setWindowTitle("Grabbit")
        self.resize(1180, 740)
        self.setMinimumSize(560, 420)

        self.table = QTableWidget(0, len(HEADINGS))
        self.table.setHorizontalHeaderLabels(HEADINGS)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.table.setShowGrid(False)
        self.table.setTabKeyNavigation(False)
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(theme.ROW_HEIGHT)
        header = self.table.horizontalHeader()
        for column, width in enumerate(WIDTHS):
            self.table.setColumnWidth(column, width)
        header.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        header.setSortIndicatorShown(True)
        header.sectionClicked.connect(self._sort_by)
        self.table.itemSelectionChanged.connect(self._update_actions)

        self.inspector = JobInspectorDrawer()
        self.inspector.hide()
        self.inspector.closed.connect(self._close_inspector)
        self.inspector.retry_requested.connect(self._inspector_retry)
        self.inspector.toggle_requested.connect(self._inspector_toggle)

        self.now = NowPage(service, self.pictures)
        self.list_view = QWidget()
        self.list_view.setObjectName("page")
        dl_outer = QHBoxLayout(self.list_view)
        dl_outer.setContentsMargins(0, 0, 0, 0)
        dl_outer.setSpacing(0)
        dl_main = QWidget()
        self._list_layout = layout = QVBoxLayout(dl_main)
        layout.setContentsMargins(theme.MARGIN - 10, 6, theme.MARGIN - 10, 6)
        layout.setSpacing(0)
        layout.addWidget(self._filter_bar())
        layout.addWidget(self.table, 1)
        self.river_preview = QWidget()
        self.river_preview.setObjectName("page")
        self.river_preview.setMinimumWidth(250)
        self.river_preview.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.list_river_layout = QVBoxLayout(self.river_preview)
        self.list_river_layout.setContentsMargins(0, 0, 0, 0)
        self.river_preview_label = QLabel("LIVE QUEUE")
        self.river_preview_label.setObjectName("sectionLabel")
        self.river_preview_label.setContentsMargins(12, 8, 12, 4)
        self.list_river_layout.addWidget(self.river_preview_label)
        dl_outer.addWidget(dl_main, 3)
        dl_outer.addWidget(self.river_preview, 2)
        dl_outer.addWidget(self.inspector)
        self.river_preview.hide()
        self.downloads = QStackedWidget()
        self.downloads.addWidget(self.now)
        self.downloads.addWidget(self.list_view)

        self.history = HistoryPage(service)
        self.playlists_page = PlaylistsPage(service)
        self.compress_page = CompressPage(service)
        self.sites_page = SitesLogsPage(service)
        self.scheduler = SchedulerPage(service)
        self.settings_page = SettingsPage(service)
        self.playlists_page.retry_failed_requested.connect(self._retry_failed)
        self.playlists_page.retry_requested.connect(self._retry_these)
        self.playlists_page.list_requested.connect(self._list_playlist)
        for page in (self.history, self.playlists_page):
            page.chosen.connect(self.focus_job)
            page.menu.connect(self._stage_menu)
        self.history.clear_requested.connect(self._clear_completed)
        self.history.folder_requested.connect(self._stage_folder)
        self.history.again_requested.connect(self._stage_toggle)
        self.history.remove_requested.connect(self._stage_remove)
        self.sites_page.order_changed.connect(self.refresh)
        self.sites_page.only_requested.connect(self._only_site)
        self.sites_page.others_requested.connect(self._other_sites)

        self.pages = QStackedWidget()
        for page in (
            self.downloads,
            self.history,
            self.playlists_page,
            self.compress_page,
            self.sites_page,
            self.scheduler,
            self.settings_page,
        ):
            # Ignored: a tall page must not keep the window from being made short.
            page.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
            self.pages.addWidget(page)

        self.backdrop = central = _Ground(self._lay_out)
        central.setObjectName("page")
        self.pages.setParent(central)
        self.shore = self.top_bar = Shore(central)
        self.shore.line.chosen.connect(self._place_chosen)
        self.shore.all_btn.clicked.connect(self._toggle_all)
        self.shore.tune.clicked.connect(self._open_menu)
        self.all_btn = self.shore.all_btn
        self.quick_url = self.shore.link
        self.quick_url.textChanged.connect(self._link_typed)
        self.quick_url.returnPressed.connect(self._quick_add)
        self.setCentralWidget(central)
        self.toast = QLabel(central)  # short news, over whatever is on
        self.toast.setObjectName("toast")
        self.toast.setTextFormat(Qt.TextFormat.PlainText)
        self.toast.hide()
        self.statusBar().hide()  # it still times the messages; the toast shows them
        self.statusBar().messageChanged.connect(self._show_toast)
        self._players: list = []
        self._offered: int | None = None
        self.watch_pill = QPushButton(central)
        self.watch_pill.setObjectName("accentBtn")
        self.watch_pill.setCursor(Qt.CursorShape.PointingHandCursor)
        self.watch_pill.setAutoDefault(False)
        self.watch_pill.clicked.connect(self._watch_offered)
        self.watch_pill.hide()

        now = self.now
        now.toggle.connect(self._stage_toggle)
        now.menu.connect(self._stage_menu)
        now.first.connect(self._river_first)
        now.move.connect(self._river_move)
        now.remove.connect(self._stage_remove)
        now.clear.connect(self._clear_waiting)
        now.shuffle.connect(self._shuffle_waiting)
        now.library.connect(self._to_library)
        now.listing.connect(self._river_list)
        now.to_link.connect(self._to_link)
        now.submitted.connect(self._quick_add)
        now.picked.connect(self._quality_picked)
        now.dropped.connect(self._drop_links)
        now.options.connect(self._link_options)
        now.playlist.connect(self._link_playlist)
        now.looked.connect(self._looked_at)
        now.wanted.connect(self._pictures_wanted)
        now.travelled.connect(self.shore.line.set_along)
        now.answered.connect(self._answered)
        now.trouble.connect(self._river_failed)

        self.pages.setCurrentIndex(self.PAGES["downloads"])

        self.setAcceptDrops(True)
        self._pending_links: list[str] = []  # copied links waiting for a click on the notice
        self._clip_seen: dict[str, float] = {}  # link -> when it was last offered
        self._own_copy: str | None = None
        self._applied_theme = ""
        self.palette_dialog: CommandPalette | None = None
        self.summary = QLabel()
        self.summary.setTextFormat(Qt.TextFormat.PlainText)
        self.active_first = QCheckBox("Active first")
        self.active_first.setShortcut(QKeySequence("Alt+F"))  # no underlined letter
        self.active_first.setChecked(self.view.active_first)
        self.active_first.toggled.connect(self._filtered)

        # Handlers are bound methods, never lambdas: a closure over self would keep the window
        # alive for ever, and Qt then crashes while tearing it down at exit.
        def action(text: str, shortcut: str, handler, menu=None) -> QAction:
            created = QAction(text, self)
            created.setShortcut(QKeySequence(shortcut))
            created.setToolTip(f"{text} ({shortcut})" if shortcut else text)
            created.triggered.connect(handler)
            if menu is not None:
                menu.addAction(created)
            self.addAction(created)  # the shortcut works while its menu is closed
            return created

        self.add_action = action("+ Add", "Ctrl+N", self._add)
        self.batch_action = action("Paste links", "Ctrl+Shift+N", self._add_many)
        self.playlist_action = action("Playlist", "Ctrl+L", self._add_playlist)
        self.pause_action = action("Pause", "Ctrl+P", self._pause)
        self.resume_action = action("Resume", "Ctrl+R", self._resume)
        self.first_action = action("Download this first", "Ctrl+Shift+F", self._go_first)
        self.cancel_action = action(
            "Cancel", "Ctrl+Shift+K", self._cancel
        )  # Ctrl+K opens the palette
        self.remove_action = action("Remove", "Del", self._remove)
        self.profile_box = QComboBox()
        self.profile_box.setAccessibleName("Speed profile")
        self.profile_box.setToolTip("Speed limit")
        self.profile_box.activated.connect(self._profile_chosen)
        self.palette_action = action("Commands", "Ctrl+K", self.open_palette)
        self.inspector_action = action("Inspector", "Ctrl+I", self.toggle_inspector)
        self.more = more = QMenu(self)
        self.play_action = action("Watch now", "", self._watch_selected, more)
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
        self.edit_settings_action = action("Edit download settings…", "", self._edit_settings, more)
        self.ytdlp_action = action("Use yt-dlp", "Ctrl+Y", self._use_ytdlp, more)
        more.addSeparator()
        self.toggle_selected_action = action(
            "Pause/Resume selected", "", self._toggle_selected, more
        )
        self.only_site_action = action("Resume only this site", "", self._resume_only_site, more)
        self.other_sites_action = action(
            "Pause all except this site", "", self._pause_except_site, more
        )
        self.gate_action = action("Only this site", "", self._pause_other_sites, more)
        self.clear_gate_action = action("Allow all sites", "", self._clear_only_site, more)
        more.addSeparator()
        self.pause_all_action = action("Pause all", "", self._pause_all, more)
        self.resume_all_action = action("Resume all", "", self._resume_all, more)
        self.clear_action = action("Clear completed…", "", self._clear_completed, more)
        self.watch_action = action("Watch clipboard", "", self._watch_toggled, more)
        self.watch_action.setCheckable(True)
        self.watch_action.setChecked(service.settings.clipboard_watch)
        QApplication.clipboard().dataChanged.connect(self._clipboard_changed)
        QApplication.styleHints().colorSchemeChanged.connect(self._apply_theme)
        self._fill_list_row()
        self.table.cellDoubleClicked.connect(self._double_clicked)
        self.table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._context_menu)
        self.settings_action = action("Settings", "Ctrl+,", self._settings)
        self.list_action = action("Show as a list", "Ctrl+J", self.toggle_list)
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
        self._update_disk_pill(force=True)
        self._apply_responsive(self.width())
        self.quick_url.setFocus()

    def _filter_bar(self) -> QWidget:
        """Three compact rows: what to do, which rows to show, and how the queue runs."""
        container = QWidget()
        outer = QVBoxLayout(container)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        rows = []
        for _ in range(3):
            row = QWidget()
            rows.append(FlowLayout(row, margin=0, spacing=8))
            rows[-1].setContentsMargins(10, 4, 10, 4)
            outer.addWidget(row)
        self.list_row, flow, self.queue_row = rows
        self.chips = QButtonGroup(self)
        self.chip: dict[str, QPushButton] = {}
        for key, label in CHIPS:
            chip = QPushButton(label)
            chip.setObjectName("chip")
            chip.setCheckable(True)
            chip.setAutoDefault(False)
            chip.setFocusPolicy(Qt.FocusPolicy.TabFocus)  # no ring after a mouse click
            chip.setProperty("tight", True)
            chip.setProperty("status", key)
            chip.setChecked(key == self.view.status)
            self.chips.addButton(chip)
            self.chip[key] = chip
            flow.addWidget(chip)
        self.type_box = QComboBox()
        self.type_box.setAccessibleName("Type")
        self.type_box.addItem("All types", "")
        for kind in joblist.TYPES:
            self.type_box.addItem(kind, kind)
        self.type_box.setCurrentIndex(self.type_box.findData(self.view.type))
        self.site_box = QComboBox()
        self.site_box.setAccessibleName("Site")
        self.site_box.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        self._fill_sites([self.view.site] if self.view.site else [])
        self.search = QLineEdit()
        self.search.setAccessibleName("Search")
        self.search.setPlaceholderText("Search title or link")
        self.search.setClearButtonEnabled(True)
        self.search.setMinimumWidth(150)
        self.search.setMaximumWidth(220)
        self.queue_state_box = QComboBox()
        self.queue_state_box.setAccessibleName("Queue status")
        self.queue_state_box.addItem("Any status", "")
        for label, key in (
            ("Queued", "queued"),
            ("Paused", "paused"),
            ("Failed", "failed"),
            ("Needs browser link", "needs-link"),
        ):
            self.queue_state_box.addItem(label, key)
        for widget in (self.type_box, self.site_box):
            flow.addWidget(widget)
        self.pause_site_btn = QPushButton("Pause")
        self.pause_site_btn.setToolTip("Pause this site, including new queued jobs")
        self.pause_site_btn.clicked.connect(self._pause_current_site)
        self.resume_site_btn = QPushButton("Resume")
        self.resume_site_btn.setToolTip("Resume this site; manual pauses remain")
        self.resume_site_btn.clicked.connect(self._resume_current_site)
        self.only_site_btn = QPushButton("Only site")
        self.only_site_btn.setToolTip("Only this site can download until cleared")
        self.only_site_btn.clicked.connect(self._toggle_only_site)
        for button in (self.pause_site_btn, self.resume_site_btn, self.only_site_btn):
            button.setAutoDefault(False)
            button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
            flow.addWidget(button)
        flow.addWidget(self.search)
        self.chips.buttonClicked.connect(self._filtered)
        self.type_box.currentIndexChanged.connect(self._filtered)
        self.site_box.currentIndexChanged.connect(self._filtered)
        self.search.textChanged.connect(self._filtered)
        self.queue_state_box.currentIndexChanged.connect(self._filtered)
        return container

    def _fill_list_row(self) -> None:
        """The list's buttons run the same actions as the menus and shortcuts."""
        back = QPushButton("Back to the river")
        back.setObjectName("accentBtn")
        back.clicked.connect(self.toggle_list)
        self.list_row.addWidget(back)
        for action in (
            self.add_action,
            self.batch_action,
            self.pause_action,
            self.resume_action,
            self.cancel_action,
            self.remove_action,
        ):
            button = QToolButton()
            button.setDefaultAction(action)
            self.list_row.addWidget(button)
        more_button = QToolButton()
        more_button.setText("More")
        more_button.setMenu(self.more)
        more_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.list_row.addWidget(more_button)
        self.select_filtered_btn = QPushButton("Select filtered")
        self.select_filtered_btn.clicked.connect(self._select_filtered)
        self.clear_selection_btn = QPushButton("Clear selection")
        self.clear_selection_btn.clicked.connect(self.table.clearSelection)
        self.retry_selected_btn = QPushButton("Retry selected")
        self.retry_selected_btn.clicked.connect(self._retry_selected)
        self.selection_summary = QLabel("0 selected")
        self.move_button = QToolButton()
        self.move_button.setText("Move")
        self.move_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        move_menu = QMenu(self.move_button)
        self.reorder_actions = []
        for label, direction in (
            ("Top", "top"),
            ("Up", "up"),
            ("Down", "down"),
            ("Bottom", "bottom"),
        ):
            action = move_menu.addAction(label)
            action.setData(direction)
            action.triggered.connect(self._reorder_triggered)
            self.reorder_actions.append(action)
        self.move_button.setMenu(move_menu)
        for button in (
            self.select_filtered_btn,
            self.clear_selection_btn,
            self.retry_selected_btn,
            self.move_button,
            self.selection_summary,
        ):
            if isinstance(button, QPushButton):
                button.setAutoDefault(False)
            button.setProperty("tight", True)
            self.list_row.addWidget(button)
        self.inspector_btn = QPushButton("Details")
        self.inspector_btn.setCheckable(True)
        self.inspector_btn.setToolTip("Details of the picked download (Ctrl+I)")
        self.inspector_btn.toggled.connect(self.set_inspector_visible)
        for button in (back, self.inspector_btn):
            button.setAutoDefault(False)
            button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        for widget in (
            self.profile_box,
            self.active_first,
            self.summary,
            self.inspector_btn,
            self.queue_state_box,
        ):
            self.queue_row.addWidget(widget)

    # --- responsive layout & overlays

    def setVisible(self, visible: bool) -> None:  # noqa: N802
        if visible:
            self.now.load()
        super().setVisible(visible)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._apply_responsive(event.size().width())

    def _lay_out(self) -> None:
        """The river takes the whole window, under the shore; every other page starts below."""
        size = self.backdrop.size()
        high = self.shore.arrange(size.width(), size.height())
        self.now.river.top = high if self._on_stage() else 0
        top = 0 if self._on_stage() else high
        self.pages.setGeometry(0, top, size.width(), size.height() - top)
        self.shore.raise_()
        for sheet in self.backdrop.findChildren(TorrentDialog):
            sheet.setGeometry(self.backdrop.rect())
            sheet.raise_()
        self._place_toast()
        self._place_watch()

    def _apply_responsive(self, width: int) -> None:
        self._compact = compact = width < COMPACT_BREAKPOINT
        margin = 16 if compact else theme.MARGIN
        head = [self.list_row.itemAt(i).widget() for i in range(self.list_row.count())]
        for button in head:
            if button.property("tight") != compact:
                button.setProperty("tight", compact)
                _repolish(button)
        self._list_layout.setContentsMargins(margin - 10, 6, margin - 10, 6)
        self.inspector.setFixedWidth(270 if compact else 320)
        if self.downloads.currentWidget() is self.list_view:
            self.river_preview.setVisible(
                width >= 900 and (self.inspector.isHidden() or width >= 1500)
            )
        self._fit_columns(width)
        self._place_toast()

    def _fit_columns(self, width: int) -> None:
        """A narrow table, also beside the open details, keeps only the columns that matter."""
        narrow = self._compact or (not self.inspector.isHidden() and width < DETAILS_ROOM)
        for column in COMPACT_HIDDEN_COLUMNS:
            self.table.setColumnHidden(column, narrow)

    def _show_toast(self, text: str) -> None:
        self.toast.setText(text)
        self.toast.setVisible(bool(text))
        self._place_toast()
        self._place_watch()

    def _place_toast(self) -> None:
        """A notice stands where nothing else does: beside the buttons if the shore has room,
        else in a free corner of the river or along the bottom edge."""
        if not self.toast.text():
            return
        shore, toast = self.top_bar, self.toast
        width, height = self.backdrop.width(), self.backdrop.height()
        sheet = SMALL_TOAST if shore.small else ""
        if toast.styleSheet() != sheet:
            toast.setStyleSheet(sheet)
            toast.ensurePolished()
        toast.setWordWrap(False)
        size = toast.sizeHint()

        def fit(room: int) -> None:
            if size.width() > room:
                toast.setWordWrap(True)
                size.setWidth(room)
                size.setHeight(toast.heightForWidth(room))

        stage = self._on_stage()
        if not shore.small:
            left, right = shore.line.geometry().right() + 16, shore.all_btn.x() - 16
            if size.width() <= right - left:
                x = right - size.width()
                y = shore.all_btn.geometry().center().y() - size.height() // 2
            elif stage:  # open water under the link field, above the first spring
                x, y = shore.link.x(), shore.height() + 4
                fit(max(shore.link.width(), 240))
            else:
                fit(width - 48)
                x, y = (width - size.width()) // 2, height - size.height() - 12
        else:
            # on the river, between "N waiting" at the left and the column of downloads
            column = min(420, max(228, round(width * 0.44)))
            if self.now.state.get("closer"):
                column = min(420, round(width * 0.5))
            left, right = 136, width - 12 - column - 4
            if not stage or right - left < 110:
                left, right = 12, width - 12
            fit(right - left)
            x = left + (right - left - size.width()) // 2
            y = height - size.height() - 4
        toast.setGeometry(x, y, size.width(), size.height())
        toast.raise_()

    def toggle_inspector(self) -> None:
        self.set_inspector_visible(not self.inspector.isVisible())

    def set_inspector_visible(self, visible: bool) -> None:
        self.inspector.setVisible(visible)
        self._fit_columns(self.width())
        if self.inspector_btn.isChecked() != visible:
            self.inspector_btn.blockSignals(True)
            self.inspector_btn.setChecked(visible)
            self.inspector_btn.blockSignals(False)
        if visible:
            self._update_inspector()

    def _close_inspector(self) -> None:
        self.set_inspector_visible(False)

    def _toggle_all(self) -> None:
        if self._all(PAUSABLE):
            self._pause_all()
        else:
            self._resume_all()

    # --- the Now page

    def toggle_list(self) -> None:
        """Between the big picture and the list of every download."""
        self.show_list(self.downloads.currentWidget() is self.now)

    def show_list(self, on: bool) -> None:
        self.pages.setCurrentIndex(self.PAGES["downloads"])
        self.downloads.setCurrentWidget(self.list_view if on else self.now)
        self._move_river_preview(on)
        if on:
            # The expanded Waiting page has its own table; the live river stays in its
            # speed view, not its full-width Waiting scene (which clips in this panel).
            self.now.go(1)
        self._light()
        if on:
            self.refresh()
            self.table.setFocus()
        self._refresh_now()
        if on:
            self.shore.line.snap(0)
        self.now._wake()

    def _move_river_preview(self, visible: bool) -> None:
        """Show the actual live river beside the list, reusing its renderer and state."""
        self.now.river.embedded = visible
        glass = self.now.glass
        if glass is None:
            self.river_preview.setVisible(visible and self.width() >= 900)
            return
        if visible:
            if glass.parentWidget() is self.now:
                self.now.layout().removeWidget(glass)
                self.list_river_layout.addWidget(glass, 1)
            self.river_preview.setVisible(self.width() >= 900)
        else:
            if glass.parentWidget() is self.river_preview:
                self.list_river_layout.removeWidget(glass)
                self.now.layout().addWidget(glass)
            self.river_preview.hide()

    def _on_stage(self) -> bool:
        return self.pages.currentIndex() == 0 and self.downloads.currentWidget() is self.now

    def _light(self) -> None:
        """The page changed: give it its room, and show on the river line where that is."""
        self._lay_out()
        line, page = self.shore.line, self.pages.currentIndex()
        if self._on_stage():
            line.travel(self.now.river.place)
        elif page == self.PAGES["downloads"] and self.downloads.currentWidget() is self.list_view:
            line.snap(0)  # Waiting is active while its expanded queue manager is open.
        elif page == self.PAGES["history"]:
            line.travel(2)
        else:
            line.set_along(None)

    def focus_job(self, job_id: int) -> None:
        """Look at a download closely, where it is: on the river, or in the library."""
        if self.statuses.get(job_id) == "done":
            self.show_page("history")
            self.history.show_look(job_id)
            return
        if self.quick_url.text():
            self.quick_url.clear()
        if not self._on_stage():
            self.show_list(False)
        self.focus_id = job_id
        self.now.look_at(job_id)
        self._refresh_now()

    def _looked_at(self, job_id: int) -> None:
        self.focus_id = job_id
        self._refresh_now()

    def _picture_found(self, job_id: int) -> None:
        self._refresh_now()

    def _pictures_wanted(self, ids: tuple) -> None:
        """Only what can be looked at right now is worth a picture."""
        by_id = {job.id: job for job in self._jobs}
        for job_id in ids:
            if job := by_id.get(job_id):
                self.pictures.want(job)

    def _refresh_now(self) -> None:
        """Bring the river and the shore up to date."""
        now = self.now
        now.course.metered = self.held
        Reach = QNetworkInformation.Reachability
        now.course.online = not (
            self.network
            and hasattr(self.network, "reachability")
            and self.network.reachability() == Reach.Disconnected
        )
        now.set_look()
        now.show_state(self._jobs, self.events)
        state = now.state
        self.focus_id = now.course.closer_id
        self._pictures_wanted(tuple(now.course.shown))
        self.shore.set_busy(any(status in PAUSABLE for status in self.statuses.values()))
        self.all_btn.setEnabled(self.shore.busy or "paused" in self.statuses.values())
        stops = self.shore.line.stops
        waiting = state["waiting"]
        stops["waiting"].set_count(f"{waiting:,}" if waiting else "")
        running = f"{state['number']} {state['numberUnit']}" if state["run"] else ""
        stops["downloads"].set_count("" if self._on_stage() else running)
        done = sum(status == "done" for status in self.statuses.values())
        stops["history"].set_count(f"{done:,}" if done else "")

    # --- what the river asks for

    def _place_chosen(self, key: str) -> None:
        if key == "history":
            self.show_page(key)
            return
        if key == "waiting":
            if not self._on_stage():
                self.show_page("downloads")
            self.show_list(True)
            self.shore.line.snap(0)
            self.table.setFocus()
            return
        if not self._on_stage():
            self.show_page("downloads")
            self.show_list(False)
        self.now.go(1)
        self.shore.line.snap(1)
        self.now.setFocus()

    def _to_library(self) -> None:
        self.show_page("history")

    def _to_link(self, text: str) -> None:
        self.quick_url.setFocus()
        if links := extract_links(text):
            self.quick_url.setText(" ".join(links))
        self.quick_url.selectAll()

    def _river_first(self, job_id: int) -> None:
        self._start(self.service.manager.go_first, [job_id])

    def _river_move(self, job_id: int, place: int) -> None:
        """Put a waiting download at a place in the line."""
        line = [job.id for job in self.now.course.line]
        if job_id not in line:
            return
        line.remove(job_id)
        line.insert(place, job_id)
        # only up to the place it moved to or came from: the rest keeps its order
        upto = max(place, [job.id for job in self.now.course.line].index(job_id)) + 1
        try:
            self.service.manager.line_up(line[:upto])
        except sqlite3.Error as error:
            self.statusBar().showMessage(printable(f"Could not move it: {error}"), 8000)
        self.refresh()

    def _shuffle_waiting(self) -> None:
        try:
            self.service.manager.shuffle()
        except sqlite3.Error as error:
            self.statusBar().showMessage(printable(f"Could not shuffle: {error}"), 8000)
        self.refresh()

    def _clear_waiting(self) -> None:
        ids = [job.id for job in self.now.course.line]
        if ids:
            count = (
                f"all {len(ids):,} waiting downloads" if len(ids) > 1 else "the waiting download"
            )
            self._ask_loss(self.service.remove, ids, f"Remove {count} from the list?")

    def _answered(self, key: str) -> None:
        if key == "refresh":
            self.refresh()
        elif key == "waiting":
            self.now.go(0)
        elif key.startswith("first"):
            self._river_first(int(key.removeprefix("first")))

    def _river_list(self) -> None:
        self.show_list(True)

    def _river_failed(self, why: str) -> None:
        """Whatever a graphics driver does, the downloads stay in reach."""
        self.statusBar().showMessage(why, 15000)
        self.show_list(True)

    def _open_menu(self) -> None:
        """Every other page and tool, from the button at the end of the shore."""
        menu = self.shore_menu()
        menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        button = self.shore.tune
        corner = button.mapToGlobal(QPoint(button.width(), button.height() + 6))
        menu.popup(corner - QPoint(menu.sizeHint().width(), 0))

    def shore_menu(self) -> QMenu:
        self._update_actions()
        menu = QMenu(self)
        here = self.pages.currentIndex()
        for key, label in MENU_PAGES:
            page = menu.addAction(label)
            page.setCheckable(True)
            page.setChecked(here == self.PAGES[key])
            page.triggered.connect(partial(self.show_page, key))
        menu.addSeparator()
        menu.addActions([self.add_action, self.batch_action, self.playlist_action])
        menu.addSeparator()
        for text, handler in (("Show as a list", self.show_list), ("Details", self.show_details)):
            view = menu.addAction(text)
            view.triggered.connect(partial(handler, True))
        menu.addAction(self.palette_action)
        menu.addSeparator()
        menu.addActions([self.pause_all_action, self.resume_all_action])
        retry = menu.addAction("Retry failed")
        retry.setEnabled("failed" in self.statuses.values())
        retry.triggered.connect(self._retry_failed)
        menu.addActions([self.clear_action, self.watch_action])
        speed = QMenu("Speed profile", menu)  # owned by the menu, gone with it
        menu.addMenu(speed)
        settings = self.service.manager.settings
        for profile in settings.profiles:
            item = speed.addAction(printable(profile.name))
            item.setCheckable(True)
            item.setChecked(profile.name == settings.active_profile)
            item.triggered.connect(partial(self.set_profile, profile.name))
        if self._disk:
            menu.addSeparator()
            menu.addAction(self._disk).setEnabled(False)
        return menu

    def show_details(self, on: bool = True) -> None:
        self.show_list(True)
        self.set_inspector_visible(on)

    def _parts(self, job: Job, share: float | None) -> tuple[tuple, tuple]:
        """Which parts of the file are on the disk, and where the connections' parts meet."""
        if job.status == "done":
            return art.WHOLE, ()
        if job.kind in ("file", "link") and job.size:
            segments = self.service.manager.segments(job.id)
            if segments and all(s.stop is not None for s in segments):
                marks = tuple(s.start / job.size for s in segments[1:])
                return art.runs(segments, job.size), marks
        return (((0.0, min(share, 1.0)),) if share else ()), ()

    def _stage_toggle(self, job_id: int) -> None:
        status = self.statuses.get(job_id)
        manager = self.service.manager
        if status in PAUSABLE:
            self._start(manager.pause, [job_id])
        elif status in RESUMABLE:
            self._start(manager.resume, [job_id])
        elif status == "done" and job_id not in self.missing:
            self._open_job(job_id)
        elif status in REPEATABLE:
            self._start(manager.redownload, [job_id])

    def _stage_menu(self, job_id: int, where) -> None:
        picked = self.history.wall.picked
        if self.sender() is self.history and job_id in picked and len(picked) > 1:
            self.history.send_menu(where)
            return
        self.select_job(job_id)
        self._popup(where)

    def _stage_folder(self, job_id: int) -> None:
        self.select_job(job_id)
        self._open_folder()

    def _stage_remove(self, job_id: int) -> None:
        self.select_job(job_id)
        self._remove()

    # --- what the other pages ask for

    def _list_playlist(self, url: str) -> None:
        self.open_playlist(url)

    def _retry_these(self, ids: list[int]) -> None:
        self._start(self.service.manager.resume, ids)

    def _only_site(self, host: str) -> None:
        self._start_coro(self._do_resume_only_site(host))

    def _other_sites(self, host: str) -> None:
        self._start_coro(self._do_pause_except_site(host))

    def _refresh_page(self, jobs: list[Job]) -> None:
        """Keep the page on screen current; the others catch up when they are opened."""
        page = self.pages.currentWidget()
        if page is self.history:
            self.history.sync(jobs)
        elif page is self.playlists_page:
            self.playlists_page.refresh(jobs)
        elif page is self.sites_page:
            self.sites_page.refresh()

    def _log_events(self, jobs: list[Job]) -> None:
        """Write what started, finished, failed or has to wait into the Sites page's log."""
        first = self._logged is None
        before = self._logged or {}
        busy_before = {site for _, busy, site in before.values() if busy}
        self._logged = {}
        said: set[str] = set()  # sites already reported busy at this look
        for job in jobs:
            busy = self.service.manager.rate_limit_wait(job) > 0
            site = joblist.site_of(job) or "direct"
            self._logged[job.id] = (job.status, busy, site)
            if first:
                continue
            was = before.get(job.id, ("", False, site))[0]
            if busy and site not in busy_before | said:
                said.add(site)
                self.sites_page.append_log(f"{site}: site busy, trying again shortly")
            if job.status == was:
                continue
            name = joblist.name(job)
            if job.status == "running":
                self.sites_page.append_log(f"{site}: started {name}")
            elif job.status == "done":
                self.sites_page.append_log(f"{site}: finished {name}")
            elif job.status == "failed":
                self.sites_page.append_log(f"{site}: failed {name} ({job.error})")

    # --- links typed into the field

    def _typed_links(self) -> list[str]:
        return extract_links(self.quick_url.text())

    def _link_typed(self, text: str) -> None:
        if is_magnet(text):
            self.quick_url.clear()
            self.open_torrent(text.strip())
            return
        if not text.strip():
            self._typed_quality = None
        elif not self._on_stage() or self.now.river.place != 1:
            self._place_chosen("downloads")
            self.quick_url.setFocus()
        self._show_typed()

    def _quality(self) -> int | None:
        """The height for the typed links, as the engine takes it (None: the best)."""
        if self._typed_quality is None:
            return self.service.settings.quality
        return None if self._typed_quality < 0 else self._typed_quality

    def _show_typed(self) -> None:
        """Say what the links in the field are, in a pool that wells up under it."""
        links = self._typed_links()
        chosen = self._quality()
        if self._lookup and links[:1] != [self._typed]:
            self._lookup.cancel()
            self._lookup = None
        if not links:
            self._typed = ""
            self.now.show_links({})
            return
        hosts = sorted({(urlsplit(link).hostname or "").removeprefix("www.") for link in links})
        known = [link for link in links if self.service.manager.find_duplicates(link)]
        why = f"Goes to {printable(str(self.service.settings.folder))}"
        if known and len(links) == 1:
            why = "You already have this one in your list."
        elif known:
            why = f"{len(known)} of these are already in your list."
        title = f"{len(links)} links" if len(links) > 1 else self._link_name(links[0])
        sub = printable(", ".join(hosts[:3]) + (" and more" if len(hosts) > 3 else ""))
        listing = self._looked_up.get(links[0]) if len(links) == 1 else None
        heights: set[int] = set()
        if listing and listing.entries and listing.single:
            entry = listing.entries[0]
            title = printable(entry.title) or title
            heights = {v[0] for v in entry.variants if v[0]}
            if entry.duration:
                sub = f"{duration_text(entry.duration)}, from {sub}"
        elif listing and listing.entries:
            title = printable(listing.title) or title
            sub = f"A playlist, from {sub}"
            why = "Download takes this one address. The playlist lets you choose from all of it."
        elif len(links) == 1 and self._worth_asking(links[0]):
            sub = f"Asking {sub} about it"
            self._ask(links[0])
        pool, on = theme.pool_for(hosts[0])
        plain = all(link_kind(link) == "file" and not self._is_media(link) for link in links)
        self.now.show_links(
            {
                "links": len(links),
                "title": printable(title),
                "sub": sub,
                "why": why,
                "site": hosts[0],
                "pool": pool,
                "on": on,
                "tones": theme.tones_for(hosts[0]),
                "qualities": [] if plain else self.now.qualities(QUALITIES, heights),
                "chosen": -1 if chosen is None else chosen,
                "isList": bool(listing and not listing.single and len(listing.entries) > 0),
                "label": f"Download all {len(links)}" if len(links) > 1 else "Download",
            }
        )

    @staticmethod
    def _is_media(link: str) -> bool:
        return category(filename_from(None, link)) in ("Video", "Audio")

    def _worth_asking(self, link: str) -> bool:
        """Whether a page is asked what it offers while its link is still in the field."""
        return (
            link_kind(link) == "link"
            and link not in self._looked_up
            and self.pictures.network
            and not self.held
            and self.isVisible()
        )

    def _ask(self, link: str) -> None:
        if self._lookup and not self._lookup.done():
            return
        self._typed = link
        try:
            self._lookup = asyncio.get_running_loop().create_task(self._look_up(link))
        except RuntimeError:  # no event loop, as in a test
            self._lookup = None

    async def _look_up(self, link: str) -> None:
        manager = self.service.manager
        await asyncio.sleep(0.6)  # the link may still be growing
        found = playlist.Playlist("", [], False)
        try:
            found = await playlist.list_playlist(
                link, 1, browser=manager.cookies_from_browser, cookies_file=manager.cookies_file
            )
        except playlist.PlaylistError as error:
            log.info("nothing to say about the typed link: %s", error)
        except (OSError, ValueError):
            log.info("could not ask about the typed link", exc_info=True)
        self._looked_up[link] = found
        while len(self._looked_up) > 20:
            self._looked_up.pop(next(iter(self._looked_up)))
        self._lookup = None
        if self._typed_links() == [link]:
            self._show_typed()

    @staticmethod
    def _link_name(link: str) -> str:
        name = os.path.splitext(filename_from(None, link))[0].replace("_", " ").replace("-", " ")
        return name if len(name) > 3 and link_kind(link) != "link" else "Ready to download"

    def _quality_picked(self, value: int) -> None:
        self._typed_quality = value
        self._show_typed()

    def _drop_links(self) -> None:
        self.quick_url.clear()
        self.quick_url.setFocus()

    def _link_options(self) -> None:
        dialog = AddDialog(self.service, self)
        dialog.url.setPlainText("\n".join(self._typed_links()))
        value = self._quality()
        at = dialog.quality.findData(-1 if value is None else value)
        dialog.quality.setCurrentIndex(max(0, at))
        dialog.accepted.connect(self.quick_url.clear)
        self._present(dialog)

    def _link_playlist(self) -> None:
        links = self._typed_links()
        self.quick_url.clear()
        if links:
            self.open_playlist(links[0])

    def _update_inspector(self) -> None:
        selected = self._selected()
        if not selected:
            self.inspector.set_job(None)
            return
        job_id = selected[0]
        try:
            job = self.service.manager.get(job_id)
        except KeyError:
            self.inspector.set_job(None)
            return
        event = self.events.get(job.id)
        live = event if event and event.status == job.status == "running" else None
        downloaded = live.downloaded if live else job.downloaded
        ratio = percent(downloaded, job.size, job.status)
        wait = self.service.manager.rate_limit_wait(job)
        pacing = f"Site busy, trying again in {int(wait + 0.99)} s" if wait > 0 else ""
        filled, marks = self._parts(job, ratio)
        self.inspector.set_job(
            {
                "id": job.id,
                "title": printable(joblist.name(job)),
                "site": joblist.site_of(job),
                "status": job.status,
                "speed": f"{human(live.speed)}/s" if live and live.speed > 0 else "",
                "progress": int(100 * min(ratio or 0, 1)),
                "url": job.page_url or job.url,
                "pacing": pacing,
                "filled": filled,
                "marks": marks,
                "error": printable(job.error) if job.error else "",
            }
        )

    def _inspector_retry(self, job_id: int) -> None:
        if job_id <= 0 or job_id not in self.statuses:
            return
        status = self.statuses.get(job_id)
        if status in RESUMABLE:
            self._start(self.service.manager.resume, [job_id])
        elif status in REPEATABLE:
            self._start(self.service.manager.redownload, [job_id])

    def _inspector_toggle(self, job_id: int) -> None:
        if job_id <= 0 or job_id not in self.statuses:
            return
        status = self.statuses.get(job_id)
        if status in PAUSABLE:
            self._start(self.service.manager.pause, [job_id])
        elif status in RESUMABLE:
            self._start(self.service.manager.resume, [job_id])

    # --- quick-add, speed presets, disk telemetry, site priority controls

    # --- watching a torrent's video while it downloads

    def _watchable(self, job_id: int) -> bool:
        return any(video.ready for video in self.service.manager.videos(job_id))

    def _watch_selected(self) -> None:
        for job_id in self._selected({"running", "done"}):
            self.watch_job(job_id)
            return

    def _watch_offered(self) -> None:
        if self._offered is not None:
            self.watch_job(self._offered)

    def watch_job(self, job_id: int) -> None:
        for window in self._players:
            if window.job_id == job_id:
                window.show()
                window.raise_()
                window.activateWindow()
                return
        if not self._watchable(job_id):
            return
        try:
            from .watch_window import WatchWindow  # Qt's media parts load only when used

            player = WatchWindow(self.service.manager, job_id, self)
        except (ImportError, OSError):
            log.warning("the player could not start", exc_info=True)
            self.statusBar().showMessage("The player could not start on this computer.", 10000)
            return
        self._players.append(player)
        player.destroyed.connect(self._player_gone)
        player.show()

    def _player_gone(self, *_) -> None:
        self._players = [window for window in self._players if shiboken6.isValid(window)]

    def _offer_watch(self, jobs: list[Job]) -> None:
        """The button that appears once a downloading video can be started."""
        ready = [
            job
            for job in jobs
            if job.kind == "torrent" and job.status == "running" and self._watchable(job.id)
        ]
        self._offered = ready[0].id if ready else None
        if ready:
            title = joblist.name(ready[0])
            title = title if len(title) <= 34 else title[:33] + "…"
            self.watch_pill.setText(f"▶  Watch {printable(title).replace('&', '&&')}")
        downloads = self.pages.currentIndex() == self.PAGES["downloads"]
        self.watch_pill.setVisible(bool(ready) and downloads)
        self._place_watch()

    def _place_watch(self) -> None:
        if self._offered is None:
            return
        pill, size = self.watch_pill, self.watch_pill.sizeHint()
        pill.setGeometry(
            (self.backdrop.width() - size.width()) // 2,
            self.backdrop.height() - size.height() - 24,
            size.width(),
            size.height(),
        )
        if not self.toast.isHidden() and self.toast.geometry().intersects(pill.geometry()):
            pill.move(pill.x(), self.toast.y() - size.height() - 6)  # a notice keeps its place
        pill.raise_()

    def open_torrent(self, source: str | bytes) -> None:
        try:
            dialog = TorrentDialog(self.service, source, self.backdrop)
        except (TorrentError, ValueError) as error:
            self.statusBar().showMessage(printable(str(error)), 10000)
            return
        self.now.cover(True)
        dialog.finished.connect(self._uncovered)
        self._present(dialog)

    def _uncovered(self, *_) -> None:
        self.now.cover(False)

    def _quick_add(self) -> None:
        """Download the links in the field, or paste into it when it is empty."""
        if not self.quick_url.text().strip():
            links = extract_links(QApplication.clipboard().text())
            if links:
                self.quick_url.setText(" ".join(links))
            self.quick_url.setFocus()
            return
        links = self._typed_links()
        if not links:
            self.statusBar().showMessage("That is not a link yet.", 6000)
            return
        quality, added, left = self._quality(), [], []
        for url in links:
            try:
                added.append(
                    self.service.add_download(url, kind=link_kind(url), max_height=quality)
                )
            except (ValueError, OSError, RuntimeError, sqlite3.Error) as error:
                left.append(url)
                self.statusBar().showMessage(printable(f"Could not add: {error}"), 8000)
        if added:
            if len(links) == 1 and quality != 0:  # 0 is sound only
                self.service.pasted.add(added[0])
            host = joblist.site_of(self.service.manager.get(added[0]))
            self.now.river.pourAsked.emit(host or "this computer", added[0])
            self._added = added
            self._say_added.start()
        self.quick_url.setText(" ".join(left))
        self.refresh()

    def _tell_added(self) -> None:
        """Say where new downloads stand when they did not start at once."""
        added, self._added = self._added, []
        line = [job.id for job in self.now.course.line]
        waiting = [job_id for job_id in added if job_id in line]
        if not waiting:
            return
        if len(added) > 1:
            self.now.note(f"{len(waiting):,} new downloads wait", "See them", "waiting")
            return
        place = line.index(waiting[0]) + 1
        title = headline(self.service.manager.get(waiting[0]))
        where = "is next in line" if place == 1 else f"waits, number {place} in line"
        self.now.note(f"{title} {where}", "" if place == 1 else "Go first", f"first{waiting[0]}")

    def set_speed_preset(self, preset: str) -> None:
        self.service.set_speed_preset(preset)
        self.statusBar().showMessage(f"Speed: {preset}", 4000)
        self._refresh_now()

    def _retry_failed(self) -> None:
        count = self.service.retry_failed()
        self.statusBar().showMessage(
            f"Retried {count} failed download{'s' if count != 1 else ''}."
            if count
            else "No failed downloads to retry.",
            5000,
        )
        self.refresh()

    def _update_disk_pill(self, *, force: bool = False) -> None:
        now = time.monotonic()
        if not force and now - self._disk_checked < 10.0:
            return
        self._disk_checked = now
        self._disk = _format_free_disk(self.service.settings.folder)

    def _active_site_target(self) -> str:
        selected = self._selected()
        if selected:
            try:
                job = self.service.manager.get(selected[0])
                if host := joblist.site_of(job):
                    return host
            except KeyError:
                pass
        return self.view.site

    def _resume_only_site(self) -> None:
        site = self._active_site_target()
        if not site:
            self.statusBar().showMessage("Select a job or site first.", 5000)
            return
        self._start_coro(self._do_resume_only_site(site))

    async def _do_resume_only_site(self, site: str) -> None:
        try:
            resumed, paused = await self.service.resume_only_site(site)
            self.statusBar().showMessage(
                f"Focused {printable(site)}: {resumed} resumed, {paused} paused.", 6000
            )
        except (ValueError, sqlite3.Error) as error:
            self.statusBar().showMessage(printable(f"Could not focus site: {error}"), 8000)
        self.refresh()

    def _clear_only_site(self) -> None:
        self.service.manager.set_only_site(None)
        self.statusBar().showMessage(
            "All sites allowed again; manual and site pauses remain.", 6000
        )
        self.refresh()

    def _pause_except_site(self) -> None:
        site = self._active_site_target()
        if not site:
            self.statusBar().showMessage("Select a job or site first.", 5000)
            return
        self._start_coro(self._do_pause_except_site(site))

    async def _do_pause_except_site(self, site: str) -> None:
        try:
            paused = await self.service.pause_except_site(site)
            self.statusBar().showMessage(
                f"Paused {paused} download{'s' if paused != 1 else ''} outside {printable(site)}.",
                6000,
            )
        except (ValueError, sqlite3.Error) as error:
            self.statusBar().showMessage(printable(f"Could not pause others: {error}"), 8000)
        self.refresh()

    def _toggle_selected(self) -> None:
        pausable = self._selected(PAUSABLE)
        resumable = self._selected(RESUMABLE)
        if pausable:
            self._start_coro(self._do_pause_many(pausable))
        elif resumable:
            count = self.service.resume_many(resumable)
            self.statusBar().showMessage(
                f"Resumed {count} download{'s' if count != 1 else ''}.", 5000
            )
            self.refresh()

    async def _do_pause_many(self, ids: list[int]) -> None:
        count = await self.service.pause_many(ids)
        self.statusBar().showMessage(f"Paused {count} download{'s' if count != 1 else ''}.", 5000)
        self.refresh()

    def _start_coro(self, coro) -> None:
        task = asyncio.ensure_future(coro)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    # --- window lifecycle

    def quit(self) -> None:
        """Close for good, ending the app, even when closing only hides to the tray."""
        self._quitting = True
        self.close()

    def allow_close(self, *_) -> None:
        """The session is ending: let the window close."""
        self._quitting = True

    def keyPressEvent(self, event) -> None:
        if event.text() == "/":  # nobody was typing: to the link field
            self._to_link("")
        else:
            super().keyPressEvent(event)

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
        if self._lookup:
            self._lookup.cancel()
        self.pictures.stop()
        for player in list(self._players):
            player.close()
        self.now.shut()
        if self.saved_card:
            self.saved_card.close()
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
            self.pictures.hold(held)

    def refresh(self) -> None:
        self.apply_metered()  # polled: covers the setting and the network changing
        self._apply_theme()
        self._fill_profiles()
        self._update_disk_pill()
        jobs = self.service.jobs()
        self.statuses = {job.id: job.status for job in jobs}
        if self._seen is None or self._seen.keys() - self.statuses.keys():
            self.pictures.forget_except(jobs)  # once at the start, then when jobs go
        self.missing &= self.statuses.keys()
        self.ytdlp_ids = {job.id for job in jobs if self.service.manager.can_use_ytdlp(job)}
        # With thousands of rows, repainting each new one as it is filled takes a minute.
        bulk = self.statuses.keys() != self._drawn.keys()  # rows come or go
        if bulk or len(jobs) < 500 or self.table.isVisibleTo(self):
            if bulk:
                self.table.setUpdatesEnabled(False)
            try:
                self._sync(jobs)
                self._arrange(jobs)
            finally:
                if bulk:
                    self.table.setUpdatesEnabled(True)
        # else a long list that nobody sees: show_list() brings it up to date
        self._jobs = jobs
        self._update_actions()
        self._offer_watch(jobs)
        self._summarize(jobs)
        self._announce(jobs)
        self._log_events(jobs)
        self._refresh_now()
        self._refresh_page(jobs)
        done_ids = {job.id for job in jobs if job.status == "done"}
        if self._done_ids is not None and done_ids != self._done_ids:
            self.compress_page.reload()
        self._done_ids = done_ids
        if self.inspector.isVisible():
            self._update_inspector()

    def _sync(self, jobs: list[Job]) -> None:
        have = self.table.rowCount()
        new = [job.id for job in jobs if job.id not in self._drawn]
        rows: dict[int, int] = {}
        # Reading ids off thousands of rows takes long: only when rows come, go or change.
        changed = new or self._drawn.keys() - self.statuses.keys() or have != len(jobs)
        today = date.today()
        if changed or any(job != self._drawn[job.id][0] for job in jobs):
            for row in reversed(range(have)):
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
                today,
                int(self.service.manager.rate_limit_wait(job) + 0.99),
            )
            if self._drawn.get(job.id) != drawn:
                if job.id not in rows:  # its picture, speed or wait changed, not the job
                    rows = {self._id(row): row for row in range(self.table.rowCount())}
                self._show(rows[job.id], job)
                self._drawn[job.id] = drawn

    def _arrange(self, jobs: list[Job]) -> None:
        """Order the rows, hide what the filters leave out and count for the chips."""
        for key, count in joblist.counts(jobs, self.view).items():
            self.chip[key].setText(f"{dict(CHIPS)[key]} ({count})")
        self._fill_sites(sorted({joblist.site_of(job) for job in jobs} - {""}), jobs)
        ordered = joblist.arrange(jobs, self.view)
        site_order = self.service.site_order
        if site_order and self.view.sort == "added":
            ordered = sorted(
                ordered,
                key=lambda job: (
                    (0 if job.status in ("running", "queued", "paused") else 1)
                    if self.view.active_first
                    else 0,
                    site_rank(joblist.site_of(job), site_order),
                ),
            )
        if self.view.sort == "added":  # "go first" ones lead the waiting downloads
            ordered = sorted(ordered, key=lambda j: -j.priority if j.status == "queued" else 0)
        order = [job.id for job in ordered]
        ids = [self._id(row) for row in range(self.table.rowCount())]
        if ids != order:
            rank = {job_id: place for place, job_id in enumerate(order)}
            for row in range(self.table.rowCount()):
                self.table.item(row, NAME).setData(RANK, rank[self._id(row)])
            self.table.sortItems(NAME)
            self._show_sort()
            ids = [self._id(row) for row in range(self.table.rowCount())]
        shown = {job.id for job in jobs if joblist.matches(job, self.view)}
        by_id = {job.id: job for job in jobs}
        for row, job_id in enumerate(ids):
            hidden = job_id not in shown or not self._queue_state_matches(by_id[job_id])
            if self.table.isRowHidden(row) != hidden:
                self.table.setRowHidden(row, hidden)

    def _queue_state_matches(self, job: Job) -> bool:
        wanted = self.queue_state_box.currentData()
        if not wanted:
            return True
        if wanted == "needs-link":
            return job.status == "queued" and job.link_state in {"need", "asked"}
        return job.status == wanted

    def _fill_sites(self, sites: list[str], jobs: list[Job] | None = None) -> None:
        box = self.site_box
        counts = {}
        for job in jobs or self._jobs:
            if host := joblist.site_of(job):
                counts[host] = counts.get(host, 0) + 1
        labels = [(site, f"{printable(site)} ({counts.get(site, 0)})") for site in sites]
        if (
            box.count()
            and [(box.itemData(i), box.itemText(i)) for i in range(1, box.count())] == labels
        ):
            return
        if self.view.site and self.view.site not in sites:  # its last download is gone
            self.view = replace(self.view, site="")
        box.blockSignals(True)
        box.clear()
        box.addItem("All sites", "")
        for site, label in labels:
            box.addItem(label, site)
        box.setCurrentIndex(max(0, box.findData(self.view.site)))
        box.blockSignals(False)

    def _select_filtered(self) -> None:
        model = self.table.selectionModel()
        model.clearSelection()
        for row in range(self.table.rowCount()):
            if not self.table.isRowHidden(row):
                model.select(
                    self.table.model().index(row, 0),
                    model.SelectionFlag.Select | model.SelectionFlag.Rows,
                )
        self._update_actions()

    def _retry_selected(self) -> None:
        selected = self._selected({"failed", "queued"})
        if selected:
            self._start_coro(self._do_retry_selected(selected))

    async def _do_retry_selected(self, ids: list[int]) -> None:
        manager = self.service.manager
        retry_link_now = getattr(manager, "retry_link_now", None)
        failed = local = 0
        for job_id in ids:
            try:
                job = manager.get(job_id)
                if job.status == "failed":
                    manager.resume(job_id)
                    failed += 1
                elif job.status == "queued" and job.link_state in {"need", "asked"}:
                    if retry_link_now and retry_link_now(job_id):
                        local += 1
            except (KeyError, ValueError, sqlite3.Error) as error:
                self.statusBar().showMessage(printable(f"Could not retry: {error}"), 8000)
        if local:
            message = (
                f"Retried {local} local browser-link failure(s); server cooldowns still apply."
            )
        elif failed:
            message = f"Retried {failed} failed download(s)."
        else:
            message = "Nothing is eligible for Retry now; actual server cooldowns are not bypassed."
        self.statusBar().showMessage(message, 8000)
        self.refresh()

    def _reorder_triggered(self) -> None:
        self._reorder_selected(self.sender().data())

    def _reorder_selected(self, direction: str) -> None:
        order = [
            j.id
            for j in sorted(
                (j for j in self._jobs if j.status == "queued"), key=lambda j: (-j.priority, j.id)
            )
        ]
        picked = set(self._selected({"queued"})) & set(order)
        if not picked:
            return
        selected = [i for i in order if i in picked]
        rest = [i for i in order if i not in picked]
        if direction == "top":
            result = selected + rest
        elif direction == "bottom":
            result = rest + selected
        else:
            result = order[:]
            indices = range(1, len(result)) if direction == "up" else range(len(result) - 2, -1, -1)
            for i in indices:
                neighbor = i - 1 if direction == "up" else i + 1
                if result[i] in picked and result[neighbor] not in picked:
                    result[i], result[neighbor] = result[neighbor], result[i]
        if result != order:
            self.service.manager.line_up(result)
            self.refresh()

    def _pause_current_site(self) -> None:
        if host := self._active_site_target():
            self._start_coro(self._do_pause_site(host))

    async def _do_pause_site(self, host: str) -> None:
        try:
            count = await self.service.manager.pause_site(host)
            self.statusBar().showMessage(
                f"Paused {printable(host)}. New jobs will wait; stopped {count} active.", 7000
            )
        except (ValueError, sqlite3.Error) as error:
            self.statusBar().showMessage(printable(f"Could not pause site: {error}"), 8000)
        self.refresh()

    def _resume_current_site(self) -> None:
        if host := self._active_site_target():
            count = self.service.manager.resume_site(host)
            self.statusBar().showMessage(
                f"Resumed {printable(host)}; restarted {count} site-paused job(s).", 6000
            )
            self.refresh()

    def _pause_other_sites(self) -> None:
        host = self._active_site_target()
        if host:
            try:
                self.service.manager.set_only_site(host)
                self.statusBar().showMessage(
                    f"Only {printable(host)} can download; other transfers will wait.",
                    7000,
                )
            except (ValueError, sqlite3.Error) as error:
                self.statusBar().showMessage(printable(f"Could not limit sites: {error}"), 8000)
            self.refresh()

    def _toggle_only_site(self) -> None:
        settings = self.service.manager.settings
        if settings.only_site:
            self.service.manager.set_only_site(None)
            self.statusBar().showMessage(
                "All sites allowed again; manual and site pauses remain.", 6000
            )
        else:
            self._pause_other_sites()
            return
        self.refresh()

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
        # also on the first look: it may have finished just before, or while the app was closed
        handed_over = self.service.saved_takeovers(jobs)
        for job in handed_over:
            self._tell_saved(job)
        if before is None:  # what happened before the window existed is old news
            return
        for job in jobs:
            if before.get(job.id) == job.status or job in handed_over:
                continue
            pasted = job.id in self.service.pasted
            if job.status in ("done", "failed", "cancelled"):
                self.service.pasted.discard(job.id)
            if job.status == "done":
                self.notify.emit("Download finished", printable(joblist.name(job)))
                self.finished_notice = job.id
            elif job.status == "failed" and not (pasted and self._open_checked(job)):
                self.notify.emit("Download failed", printable(f"{joblist.name(job)}: {job.error}"))

    def _open_checked(self, job: Job) -> bool:
        """A pasted page whose site wants a browser first: read it there. False if not so."""
        if kvs.CHALLENGE not in (job.error or ""):
            return False
        if urlsplit(job.url).scheme not in ("http", "https"):
            return False
        if not QDesktopServices.openUrl(QUrl(self.service.ask_qualities(job.id, job.url))):
            return False
        told = "Reading the qualities in your browser. If the site asks for something, do it there."
        self.statusBar().showMessage(told, 15000)
        self.notify.emit("Opened in your browser", told)
        return True

    def _ask_page_quality(self, token: str, title: str, heights: list[int]) -> None:
        self.showNormal()
        self.raise_()
        self.activateWindow()
        dialog = PageQualityDialog(title, heights, self)
        dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        dialog.accepted.connect(
            lambda: self.service.choose_quality(token, dialog.quality.currentData())
        )
        dialog.rejected.connect(partial(self.service.choose_quality, token, None))
        dialog.open()
        self.notify.emit("Choose quality", printable(title))

    def _tell_saved(self, job: Job) -> None:
        """The browser no longer knows this file: say where it is."""
        if self.saved_card is None:
            self.saved_card = SavedCard()  # its own window: stays up when this one is minimized
            self.saved_card.show_folder.connect(self._reveal_job)
            self.saved_card.open_file.connect(self._open_job)
        name = joblist.name(job)
        where = f"{name}, saved in {short(job.path.parent)}"
        self.notify.emit("Download finished", printable(where))
        self.finished_notice = job.id
        self.saved_card.tell(job.id, name, job.path)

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
            status = "waiting for the browser's link"
        wait = self.service.manager.rate_limit_wait(job)
        if wait > 0:
            status = f"site busy, trying again in {int(wait + 0.99)} s"
        if job.kind == "torrent" and job.status == "queued":
            if not self.service.manager.underpass_connected:
                status = "waiting for Underpass"
        if job.id in self.missing:
            status = "done, file missing"
        status = status[:1].upper() + status[1:]
        hint = status
        if job.id in self.missing:
            hint += "\nThe file was deleted or moved. Download it again, or remove the entry."
        if job.id in self.ytdlp_ids:
            hint += "\nSelect it and press “Use yt-dlp” to try the web page instead."
        size_hint = getattr(job, "size_hint", None)
        estimate = job.size is None and isinstance(size_hint, int) and size_hint > 0
        values = {
            NAME: (name, f"{name}\n{printable(job.url)}"),
            SIZE: (
                f"~{human(size_hint)}" if estimate else size_text(job),
                "Browser-reported estimate; verified on download" if estimate else "",
            ),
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
        """Follow the theme setting, and the system while that is "auto"; polled by refresh()."""
        palette = theme.set_mode(self.service.manager.settings.theme)
        if self._applied_theme == palette.name:
            return
        self._applied_theme = palette.name
        apply_palette(QApplication.instance(), palette)
        self._drawn.clear()  # row colours follow the palette
        self.now.set_look()
        self.shore.dress()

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

    def show_page(self, key: str) -> None:
        """Switch the sidebar page; Queue alias filters to unfinished downloads."""
        index = self.PAGES[key]
        self.pages.setCurrentIndex(index)
        if key in ("downloads", "queue"):
            self.chip["active" if key == "queue" else "all"].setChecked(True)
            self._filtered()
            if key == "queue":  # someone asked for the queue as such
                self.downloads.setCurrentWidget(self.list_view)
                self.refresh()
        self._light()
        self._refresh_now()
        page = self.pages.widget(index)
        if key not in ("downloads", "queue") and hasattr(page, "reload"):
            page.reload()

    # --- palette, batch add, drops, clipboard

    def commands(self) -> list[tuple[str, object]]:
        manager = self.service.manager
        found = [
            ("Add download", self._add),
            ("Add many links", self._add_many),
            ("Add links from clipboard", self.add_from_clipboard),
            ("Pause all", self._pause_all),
            ("Resume all", self._resume_all),
            ("Retry Failed", self._retry_failed),
            ("Toggle details", self.toggle_inspector),
            ("Show as a list", partial(self.show_list, True)),
            ("Open Now", partial(self.show_page, "downloads")),
            ("Open Library", partial(self.show_page, "history")),
            ("Search history", self._search_history),
            ("Open Playlists", partial(self.show_page, "playlists")),
            ("Open Compress", partial(self.show_page, "compress")),
            ("Open Sites", partial(self.show_page, "sites")),
            ("Open Schedule", partial(self.show_page, "scheduler")),
            ("Open Settings", partial(self.show_page, "settings")),
        ]
        for preset, label in SPEED_PRESET_LABELS:
            found.append((f"Speed preset: {label}", partial(self.set_speed_preset, preset)))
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
        mime = event.mimeData()
        dropped = [url.toString() for url in mime.urls()] or mime.text().split()
        if torrents := [m for m in map(opened.request, dropped) if m]:
            event.acceptProposedAction()
            for message in torrents:
                try:
                    self.open_torrent(opened.source(message))
                except TorrentError as error:
                    self.statusBar().showMessage(printable(str(error)), 10000)
            return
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
            self.statusBar().showMessage("The schedule lets downloads run now.", 6000)
        elif event.kind == "schedule_off":
            self.statusBar().showMessage("Outside the schedule: downloads wait.", 6000)
        elif event.kind == "finished":
            self.perform_finish(event.action)
        elif event.kind in TORRENT_NOTICES:
            self.statusBar().showMessage(TORRENT_NOTICES[event.kind], 8000)
            if not self.isVisible() or self.isMinimized():
                self.notify.emit("Grabbit", TORRENT_NOTICES[event.kind])
        elif event.kind == "database_error":
            self.statusBar().showMessage(printable(event.message))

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
        self.first_action.setEnabled(bool(self._selected(WAITING)))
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
        self.edit_settings_action.setEnabled(bool(self._editable_settings()))
        self.folder_action.setEnabled(len(selected) == 1)
        playable = len(selected) == 1 and self._watchable(selected[0])
        self.play_action.setEnabled(playable)
        self.play_action.setVisible(playable)
        everything = set(self.statuses.values())
        self.pause_all_action.setEnabled(bool(everything & PAUSABLE))
        self.resume_all_action.setEnabled("paused" in everything)
        self.clear_action.setEnabled("done" in everything)
        self.ytdlp_action.setEnabled(bool(self.ytdlp_ids.intersection(selected)))
        self.toggle_selected_action.setEnabled(bool(self._selected(PAUSABLE | RESUMABLE)))
        selected_jobs = [self.service.manager.get(i) for i in selected]
        local_link = any(
            j.status == "queued" and j.link_state in {"need", "asked"} for j in selected_jobs
        )
        failed = any(j.status == "failed" for j in selected_jobs)
        self.retry_selected_btn.setText("Retry now" if local_link else "Retry failed")
        self.retry_selected_btn.setEnabled(local_link or failed)
        self.retry_selected_btn.setToolTip(
            "Retry a local browser-link failure. Server pacing and Retry-After remain in force."
            if local_link
            else "Retry selected failed downloads."
        )
        self.selection_summary.setText(f"{len(selected)} selected")
        can_reorder = bool(self._selected({"queued"}))
        self.move_button.setEnabled(can_reorder)
        for action in self.reorder_actions:
            action.setEnabled(can_reorder)
        self.select_filtered_btn.setEnabled(
            any(not self.table.isRowHidden(r) for r in range(self.table.rowCount()))
        )
        self.clear_selection_btn.setEnabled(bool(selected))
        target = self._active_site_target()
        held_sites = set(self.service.manager.settings.paused_sites)
        self.pause_site_btn.setEnabled(bool(target) and target not in held_sites)
        self.resume_site_btn.setEnabled(bool(target) and target in held_sites)
        settings = self.service.manager.settings
        self.only_site_btn.setText("Allow all sites" if settings.only_site else "Only site")
        self.only_site_btn.setEnabled(bool(settings.only_site or target))
        site = bool(self._active_site_target())
        self.only_site_action.setEnabled(site)
        self.other_sites_action.setEnabled(site)
        self.gate_action.setEnabled(site)
        self.clear_gate_action.setEnabled(bool(settings.only_site))
        if self.inspector.isVisible():
            self._update_inspector()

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

    def _go_first(self) -> None:
        # The last one asked for goes first, so ask from the bottom: the list's order is kept.
        self._start(self.service.manager.go_first, self._selected(WAITING)[::-1])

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

    def _editable_settings(self) -> list[Job]:
        """Selected jobs whose connections can still be changed (queued or paused, unstarted)."""
        manager = self.service.manager
        jobs = [manager.get(job_id) for job_id in self._selected({"queued", "paused"})]
        return [job for job in jobs if manager.can_change_segments(job)]

    def _edit_settings(self) -> None:
        jobs = self._editable_settings()
        if not jobs:
            return
        manager = self.service.manager
        capable = [job.id for job in jobs if manager.can_change_quality(job)]
        dialog = DownloadSettingsDialog(
            jobs[0].segments,
            jobs[0].max_height,
            quality=bool(capable),
            count=len(jobs),
            parent=self,
        )
        dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        dialog.accepted.connect(
            partial(self._apply_settings, [job.id for job in jobs], capable, dialog)
        )
        dialog.open()

    def _apply_settings(self, ids: list[int], capable: list[int], dialog) -> None:
        self._start(
            partial(self.service.manager.set_segments, segments=dialog.segments.value()), ids
        )
        if dialog.change_quality.isChecked() and capable:
            height = chosen_height(dialog.quality)
            self._start(partial(self.service.manager.change_quality, max_height=height), capable)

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
                self.queue_state_box.setCurrentIndex(0)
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
        self._popup(self.table.viewport().mapToGlobal(position))

    def _popup(self, where) -> None:
        """Everything there is to do with the picked downloads."""
        self._update_actions()
        menu = QMenu(self)
        menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        menu.addActions(
            [
                self.play_action,
                self.file_action,
                self.folder_action,
                self.rename_action,
                self.copy_action,
                self.source_action,
                self.redownload_action,
                self.quality_action,
                self.quality_redownload_action,
                self.edit_settings_action,
                self.ytdlp_action,
            ]
        )
        finished = self._finished_paths()
        if finished:
            menu.addMenu(sendto.menu_for(finished, self, menu))
        menu.addSeparator()
        menu.addActions(
            [
                self.first_action,
                self.pause_action,
                self.resume_action,
                self.cancel_action,
                self.remove_action,
            ]
        )
        menu.addSeparator()
        menu.addActions(
            [
                self.toggle_selected_action,
                self.only_site_action,
                self.other_sites_action,
                self.gate_action,
                self.clear_gate_action,
            ]
        )
        if self._on_stage() and self._compact:  # no room for the buttons beside the strip
            menu.addSeparator()
            menu.addActions([self.list_action, self.pause_all_action, self.resume_all_action])
            speed = QMenu("Speed", menu)  # owned by the menu, gone with it
            menu.addMenu(speed)
            for preset, label in SPEED_PRESET_LABELS:
                item = QAction(label, speed)
                item.setCheckable(True)
                item.setChecked(preset == self.service.speed_preset)
                item.triggered.connect(partial(self.set_speed_preset, preset))
                speed.addAction(item)
        menu.popup(where)

    def _finished_paths(self) -> list:
        """The files of the picked downloads that are finished and still there."""
        paths = []
        for job_id in self._selected({"done"}):
            path = self.service.manager.get(job_id).path
            if path and path.is_file():
                paths.append(path)
        return paths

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
        if any(job.status not in FINISHED and job.downloaded for job in jobs):
            self._ask_loss(operation, ids, question)
        else:
            self._start(operation, ids)

    def _ask_loss(self, operation, ids: list[int], question: str) -> None:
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
        self._start_coro(self._apply(operation, ids))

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
        if self.statuses.get(self._id(row)) == "running" and self._watchable(self._id(row)):
            self.watch_job(self._id(row))
        if self.statuses.get(self._id(row)) == "done":
            self._open_job(self._id(row))

    def _open_job(self, job_id: int) -> None:
        try:
            path = self.service.manager.get(job_id).path
        except KeyError:  # removed while its card or notice was up
            return
        if path:  # none while it is being downloaded again
            self._open_path(path, path.is_file())

    def _open_path(self, path, exists: bool) -> None:
        """Hand a file or folder to the desktop's default program."""
        if not (exists and QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))):
            self.statusBar().showMessage(printable(f"Could not open {path}"), 10000)

    def _open_folder(self) -> None:
        for job_id in self._selected():
            self._reveal_job(job_id)

    def _reveal_job(self, job_id: int) -> None:
        """Open the job's folder, with its file selected when it is there."""
        try:
            job = self.service.manager.get(job_id)
        except KeyError:  # removed while the card was up
            return
        if job.path:
            folder = str(job.path.parent)
        elif job.dest.endswith(os.sep) or os.path.isdir(job.dest):
            folder = job.dest
        else:
            folder = os.path.dirname(job.dest)
        folder = os.path.normpath(folder)
        opened = partial(self._open_path, folder, os.path.isdir(folder))
        if job.status == "done" and job.path and job.path.is_file():
            select_file(job.path, opened)
        else:
            opened()
