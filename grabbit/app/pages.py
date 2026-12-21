"""Sidebar pages: Overview, Playlists, Sites & Logs, Scheduler, History, Compress, Settings."""

import asyncio
import html
import os
import shutil
from collections import defaultdict
from dataclasses import replace
from functools import partial
from pathlib import Path

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from grabbit.core.__main__ import human, printable, size_text
from grabbit.core.categories import EXTENSIONS, category
from grabbit.core.ratelimit import SpeedProfile
from grabbit.core.rules import SiteRule
from grabbit.core.schedule import ON_FINISH, ScheduleRule

from . import joblist, theme
from .dialogs import COMPRESS_LABELS, GeneralForm
from .service import AppService
from .widgets import FlowLayout, SpeedGraph, _format_rate

DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
FINISH_LABELS = {
    "none": "Do nothing",
    "notify": "Show a notification",
    "open_folder": "Open the download folder",
    "shutdown": "Shut down the computer (asks first)",
}
MIB = 1024 * 1024
PAGE = 50
MAX_LOG_LINES = 250


def _table(headings: tuple[str, ...]) -> QTableWidget:
    table = QTableWidget(0, len(headings))
    table.setHorizontalHeaderLabels(headings)
    table.verticalHeader().hide()
    table.verticalHeader().setDefaultSectionSize(theme.ROW_HEIGHT + 4)
    table.setShowGrid(False)
    table.setAlternatingRowColors(True)
    table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    table.horizontalHeader().setStretchLastSection(True)
    return table


def _glass_card(
    padding: tuple[int, int, int, int] = (14, 12, 14, 12),
) -> tuple[QFrame, QVBoxLayout]:
    card = QFrame()
    card.setObjectName("glassCard")
    card.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
    layout = QVBoxLayout(card)
    layout.setContentsMargins(*padding)
    layout.setSpacing(8)
    return card, layout


def _page(title: str, subtitle: str = "") -> tuple[QWidget, QVBoxLayout]:
    page = QWidget()
    layout = QVBoxLayout(page)
    layout.setContentsMargins(24, 16, 24, 16)
    layout.setSpacing(12)
    heading = QLabel(title)
    heading.setObjectName("title")
    layout.addWidget(heading)
    if subtitle:
        sub = QLabel(subtitle)
        sub.setObjectName("meta")
        sub.setWordWrap(True)
        layout.addWidget(sub)
    return page, layout


def _kpi_card(label: str, initial: str = "—", hint: str = "") -> tuple[QFrame, QLabel, QLabel]:
    card, layout = _glass_card((14, 12, 14, 12))
    layout.setSpacing(2)
    caption = QLabel(label.upper())
    caption.setObjectName("micro")
    value = QLabel(initial)
    value.setObjectName("kpi")
    meta = QLabel(hint)
    meta.setObjectName("meta")
    meta.setWordWrap(True)
    layout.addWidget(caption)
    layout.addWidget(value)
    layout.addWidget(meta)
    return card, value, meta


def _free_disk_text(folder: Path) -> tuple[str, str]:
    target = Path(folder).expanduser()
    while not target.exists() and target != target.parent:
        target = target.parent
    try:
        usage = shutil.disk_usage(target)
    except OSError:
        return "—", "Unavailable"
    free = human(usage.free)
    pct_free = int(round((usage.free / usage.total) * 100)) if usage.total else 0
    return free, f"{pct_free}% free of {human(usage.total)}"


def _cookies_path(service: AppService) -> str:
    manager = getattr(service, "manager", None)
    if manager is None:
        return ""
    value = getattr(manager, "cookies_file", "")
    if isinstance(value, str) and value:
        return value
    core = getattr(manager, "settings", None)
    alt = getattr(core, "cookie_file", "") if core is not None else ""
    return alt if isinstance(alt, str) else ""


def _flow_widget(widgets: list[QWidget], spacing: int = 8) -> QWidget:
    container = QWidget()
    container.setStyleSheet("background: transparent;")
    flow = FlowLayout(container, margin=0, spacing=spacing)
    for widget in widgets:
        flow.addWidget(widget)
    return container


def _clear_layout(layout) -> None:
    while layout.count():
        item = layout.takeAt(0)
        widget = item.widget()
        if widget is not None:
            widget.hide()
            widget.setParent(None)
            widget.deleteLater()


def _log_color(text: str) -> str:
    lower = text.casefold()
    p = theme.current()
    if any(word in lower for word in ("error", "fail", "exception", "timeout")):
        return p.danger
    if any(word in lower for word in ("warn", "cooldown", "429", "503", "retry", "backoff")):
        return p.warning
    if any(word in lower for word in ("done", "complete", "saved", "ready", "ok")):
        return p.success
    if any(word in lower for word in ("start", "queued", "resume", "add")):
        return p.accent2
    return p.muted


class OverviewPage(QWidget):
    """Smoked Obsidian Gold dashboard: KPIs, live speed curve, recent completions, quick add."""

    add_requested = Signal(str)

    def __init__(self, service: AppService, parent=None):
        super().__init__(parent)
        self.service = service
        page, layout = _page(
            "Overview",
            "Live throughput, queue health, storage headroom, and quick URL capture.",
        )
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(page)

        kpi_grid = QGridLayout()
        kpi_grid.setSpacing(12)
        speed_card, self.kpi_speed, self.kpi_speed_meta = _kpi_card("Live speed", "0 B/s", "Idle")
        active_card, self.kpi_active, self.kpi_active_meta = _kpi_card(
            "Active / Queued", "0 / 0", "0 paused · 0 failed"
        )
        disk_card, self.kpi_disk, self.kpi_disk_meta = _kpi_card("Free disk", "—", "")
        health_card, self.kpi_health, self.kpi_health_meta = _kpi_card(
            "Rate-limit health", "Nominal", "No hosts cooling down"
        )
        for idx, card in enumerate((speed_card, active_card, disk_card, health_card)):
            kpi_grid.addWidget(card, idx // 2, idx % 2)
        layout.addLayout(kpi_grid)

        graph_card, graph_layout = _glass_card((14, 12, 14, 12))
        graph_header = QHBoxLayout()
        graph_title = QLabel("LIVE TRANSFER CURVE")
        graph_title.setObjectName("micro")
        self.graph_pill = QLabel("Last 60s")
        self.graph_pill.setObjectName("pill")
        graph_header.addWidget(graph_title)
        graph_header.addStretch(1)
        graph_header.addWidget(self.graph_pill)
        graph_layout.addLayout(graph_header)
        self.graph = SpeedGraph()
        self.graph.setMinimumHeight(110)
        graph_layout.addWidget(self.graph)
        layout.addWidget(graph_card)

        bottom = QHBoxLayout()
        bottom.setSpacing(12)

        recent_card, recent_layout = _glass_card((14, 12, 14, 12))
        recent_title = QLabel("RECENT COMPLETIONS")
        recent_title.setObjectName("micro")
        recent_layout.addWidget(recent_title)
        self.recent_layout = QVBoxLayout()
        self.recent_layout.setSpacing(6)
        recent_layout.addLayout(self.recent_layout)
        recent_layout.addStretch(1)
        bottom.addWidget(recent_card, 3)

        add_card, add_layout = _glass_card((14, 12, 14, 12))
        add_title = QLabel("QUICK ADD")
        add_title.setObjectName("micro")
        add_layout.addWidget(add_title)
        self.quick_url = QLineEdit()
        self.quick_url.setPlaceholderText("Paste a URL or playlist link…")
        self.quick_url.setClearButtonEnabled(True)
        self.quick_url.setAccessibleName("Quick add URL")
        self.quick_add_btn = QPushButton("Add")
        self.quick_add_btn.setObjectName("accentBtn")
        self.quick_add_btn.setAutoDefault(False)
        add_row = QHBoxLayout()
        add_row.setSpacing(8)
        add_row.addWidget(self.quick_url, 1)
        add_row.addWidget(self.quick_add_btn)
        add_layout.addLayout(add_row)
        drop_hint = QLabel("Tip: drop a .txt file of links onto the window to batch-queue.")
        drop_hint.setObjectName("meta")
        drop_hint.setWordWrap(True)
        add_layout.addWidget(drop_hint)
        add_layout.addStretch(1)
        bottom.addWidget(add_card, 2)

        layout.addLayout(bottom, 1)

        self.quick_add_btn.clicked.connect(self._submit_quick_add)
        self.quick_url.returnPressed.connect(self._submit_quick_add)
        self.refresh()

    def _submit_quick_add(self) -> None:
        url = self.quick_url.text().strip()
        if not url:
            return
        self.add_requested.emit(url)
        self.quick_url.clear()

    def update_speed(self, bps: float) -> None:
        rate = max(0.0, float(bps))
        self.graph.push(rate)
        self.kpi_speed.setText(_format_rate(rate))
        peak = max(self.graph.samples) if self.graph.samples else 0.0
        self.kpi_speed_meta.setText(
            f"Peak {_format_rate(peak)}" if rate > 0 or peak > 0 else "Idle"
        )

    def refresh(self, jobs=None, speed_bps: float = 0.0) -> None:
        if jobs is None:
            try:
                jobs = self.service.jobs()
            except Exception:
                jobs = []
        jobs = list(jobs or [])

        self.update_speed(speed_bps)

        active = sum(1 for j in jobs if j.status == "running")
        queued = sum(1 for j in jobs if j.status == "queued")
        paused = sum(1 for j in jobs if j.status == "paused")
        failed = sum(1 for j in jobs if j.status == "failed")
        self.kpi_active.setText(f"{active} / {queued}")
        self.kpi_active_meta.setText(f"{paused} paused · {failed} failed")

        try:
            free_text, disk_meta = _free_disk_text(self.service.settings.folder)
        except Exception:
            free_text, disk_meta = "—", "Unavailable"
        self.kpi_disk.setText(free_text)
        self.kpi_disk_meta.setText(disk_meta)

        try:
            snapshot = self.service.host_pacing_snapshot()
        except Exception:
            snapshot = []
        cooling = [row for row in snapshot if float(row.get("cooldown_left", 0.0) or 0.0) > 0]
        if cooling:
            longest = max(float(row.get("cooldown_left", 0.0) or 0.0) for row in cooling)
            self.kpi_health.setText("Pacing")
            self.kpi_health.setStyleSheet(f"color: {theme.WARNING};")
            self.kpi_health_meta.setText(f"{len(cooling)} host(s) · max {longest:.0f}s")
        else:
            self.kpi_health.setText("Nominal")
            self.kpi_health.setStyleSheet(f"color: {theme.SUCCESS};")
            self.kpi_health_meta.setText("No hosts cooling down")

        _clear_layout(self.recent_layout)
        done_jobs = [j for j in jobs if j.status == "done"]
        done_jobs.sort(
            key=lambda j: (getattr(j, "created_at", ""), getattr(j, "id", 0)),
            reverse=True,
        )
        if not done_jobs:
            empty = QLabel("No completed downloads yet.")
            empty.setObjectName("meta")
            self.recent_layout.addWidget(empty)
            return
        for job in done_jobs[:5]:
            row = QWidget()
            row.setStyleSheet("background: transparent;")
            row_layout = QHBoxLayout(row)
            row_layout.setContentsMargins(0, 2, 0, 2)
            row_layout.setSpacing(8)
            name_lbl = QLabel(printable(joblist.name(job)))
            name_lbl.setWordWrap(False)
            site_lbl = QLabel(printable(joblist.site_of(job) or "direct"))
            site_lbl.setObjectName("pill")
            size_lbl = QLabel(printable(size_text(job)))
            size_lbl.setObjectName("meta")
            row_layout.addWidget(name_lbl, 1)
            row_layout.addWidget(site_lbl)
            row_layout.addWidget(size_lbl)
            self.recent_layout.addWidget(row)


class PlaylistsPage(QWidget):
    """Grouped view of active and recent playlist or batch download folders."""

    retry_failed_requested = Signal()

    def __init__(self, service: AppService, parent=None):
        super().__init__(parent)
        self.service = service
        page, layout = _page(
            "Playlists",
            "Active and recent batch downloads grouped by destination folder.",
        )
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(page)

        self.summary_pill = QLabel("0 groups")
        self.summary_pill.setObjectName("pill")
        self.retry_all = QPushButton("Retry failed")
        self.retry_all.setObjectName("accentBtn")
        self.retry_all.setAutoDefault(False)
        self.retry_all.clicked.connect(self.retry_failed_requested)
        header_row = _flow_widget([self.summary_pill, self.retry_all])
        layout.addWidget(header_row)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.container = QWidget()
        self.container.setStyleSheet("background: transparent;")
        self.groups_layout = QVBoxLayout(self.container)
        self.groups_layout.setContentsMargins(0, 0, 0, 0)
        self.groups_layout.setSpacing(10)
        self.scroll.setWidget(self.container)
        layout.addWidget(self.scroll, 1)

        self.refresh()

    def _group_jobs(self, jobs: list) -> list[tuple[str, list]]:
        try:
            root = Path(self.service.settings.folder).expanduser().resolve()
        except Exception:
            root = None

        buckets: dict[str, list] = defaultdict(list)
        for job in jobs:
            dest = str(getattr(job, "dest", "") or "")
            folder = os.path.dirname(dest) if dest else ""
            if not folder:
                continue
            key = folder
            buckets[key].append(job)

        groups: list[tuple[str, list]] = []
        for folder, items in buckets.items():
            is_subfolder = False
            if root is not None:
                try:
                    resolved = Path(folder).expanduser().resolve()
                    is_subfolder = resolved != root and root in resolved.parents
                except OSError:
                    is_subfolder = False
            if is_subfolder or len(items) > 1:
                label = os.path.basename(folder.rstrip(os.sep)) or folder
                groups.append((label, items))
        groups.sort(
            key=lambda pair: (
                -sum(1 for j in pair[1] if j.status in ("running", "queued")),
                pair[0].casefold(),
            )
        )
        return groups

    def refresh(self, jobs=None) -> None:
        if jobs is None:
            try:
                jobs = self.service.jobs()
            except Exception:
                jobs = []
        groups = self._group_jobs(list(jobs or []))
        _clear_layout(self.groups_layout)

        total_failed = sum(1 for j in (jobs or []) if j.status == "failed")
        self.summary_pill.setText(f"{len(groups)} group(s)")
        self.retry_all.setEnabled(total_failed > 0)

        if not groups:
            card, card_layout = _glass_card((20, 18, 20, 18))
            title = QLabel("No playlist or batch groups yet")
            title.setObjectName("title")
            note = QLabel(
                "Add a playlist URL or a .txt batch file to see grouped progress, "
                "counts, and one-click retries here."
            )
            note.setObjectName("meta")
            note.setWordWrap(True)
            card_layout.addWidget(title)
            card_layout.addWidget(note)
            self.groups_layout.addWidget(card)
            self.groups_layout.addStretch(1)
            return

        for label, items in groups:
            active = sum(1 for j in items if j.status == "running")
            queued = sum(1 for j in items if j.status == "queued")
            done = sum(1 for j in items if j.status == "done")
            failed = sum(1 for j in items if j.status == "failed")
            total = max(1, len(items))
            pct = int(round((done / total) * 100))

            card, card_layout = _glass_card((14, 12, 14, 12))
            top = QHBoxLayout()
            name = QLabel(printable(label))
            name.setStyleSheet("font-weight: 600;")
            pill = QLabel(f"{pct}% · {done}/{len(items)}")
            pill.setObjectName("pill")
            retry_btn = QPushButton("Retry failed")
            retry_btn.setObjectName("dangerBtn" if failed else "ghostBtn")
            retry_btn.setEnabled(failed > 0)
            retry_btn.setAutoDefault(False)
            retry_btn.clicked.connect(self.retry_failed_requested)
            top.addWidget(name, 1)
            top.addWidget(pill)
            top.addWidget(retry_btn)
            card_layout.addLayout(top)

            bar = QProgressBar()
            bar.setRange(0, 100)
            bar.setValue(pct)
            card_layout.addWidget(bar)

            counts = QLabel(
                f"Active: {active}  ·  Queued: {queued}  ·  Done: {done}  ·  Failed: {failed}"
            )
            counts.setObjectName("meta")
            card_layout.addWidget(counts)
            self.groups_layout.addWidget(card)

        self.groups_layout.addStretch(1)


class SitesLogsPage(QWidget):
    """Per-host pacing/backoff table, cookies.txt status card, and compact live event log."""

    def __init__(self, service: AppService, parent=None):
        super().__init__(parent)
        self.service = service
        self._log_lines: list[str] = []
        self._drawn_hosts: list[str] = []
        page, layout = _page(
            "Sites & Logs",
            "Per-host pacing and cooldowns, imported cookie status, and live activity log.",
        )
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(page)

        pacing_card, pacing_layout = _glass_card((14, 12, 14, 12))
        pacing_header = QHBoxLayout()
        pacing_title = QLabel("HOST PACING & BACKOFF")
        pacing_title.setObjectName("micro")
        default_limit_lbl = QLabel("Default per-site limit")
        default_limit_lbl.setObjectName("meta")
        self.default_site_spin = QSpinBox()
        self.default_site_spin.setRange(0, 10)
        self.default_site_spin.setSpecialValueText("Global")
        self.default_site_spin.setAccessibleName("Default per-site limit")
        self.default_site_spin.setToolTip(
            "Default max concurrent downloads per site (Global follows Downloads at once)."
        )
        self.default_site_spin.setValue(int(getattr(self.service, "default_site_jobs", 0) or 0))
        self.default_site_spin.valueChanged.connect(self._default_site_changed)
        self.refresh_btn = QPushButton("Refresh")
        self.refresh_btn.setObjectName("ghostBtn")
        self.refresh_btn.setAutoDefault(False)
        self.refresh_btn.clicked.connect(self.refresh)
        pacing_header.addWidget(pacing_title)
        pacing_header.addStretch(1)
        pacing_header.addWidget(default_limit_lbl)
        pacing_header.addWidget(self.default_site_spin)
        pacing_header.addWidget(self.refresh_btn)
        pacing_layout.addLayout(pacing_header)

        self.table = _table(
            (
                "Host",
                "Priority",
                "Active",
                "Queued",
                "Paused",
                "Failed",
                "Max concurrent",
                "Cooldown",
            )
        )
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setColumnWidth(0, 220)
        self.table.setColumnWidth(6, 110)
        pacing_layout.addWidget(self.table, 1)
        layout.addWidget(pacing_card, 3)

        cookie_card, cookie_layout = _glass_card((14, 12, 14, 12))
        cookie_header = QHBoxLayout()
        cookie_title = QLabel("COOKIES.TXT STATUS")
        cookie_title.setObjectName("micro")
        self.cookie_pill = QLabel("Not configured")
        self.cookie_pill.setObjectName("pill")
        cookie_header.addWidget(cookie_title)
        cookie_header.addStretch(1)
        cookie_header.addWidget(self.cookie_pill)
        cookie_layout.addLayout(cookie_header)
        self.cookie_detail = QLabel(
            "No cookies.txt file imported. Cookie contents are never shown."
        )
        self.cookie_detail.setObjectName("meta")
        self.cookie_detail.setWordWrap(True)
        cookie_layout.addWidget(self.cookie_detail)
        layout.addWidget(cookie_card)

        log_card, log_layout = _glass_card((14, 12, 14, 12))
        log_header = QHBoxLayout()
        log_title = QLabel("LIVE EVENTS")
        log_title.setObjectName("micro")
        self.clear_log_btn = QPushButton("Clear")
        self.clear_log_btn.setObjectName("ghostBtn")
        self.clear_log_btn.setAutoDefault(False)
        self.clear_log_btn.clicked.connect(self._clear_log)
        log_header.addWidget(log_title)
        log_header.addStretch(1)
        log_header.addWidget(self.clear_log_btn)
        log_layout.addLayout(log_header)
        self.log_view = QPlainTextEdit()
        self.log_view.setReadOnly(True)
        self.log_view.setMaximumBlockCount(MAX_LOG_LINES)
        self.log_view.setMinimumHeight(120)
        self.log_view.setPlaceholderText("Live download and pacing events appear here…")
        log_layout.addWidget(self.log_view, 1)
        layout.addWidget(log_card, 2)

        self.refresh()

    def _default_site_changed(self, value: int) -> None:
        setter = getattr(self.service, "set_default_site_jobs", None)
        if setter is not None:
            setter(value)

    def _host_concurrency_changed(self, host: str, value: int) -> None:
        setter = getattr(self.service, "set_site_concurrency", None)
        if setter is not None:
            setter(host, value or None)

    def _clear_log(self) -> None:
        self._log_lines.clear()
        self.log_view.clear()

    def append_log(self, text: str) -> None:
        clean = printable(text)
        if not clean:
            return
        self._log_lines.append(clean)
        if len(self._log_lines) > MAX_LOG_LINES:
            self._log_lines = self._log_lines[-MAX_LOG_LINES:]
        color = _log_color(clean)
        escaped = html.escape(clean)
        self.log_view.appendHtml(f'<span style="color:{color};">{escaped}</span>')

    def refresh(self) -> None:
        default_limit = int(getattr(self.service, "default_site_jobs", 0) or 0)
        if self.default_site_spin.value() != default_limit:
            self.default_site_spin.blockSignals(True)
            self.default_site_spin.setValue(default_limit)
            self.default_site_spin.blockSignals(False)

        try:
            rows = self.service.host_pacing_snapshot()
        except Exception:
            rows = []
        overrides = dict(getattr(self.service, "site_concurrency", None) or {})
        hosts = [str(entry.get("host", "")) for entry in rows]
        rebuild = hosts != self._drawn_hosts
        if rebuild:
            for old_row in range(self.table.rowCount()):
                old = self.table.cellWidget(old_row, 6)
                if old is not None:
                    self.table.removeCellWidget(old_row, 6)
                    old.hide()
                    old.setParent(None)
                    old.deleteLater()
            self.table.setRowCount(len(rows))
            self._drawn_hosts = hosts

        for row_idx, entry in enumerate(rows):
            host = hosts[row_idx]
            priority = entry.get("priority")
            cooldown = float(entry.get("cooldown_left", 0.0) or 0.0)
            cells = (
                (0, host),
                (1, str(priority + 1) if isinstance(priority, int) else "—"),
                (2, str(entry.get("active", 0))),
                (3, str(entry.get("queued", 0))),
                (4, str(entry.get("paused", 0))),
                (5, str(entry.get("failed", 0))),
                (7, f"{cooldown:.1f}s" if cooldown > 0 else "Ready"),
            )
            for col_idx, text in cells:
                item = QTableWidgetItem(printable(text))
                if col_idx == 7:
                    item.setForeground(QColor(theme.WARNING if cooldown > 0 else theme.SUCCESS))
                self.table.setItem(row_idx, col_idx, item)

            spin_val = int(overrides.get(host, 0) or 0)
            spin = self.table.cellWidget(row_idx, 6) if not rebuild else None
            if spin is None:
                spin = QSpinBox()
                spin.setRange(0, 10)
                spin.setSpecialValueText("Auto")
                spin.setAccessibleName(f"Max concurrent for {printable(host)}")
                spin.setToolTip("Max concurrent downloads for this host (Auto uses rule/default).")
                spin.setValue(spin_val)
                spin.valueChanged.connect(partial(self._host_concurrency_changed, host))
                self.table.setCellWidget(row_idx, 6, spin)
            elif spin.value() != spin_val:
                spin.blockSignals(True)
                spin.setValue(spin_val)
                spin.blockSignals(False)

        cookie_path = _cookies_path(self.service)
        if cookie_path:
            exists = os.path.isfile(cookie_path)
            name = os.path.basename(cookie_path)
            if exists:
                self.cookie_pill.setText("Loaded")
                self.cookie_pill.setStyleSheet(
                    f"color: {theme.SUCCESS}; border-color: {theme.SUCCESS};"
                )
                self.cookie_detail.setText(
                    f"Active file: {printable(name)} (contents hidden for privacy)."
                )
            else:
                self.cookie_pill.setText("Missing")
                self.cookie_pill.setStyleSheet(
                    f"color: {theme.DANGER}; border-color: {theme.DANGER};"
                )
                self.cookie_detail.setText(f"Configured file not found: {printable(name)}.")
        else:
            browser = getattr(getattr(self.service, "manager", None), "cookies_from_browser", "")
            if browser:
                self.cookie_pill.setText("Browser")
                self.cookie_pill.setStyleSheet("")
                self.cookie_detail.setText(
                    f"Reading sign-in cookies from {printable(str(browser).capitalize())}; "
                    "no cookies.txt imported."
                )
            else:
                self.cookie_pill.setText("Off")
                self.cookie_pill.setStyleSheet("")
                self.cookie_detail.setText(
                    "No cookies.txt file imported. Configure one in Settings for signed-in sites."
                )


class _Editor(QWidget):
    """Base of the editors: a table, Add/Remove/Save buttons and a line for what went wrong."""

    def __init__(self, service: AppService, headings: tuple[str, ...], parent=None):
        super().__init__(parent)
        self.service = service
        self.table = _table(headings)
        self.add_button = QPushButton("Add")
        self.remove_button = QPushButton("Remove")
        self.save_button = QPushButton("Save")
        self.save_button.setObjectName("accentBtn")
        self.save_button.setDefault(True)
        for button in (self.add_button, self.remove_button, self.save_button):
            button.setAutoDefault(False)
        self.message = QLabel()
        self.message.setObjectName("meta")
        self.message.setTextFormat(Qt.TextFormat.PlainText)
        self.message.setWordWrap(True)
        row = _flow_widget([self.add_button, self.remove_button, self.save_button])
        card, card_layout = _glass_card((12, 10, 12, 10))
        card_layout.addWidget(self.table, 1)
        card_layout.addWidget(self.message)
        card_layout.addWidget(row)
        self.layout_ = QVBoxLayout(self)
        self.layout_.setContentsMargins(0, 0, 0, 0)
        self.layout_.addWidget(card, 1)
        self.add_button.clicked.connect(self.add_row)
        self.remove_button.clicked.connect(self.remove_rows)
        self.save_button.clicked.connect(self.save)

    def add_row(self) -> None:
        raise NotImplementedError

    def remove_rows(self) -> None:
        for row in sorted({i.row() for i in self.table.selectedIndexes()}, reverse=True):
            self.table.removeRow(row)

    def save(self) -> bool:
        manager = self.service.manager
        settings = manager.settings
        try:
            manager.save_settings(self.collect(settings))
        except ValueError as error:
            self.message.setText(printable(str(error)))
            return False
        self.message.setText("Saved.")
        return True

    def collect(self, settings):
        raise NotImplementedError

    def load(self) -> None:
        raise NotImplementedError


class SchedulerPage(QWidget):
    """Time windows when downloads may run, and what happens when the queue empties."""

    def __init__(self, service: AppService, parent=None):
        super().__init__(parent)
        self.service = service
        page, layout = _page(
            "Scheduler",
            "Downloads run only inside these windows. With no enabled rule they always run.",
        )
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(page)
        self.editor = _ScheduleEditor(service)
        layout.addWidget(self.editor, 1)
        finish_card, finish_layout = _glass_card((14, 10, 14, 10))
        self.finish = QComboBox()
        self.finish.setAccessibleName("When the queue finishes")
        for action in ON_FINISH:
            self.finish.addItem(FINISH_LABELS[action], action)
        form = QFormLayout()
        form.addRow("When the queue &finishes", self.finish)
        finish_layout.addLayout(form)
        layout.addWidget(finish_card)
        self.editor.save_button.clicked.disconnect()
        self.editor.save_button.clicked.connect(self.save)
        self.table = self.editor.table
        self.load()

    def load(self) -> None:
        self.editor.load()
        settings = self.service.manager.settings
        self.finish.setCurrentIndex(max(0, self.finish.findData(settings.on_queue_finish)))

    def save(self) -> bool:
        manager = self.service.manager
        settings = self.editor.collect(manager.settings)
        settings.on_queue_finish = self.finish.currentData()
        try:
            manager.save_settings(settings)
        except ValueError as error:
            self.editor.message.setText(printable(str(error)))
            return False
        self.editor.message.setText("Saved.")
        return True


class _ScheduleEditor(_Editor):
    START, END, FIRST_DAY = 1, 2, 3

    def __init__(self, service: AppService, parent=None):
        super().__init__(service, ("On", "From", "Until", *DAYS), parent)
        self.table.horizontalHeader().setStretchLastSection(False)

    def load(self) -> None:
        self.table.setRowCount(0)
        for rule in self.service.manager.settings.schedule:
            self.add_row(rule)
        self.message.clear()

    def add_row(self, rule: ScheduleRule | bool = False) -> None:  # clicked(bool) passes False
        rule = rule if isinstance(rule, ScheduleRule) else ScheduleRule("22:00", "07:00")
        row = self.table.rowCount()
        self.table.insertRow(row)
        on = QCheckBox()
        on.setChecked(rule.enabled)
        on.setAccessibleName("Enabled")
        self.table.setCellWidget(row, 0, on)
        for column, value, hint in ((1, rule.start, "HH:MM"), (2, rule.end or "", "midnight")):
            edit = QLineEdit(value)
            edit.setPlaceholderText(hint)
            edit.setMaximumWidth(80)
            edit.setAccessibleName("From" if column == 1 else "Until")
            self.table.setCellWidget(row, column, edit)
        for day in range(7):
            box = QCheckBox()
            box.setChecked(day in rule.days)
            box.setAccessibleName(DAYS[day])
            self.table.setCellWidget(row, self.FIRST_DAY + day, box)

    def rules(self) -> list[ScheduleRule]:
        found = []
        for row in range(self.table.rowCount()):
            cell = self.table.cellWidget
            days = tuple(d for d in range(7) if cell(row, self.FIRST_DAY + d).isChecked())
            found.append(
                ScheduleRule(
                    cell(row, 1).text().strip(),
                    cell(row, 2).text().strip() or None,
                    days,
                    cell(row, 0).isChecked(),
                )
            )
        return found

    def collect(self, settings):
        return replace(settings, schedule=self.rules())


class HistoryPage(QWidget):
    """Finished and failed downloads, searchable (Library)."""

    def __init__(self, service: AppService, parent=None):
        super().__init__(parent)
        self.service = service
        self.offset = 0
        self.total = 0
        page, layout = _page("History", "Search completed and failed downloads in your library.")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(page)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search address, file or title")
        self.search.setClearButtonEnabled(True)
        self.search.setMinimumWidth(220)
        self.search.setAccessibleName("Search history")
        self.category = QComboBox()
        self.category.setAccessibleName("Category")
        self.category.addItem("All types", "")
        for name in EXTENSIONS:
            self.category.addItem(name, name)
        self.category.addItem("Other", "Other")
        self.status = QComboBox()
        self.status.setAccessibleName("Result")
        for label, value in (("Done and failed", ""), ("Done", "done"), ("Failed", "failed")):
            self.status.addItem(label, value)
        filter_card, filter_layout = _glass_card((12, 10, 12, 10))
        filter_layout.addWidget(_flow_widget([self.search, self.category, self.status]))
        layout.addWidget(filter_card)

        table_card, table_layout = _glass_card((10, 10, 10, 10))
        self.table = _table(("Name", "Site", "Size", "Result", "Added"))
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setColumnWidth(0, 300)
        self.table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        table_layout.addWidget(self.table, 1)
        self.prev = QPushButton("Previous")
        self.next = QPushButton("Next")
        self.count = QLabel()
        self.count.setObjectName("meta")
        pager = QHBoxLayout()
        pager.addWidget(self.count)
        pager.addStretch()
        pager.addWidget(self.prev)
        pager.addWidget(self.next)
        table_layout.addLayout(pager)
        layout.addWidget(table_card, 1)

        self.jobs: list = []
        self.search.textChanged.connect(self._filtered)
        self.category.currentIndexChanged.connect(self._filtered)
        self.status.currentIndexChanged.connect(self._filtered)
        self.prev.clicked.connect(self._previous)
        self.next.clicked.connect(self._next)
        self.table.cellDoubleClicked.connect(self._open)

    def _filtered(self, *_) -> None:
        self.offset = 0
        self.reload()

    def _previous(self) -> None:
        self.offset = max(0, self.offset - PAGE)
        self.reload()

    def _next(self) -> None:
        self.offset += PAGE
        self.reload()

    def reload(self) -> None:
        page = self.service.manager.search_history(
            self.search.text().strip(),
            category=self.category.currentData(),
            status=self.status.currentData(),
            limit=PAGE,
            offset=self.offset,
        )
        self.jobs, self.total = page.items, page.total
        self.table.setRowCount(len(page.items))
        for row, job in enumerate(page.items):
            cells = (
                joblist.name(job),
                joblist.site_of(job),
                size_text(job),
                job.status if not job.error else f"{job.status}: {job.error}",
                joblist.added_text(job.created_at),
            )
            for column, text in enumerate(cells):
                item = QTableWidgetItem(printable(text))
                if column == 3:
                    item.setForeground(QColor(theme.status_color(job.status)))
                self.table.setItem(row, column, item)
        end = self.offset + len(page.items)
        self.count.setText(f"{self.offset + 1 if page.items else 0}-{end} of {self.total}")
        self.prev.setEnabled(self.offset > 0)
        self.next.setEnabled(end < self.total)

    def _open(self, row: int, _column: int) -> None:
        job = self.jobs[row]
        if job.status == "done" and job.path and os.path.isfile(job.path):
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(job.path)))

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self.reload()


def _compressed_text(before: int, after: int) -> str:
    if before > 0 and after < before:
        pct = round((before - after) * 100 / before)
        return f"Compressed {human(before)} → {human(after)} (-{pct}%)"
    return f"Compressed {human(before)} → {human(after)}"


def _preset_label(preset: str | None) -> str:
    if not preset or preset == "off":
        return "—"
    return COMPRESS_LABELS.get(preset, preset)


def _queued_text(preset: str | None) -> str:
    return f"Queued ({_preset_label(preset)})"


class CompressPage(QWidget):
    """Compress finished videos later, one at a time, at low priority."""

    def __init__(self, service: AppService, parent=None):
        super().__init__(parent)
        self.service = service
        self.status: dict[int, str] = {}  # live text per job id, from the compress events
        self._states: dict[int, str] = {}  # queued, compressing, skipped, or failed
        self._active_id: int | None = None
        self._active_pct: int = 0
        self.jobs: list = []
        self._listener: asyncio.Task | None = None
        page, layout = _page(
            "Compress",
            "Shrink finished videos to H.265. Originals are kept unless the result is smaller.",
        )
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(page)

        status_card, status_layout = _glass_card((12, 8, 12, 8))
        status_layout.setSpacing(6)
        self.mode_banner = QLabel("")
        self.mode_banner.setObjectName("meta")
        self.mode_banner.setWordWrap(True)
        status_layout.addWidget(self.mode_banner)
        active_row = QHBoxLayout()
        active_row.setContentsMargins(0, 0, 0, 0)
        active_row.setSpacing(10)
        self.active_label = QLabel("Idle")
        self.active_label.setObjectName("meta")
        self.active_bar = QProgressBar()
        self.active_bar.setRange(0, 100)
        self.active_bar.setValue(0)
        self.active_bar.setVisible(False)
        active_row.addWidget(self.active_label)
        active_row.addWidget(self.active_bar, 1)
        status_layout.addLayout(active_row)
        layout.addWidget(status_card)

        self.hide_done = QCheckBox("Hide already compressed")
        self.hide_done.setChecked(True)
        self.select_all = QPushButton("Select all")
        self.select_none = QPushButton("Select none")
        self.preset = QComboBox()
        self.preset.setAccessibleName("Compression preset")
        self.preset.setToolTip(
            "Used for the Compress tab (set in Settings; auto-compress has its own preset)"
        )
        for value, label in COMPRESS_LABELS.items():
            if value != "off":
                self.preset.addItem(label, value)
        default = service.manager.settings.tab_preset()
        self.preset.setCurrentIndex(
            max(0, self.preset.findData(default if default != "off" else "balanced"))
        )
        self.start = QPushButton("Compress selected")
        self.start.setObjectName("accentBtn")
        self.start.setDefault(True)
        self.stop = QPushButton("Stop")
        self.stop.setObjectName("dangerBtn")
        self.refresh_btn = QPushButton("Refresh")
        self.refresh_btn.setObjectName("ghostBtn")
        self.count_label = QLabel("0 videos ready")
        self.count_label.setObjectName("pill")
        for button in (self.select_all, self.select_none, self.start, self.stop, self.refresh_btn):
            button.setAutoDefault(False)

        action_card, action_layout = _glass_card((12, 10, 12, 10))
        action_layout.addWidget(
            _flow_widget(
                [
                    self.hide_done,
                    self.select_all,
                    self.select_none,
                    self.preset,
                    self.start,
                    self.stop,
                    self.refresh_btn,
                    self.count_label,
                ]
            )
        )
        layout.addWidget(action_card)

        table_card, table_layout = _glass_card((10, 10, 10, 10))
        self.table = _table(("", "Name", "Size", "Preset", "Status"))
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setColumnWidth(0, 32)
        self.table.setColumnWidth(1, 320)
        self.table.setColumnWidth(2, 96)
        self.table.setColumnWidth(3, 170)
        table_layout.addWidget(self.table, 1)
        note = QLabel("Runs at low priority so you can keep using your PC.")
        note.setObjectName("meta")
        table_layout.addWidget(note)
        layout.addWidget(table_card, 1)

        self.hide_done.toggled.connect(self.reload)
        self.select_all.clicked.connect(partial(self._check_all, True))
        self.select_none.clicked.connect(partial(self._check_all, False))
        self.start.clicked.connect(self.compress_selected)
        self.stop.clicked.connect(self.stop_all)
        self.refresh_btn.clicked.connect(self.reload)
        self.preset.activated.connect(self._preset_changed)
        self.reload()

    def _refresh_mode_banner(self) -> None:
        mode = self.service.manager.settings.compress
        if mode == "off":
            self.mode_banner.setText("Auto-compress on download: Off (compress here manually)")
        else:
            label = COMPRESS_LABELS.get(mode, mode)
            self.mode_banner.setText(f"Auto-compress on download: {label}")

    def _refresh_active(self) -> None:
        queued_count = sum(1 for state in self._states.values() if state == "queued")
        if self._active_id is not None:
            name = next(
                (joblist.name(job) for job in self.jobs if job.id == self._active_id),
                f"#{self._active_id}",
            )
            text = f"Compressing {name} · {self._active_pct}%"
            if queued_count:
                text = f"{text} · {queued_count} queued"
            self.active_label.setText(text)
            self.active_bar.setValue(self._active_pct)
            self.active_bar.setVisible(True)
        elif queued_count:
            self.active_label.setText(f"{queued_count} queued")
            self.active_bar.setValue(0)
            self.active_bar.setVisible(False)
        else:
            self.active_label.setText("Idle")
            self.active_bar.setValue(0)
            self.active_bar.setVisible(False)

    def _clear_preset_widget(self, row: int) -> None:
        old = self.table.cellWidget(row, 3)
        if old is not None:
            self.table.removeCellWidget(row, 3)
            old.hide()
            old.setParent(None)
            old.deleteLater()

    def _job_preset(self, job_id: int) -> str:
        for job in self.jobs:
            if job.id == job_id and job.compress_preset and job.compress_preset != "off":
                return job.compress_preset
        for job in self.service.manager.list():
            if job.id == job_id and job.compress_preset and job.compress_preset != "off":
                return job.compress_preset
        data = self.preset.currentData()
        return data if data and data != "off" else "balanced"

    def _inline_preset_changed(self, job_id: int, combo: QComboBox, *_) -> None:
        val = combo.currentData()
        if not val or val == "off":
            return
        self.service.manager.set_compress_preset([job_id], val)
        self.status[job_id] = _queued_text(val)
        for row, job in enumerate(self.jobs):
            if job.id == job_id and (item := self.table.item(row, 4)):
                item.setText(printable(self.status[job_id]))

    def _preset_changed(self, *_) -> None:
        """Save the picked preset to the queued jobs that are checked or selected."""
        ids = set(self.checked_ids())
        ids.update(
            self.jobs[i.row()].id for i in self.table.selectedIndexes() if i.row() < len(self.jobs)
        )
        queued = [j for j in ids if self._states.get(j) == "queued"]
        if queued:
            preset = self.preset.currentData()
            self.service.manager.set_compress_preset(queued, preset)
            for job_id in queued:
                self.status[job_id] = _queued_text(preset)
            self.reload()

    def _candidates(self) -> list:
        found = []
        for job in (j for j in self.service.manager.list() if j.status == "done"):
            if not job.path or category(job.path.name) != "Video" or not job.path.is_file():
                continue
            if self.hide_done.isChecked() and job.compressed_from and job.id not in self.status:
                continue
            found.append(job)
        return found

    def _status_text(self, job) -> str:
        if job.id in self.status:
            return self.status[job.id]
        if job.compressed_from:
            now = job.path.stat().st_size if job.path and job.path.is_file() else job.size
            return _compressed_text(job.compressed_from, now)
        return "Not compressed"

    def reload(self, *_) -> None:
        self._refresh_mode_banner()
        checked = set(self.checked_ids())
        self.jobs = self._candidates()
        old_rows = self.table.rowCount()
        for row in range(len(self.jobs), old_rows):
            self._clear_preset_widget(row)
        self.table.setRowCount(len(self.jobs))
        for row, job in enumerate(self.jobs):
            box = QTableWidgetItem()
            box.setFlags(Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled)
            box.setCheckState(
                Qt.CheckState.Checked if job.id in checked else Qt.CheckState.Unchecked
            )
            self.table.setItem(row, 0, box)
            size = job.path.stat().st_size if job.path and job.path.is_file() else job.size
            self.table.setItem(row, 1, QTableWidgetItem(printable(joblist.name(job))))
            self.table.setItem(row, 2, QTableWidgetItem(printable(human(size))))
            self._clear_preset_widget(row)
            if self._states.get(job.id) == "queued":
                combo = QComboBox()
                combo.setAccessibleName(f"Preset for {joblist.name(job)}")
                for value, label in COMPRESS_LABELS.items():
                    if value != "off":
                        combo.addItem(label, value)
                current = (
                    job.compress_preset
                    if job.compress_preset and job.compress_preset != "off"
                    else self.preset.currentData()
                )
                combo.setCurrentIndex(max(0, combo.findData(current)))
                combo.currentIndexChanged.connect(
                    partial(self._inline_preset_changed, job.id, combo)
                )
                self.table.setItem(row, 3, QTableWidgetItem(""))
                self.table.setCellWidget(row, 3, combo)
            else:
                self.table.setItem(row, 3, QTableWidgetItem(_preset_label(job.compress_preset)))
            self.table.setItem(row, 4, QTableWidgetItem(printable(self._status_text(job))))
        count = len(self.jobs)
        self.count_label.setText(f"{count} video{'s' if count != 1 else ''} ready")
        self._refresh_active()

    def checked_ids(self) -> list[int]:
        return [
            self.jobs[row].id
            for row in range(min(self.table.rowCount(), len(self.jobs)))
            if (item := self.table.item(row, 0)) and item.checkState() == Qt.CheckState.Checked
        ]

    def _check_all(self, on: bool) -> None:
        state = Qt.CheckState.Checked if on else Qt.CheckState.Unchecked
        for row in range(self.table.rowCount()):
            self.table.item(row, 0).setCheckState(state)

    def compress_selected(self) -> None:
        ids = self.checked_ids()
        if not ids:
            return
        if self._listener is None or self._listener.done():  # one subscription for our lifetime
            queue = self.service.manager.subscribe_compress()
            self._listener = asyncio.ensure_future(self._listen(queue))
        preset = self.preset.currentData()
        accepted = self.service.manager.compress_later(ids, preset)
        for job_id in accepted:
            self._states[job_id] = "queued"
            self.status[job_id] = _queued_text(preset)
        if accepted:
            self.reload()

    def stop_all(self) -> None:
        asyncio.ensure_future(self.service.manager.cancel_compress())

    async def _listen(self, queue) -> None:
        manager = self.service.manager
        try:
            while True:
                self.apply(await queue.get())
        finally:
            manager.unsubscribe_compress(queue)

    def apply(self, event) -> None:
        if event.state in ("compressed", "cancelled"):
            self.status.pop(event.job_id, None)  # the table now reads it from the database
            self._states.pop(event.job_id, None)
            if self._active_id == event.job_id:
                self._active_id = None
                self._active_pct = 0
            self.reload()
            return
        prev_state = self._states.get(event.job_id)
        self._states[event.job_id] = event.state
        if event.state == "queued":
            text = _queued_text(self._job_preset(event.job_id))
        elif event.state == "compressing":
            self._active_id = event.job_id
            self._active_pct = event.pct
            text = f"Compressing {event.pct}%"
        elif event.state == "skipped":
            if self._active_id == event.job_id:
                self._active_id = None
                self._active_pct = 0
            text = f"Skipped: {event.reason}"
        else:  # failed
            if self._active_id == event.job_id:
                self._active_id = None
                self._active_pct = 0
            text = f"Failed: {event.reason}"
        self.status[event.job_id] = text
        if (event.state == "queued" and prev_state != "queued") or (
            prev_state == "queued" and event.state != "queued"
        ):
            self.reload()
            return
        for row, job in enumerate(self.jobs):
            if job.id == event.job_id and (item := self.table.item(row, 4)):
                item.setText(printable(self.status.get(job.id, "Not compressed")))
        self._refresh_active()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        for job_id in [j for j, t in self.status.items() if t.startswith(("Skipped", "Failed"))]:
            del self.status[job_id]  # stale results from an earlier run
            self._states.pop(job_id, None)
        self.reload()

    def closeEvent(self, event) -> None:
        if self._listener:
            self._listener.cancel()
        super().closeEvent(event)


class _ProfileEditor(_Editor):
    def __init__(self, service: AppService, parent=None):
        super().__init__(service, ("Name", "Limit (MiB/s, 0 = unlimited)"), parent)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)

    def load(self) -> None:
        self.table.setRowCount(0)
        for profile in self.service.manager.settings.profiles:
            self.add_row(profile)
        self.message.clear()

    def add_row(self, profile: SpeedProfile | bool = False) -> None:
        profile = profile if isinstance(profile, SpeedProfile) else SpeedProfile("New profile", MIB)
        row = self.table.rowCount()
        self.table.insertRow(row)
        self.table.setItem(row, 0, QTableWidgetItem(profile.name))
        spin = QDoubleSpinBox()
        spin.setRange(0, 100000)
        spin.setDecimals(2)
        spin.setValue(profile.limit / MIB)
        self.table.setCellWidget(row, 1, spin)

    def collect(self, settings):
        profiles = [
            SpeedProfile(
                self.table.item(row, 0).text().strip(),
                int(self.table.cellWidget(row, 1).value() * MIB),
            )
            for row in range(self.table.rowCount())
        ]
        return replace(settings, profiles=profiles)


class _RuleEditor(_Editor):
    def __init__(self, service: AppService, parent=None):
        super().__init__(
            service,
            (
                "Site (e.g. *.example.com)",
                "Type",
                "Folder",
                "Speed profile",
                "Connections",
                "Max concurrent",
            ),
            parent,
        )
        self.table.setColumnWidth(0, 200)
        self.table.setColumnWidth(2, 220)

    def load(self) -> None:
        self.table.setRowCount(0)
        for rule in self.service.manager.settings.site_rules:
            self.add_row(rule)
        self.message.clear()

    def add_row(self, rule: SiteRule | bool = False) -> None:
        rule = rule if isinstance(rule, SiteRule) else SiteRule()
        row = self.table.rowCount()
        self.table.insertRow(row)
        self.table.setItem(row, 0, QTableWidgetItem(rule.host or ""))
        kind = QComboBox()
        kind.addItem("Any", "")
        for name in (*EXTENSIONS, "Other"):
            kind.addItem(name, name)
        kind.setCurrentIndex(max(0, kind.findData(rule.category or "")))
        self.table.setCellWidget(row, 1, kind)
        self.table.setItem(row, 2, QTableWidgetItem(rule.folder or ""))
        profile = QComboBox()
        profile.addItem("Current", "")
        for p in self.service.manager.settings.profiles:
            profile.addItem(p.name, p.name)
        profile.setCurrentIndex(max(0, profile.findData(rule.profile or "")))
        self.table.setCellWidget(row, 3, profile)
        spin = QSpinBox()
        spin.setRange(0, 32)
        spin.setSpecialValueText("Default")
        spin.setValue(rule.max_segments or 0)
        self.table.setCellWidget(row, 4, spin)
        max_concurrent = QSpinBox()
        max_concurrent.setRange(0, 10)
        max_concurrent.setSpecialValueText("Auto")
        max_concurrent.setValue(getattr(rule, "max_concurrent", None) or 0)
        self.table.setCellWidget(row, 5, max_concurrent)

    def _text(self, row: int, column: int) -> str | None:
        return self.table.item(row, column).text().strip() or None

    def collect(self, settings):
        rules = []
        for row in range(self.table.rowCount()):
            text = partial(self._text, row)
            rules.append(
                SiteRule(
                    host=text(0),
                    category=self.table.cellWidget(row, 1).currentData() or None,
                    folder=text(2),
                    profile=self.table.cellWidget(row, 3).currentData() or None,
                    max_segments=self.table.cellWidget(row, 4).value() or None,
                    max_concurrent=self.table.cellWidget(row, 5).value() or None,
                )
            )
        return replace(settings, site_rules=rules)


class SettingsPage(QWidget):
    def __init__(self, service: AppService, parent=None):
        super().__init__(parent)
        self.service = service
        page, layout = _page("Settings", "Smoked Obsidian Gold · Dark Mode Only.")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(page)
        self.tabs = QTabWidget()
        layout.addWidget(self.tabs, 1)
        self.general = GeneralForm(service)
        # Lock desktop appearance to Dark · Smoked Obsidian Gold (remove theme picker).
        theme_label = QLabel("Dark · Smoked Obsidian Gold")
        theme_label.setObjectName("pill")
        self.theme_label = theme_label
        theme_combo = getattr(self.general, "theme", None)
        if theme_combo is not None:
            theme_combo.hide()
            if (label_widget := self.general.form.labelForField(theme_combo)) is not None:
                label_widget.hide()
            self.general.form.setRowVisible(theme_combo, False)
        self.general.form.addRow("Appearance", self.theme_label)

        self.default_site_jobs = QSpinBox()
        self.default_site_jobs.setRange(0, 10)
        self.default_site_jobs.setSpecialValueText("Global max")
        self.default_site_jobs.setAccessibleName("Default per-site limit")
        self.default_site_jobs.setToolTip(
            "Default max concurrent downloads per site (Global max follows Downloads at once)."
        )
        self.default_site_jobs.setValue(int(getattr(service, "default_site_jobs", 0) or 0))
        self.general.form.addRow("Default &per-site limit", self.default_site_jobs)

        self.save_general = QPushButton("Save")
        self.save_general.setObjectName("accentBtn")
        self.save_general.setDefault(True)
        self.save_general.clicked.connect(self._save_general)
        general_card, general_card_layout = _glass_card((16, 14, 16, 14))
        general_card_layout.addWidget(self.general)
        general_card_layout.addWidget(self.save_general, alignment=Qt.AlignmentFlag.AlignRight)
        general = QWidget()
        box = QVBoxLayout(general)
        box.setContentsMargins(0, 10, 0, 0)
        box.addWidget(general_card)
        box.addStretch()

        self.profiles = _ProfileEditor(service)
        self.rules = _RuleEditor(service)
        rules_tab = QWidget()
        rules_box = QVBoxLayout(rules_tab)
        rules_box.setContentsMargins(0, 10, 0, 0)
        hint = QLabel(
            "The first rule that matches a new download decides its folder, speed, connections"
            " and concurrency."
        )
        hint.setObjectName("meta")
        hint.setWordWrap(True)
        rules_box.addWidget(hint)
        rules_box.addWidget(self.rules)
        self.tabs.addTab(general, "General")
        self.tabs.addTab(self.profiles, "Speed profiles")
        self.tabs.addTab(rules_tab, "Site rules")
        self.profiles.save_button.clicked.connect(self.rules.load)  # profile names feed its menus

    def _save_general(self) -> None:
        self.general.apply()
        setter = getattr(self.service, "set_default_site_jobs", None)
        if setter is not None:
            setter(self.default_site_jobs.value())

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self.default_site_jobs.setValue(int(getattr(self.service, "default_site_jobs", 0) or 0))
        self.profiles.load()
        self.rules.load()
