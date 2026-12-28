"""Sites: each site large, its turn and its limits, then what happened."""

from __future__ import annotations

import html
import os
import time
from functools import partial

from PySide6.QtCore import QPointF, Qt, Signal
from PySide6.QtGui import QColor, QFontMetrics, QPainter
from PySide6.QtWidgets import QHBoxLayout, QPlainTextEdit, QSpinBox, QVBoxLayout, QWidget

from grabbit.core.__main__ import printable
from grabbit.core.settings import normalize_host

from . import theme
from .pageui import NARROW, Page, button, label, margin_for, no_wheel
from .service import AppService
from .widgets import FlowLayout

MAX_LOG_LINES = 250
COUNTS = (("active", "running"), ("queued", "waiting"), ("paused", "paused"), ("failed", "failed"))


def _cookies_path(service: AppService) -> str:
    manager = getattr(service, "manager", None)
    value = getattr(manager, "cookies_file", "")
    return value if isinstance(value, str) else ""


def _log_color(text: str) -> str:
    lower = text.casefold()
    p = theme.current()
    if any(word in lower for word in ("error", "fail", "exception", "timeout")):
        return p.danger
    if any(word in lower for word in ("warn", "busy", "cooldown", "429", "503", "retry")):
        return p.warning
    if any(word in lower for word in ("done", "complete", "finished", "saved", "ready")):
        return p.success
    return p.text


GAP = 52  # between a site's name and its controls: the drop of its ink sits there


class _Site(QWidget):
    """One site: its name on the left half, what it does and what you can do on the right."""

    def __init__(self, host: str):
        super().__init__()
        self.host = host
        shown = printable(host)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 12, 0, 12)
        row.setSpacing(GAP)
        who = QVBoxLayout()
        who.setSpacing(2)
        self.name = label(shown, "siteName")
        self.name.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.name.setToolTip(shown)
        self.name.setMinimumWidth(0)
        self.wait = label("Ready", "meta")
        self.wait.setAlignment(Qt.AlignmentFlag.AlignRight)
        who.addWidget(self.name)
        who.addWidget(self.wait)
        who.addStretch(1)
        row.addLayout(who, 2)
        does = QVBoxLayout()
        does.setSpacing(8)
        self.counts = label("", wrap=True)
        does.addWidget(self.counts)
        controls = QWidget()
        flow = FlowLayout(controls, spacing=8)
        self.up = button("↑", "square")
        self.up.setToolTip(f"Give {shown} an earlier turn")
        self.up.setAccessibleName(f"Move {shown} up")
        self.down = button("↓", "square")
        self.down.setToolTip(f"Give {shown} a later turn")
        self.down.setAccessibleName(f"Move {shown} down")
        self.limit = QSpinBox()
        self.limit.setRange(0, 10)
        self.limit.setSpecialValueText("Auto")
        self.limit.setSuffix(" at once")
        self.limit.setFixedWidth(130)
        self.limit.setAccessibleName(f"Downloads at once from {shown}")
        self.limit.setToolTip("How many download at once from this site (Auto follows the rules)")
        self.pause = button("Pause")
        self.pause.setToolTip(f"Pause {shown}'s downloads")
        self.resume = button("Resume")
        self.resume.setToolTip(f"Resume {shown}'s downloads")
        self.show_list = button("Show")
        self.show_list.setToolTip(f"List only {shown}'s downloads")
        self.only = button("Only this one")
        self.only.setToolTip("Resume this site's downloads and pause all others")
        self.others = button("Pause others")
        self.others.setToolTip("Pause every other site's downloads")
        for widget in (
            self.up,
            self.down,
            self.limit,
            self.pause,
            self.resume,
            self.only,
            self.others,
            self.show_list,
        ):
            flow.addWidget(widget)
        does.addWidget(controls)
        row.addLayout(does, 3)
        no_wheel(self)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(theme.ink_for(self.host)))
        name = self.name.geometry()
        painter.drawEllipse(QPointF(name.right() + GAP / 2, name.center().y() + 2), 9, 9)

    def fit(self, width: int) -> None:
        """The name, as large as the left half allows."""
        room = max(120, width * 2 // 5 - 20)
        size = 40 if width >= NARROW else 28
        font = self.name.font()
        font.setFamily(theme.DISPLAY)
        font.setBold(True)
        while size > 18:
            font.setPixelSize(size)
            if QFontMetrics(font).horizontalAdvance(self.host) <= room:
                break
            size -= 2
        self.name.setStyleSheet(
            f"font-family: '{theme.DISPLAY}'; font-weight: 700; font-size: {size}px;"
        )


class SitesLogsPage(Page):
    """Per-site order and limits, the sign-in file, and a log of what happened."""

    order_changed = Signal()
    only_requested = Signal(str)  # resume only this site
    others_requested = Signal(str)  # pause every other site
    pause_requested = Signal(str)
    resume_requested = Signal(str)
    show_requested = Signal(str)  # list its downloads

    def __init__(self, service: AppService, parent=None):
        super().__init__("Sites", parent)
        self.service = service
        self._log_lines: list[str] = []
        self._log_stamps: list[str] = []
        self._log_look = theme.current().name  # the palette its words were written in
        self.sites: dict[str, _Site] = {}
        self.hosts: list[str] = []
        self.summary.setText("Listed in the order they get their turn")

        row = QHBoxLayout()
        row.setSpacing(10)
        row.addStretch(1)
        row.addWidget(label("Downloads at once per site", "meta"))
        self.default_site_spin = QSpinBox()
        self.default_site_spin.setRange(0, 10)
        self.default_site_spin.setSpecialValueText("No limit")
        self.default_site_spin.setFixedWidth(130)
        self.default_site_spin.setAccessibleName("Default per-site limit")
        self.default_site_spin.setToolTip("For sites without a limit of their own")
        self.default_site_spin.setValue(int(service.default_site_jobs or 0))
        self.default_site_spin.valueChanged.connect(service.set_default_site_jobs)
        self.refresh_btn = button("Refresh", "ghostBtn")
        self.refresh_btn.clicked.connect(self.refresh)
        row.addWidget(self.default_site_spin)
        row.addWidget(self.refresh_btn)
        self.head.addLayout(row)

        column = QWidget()
        column.setMaximumWidth(1100)
        self.column = QVBoxLayout(column)
        self.column.setContentsMargins(theme.MARGIN, 0, theme.MARGIN, 24)
        self.column.setSpacing(0)
        self.empty = label("No sites with downloads waiting or running.", "meta", wrap=True)
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty.setContentsMargins(0, 20, 0, 20)
        self.column.addWidget(self.empty)
        self.rows = QVBoxLayout()
        self.column.addLayout(self.rows)

        heading = label("What happened", "section")
        heading.setAlignment(Qt.AlignmentFlag.AlignCenter)
        heading.setContentsMargins(0, 28, 0, 10)
        self.column.addWidget(heading)
        self.log_view = QPlainTextEdit()
        self.log_view.setReadOnly(True)
        self.log_view.setMaximumBlockCount(MAX_LOG_LINES)
        self.log_view.setFixedHeight(220)
        self.log_view.setPlaceholderText(
            "Downloads that start, finish or fail are listed here, newest last."
        )
        self.log_view.setAccessibleName("What happened")
        self.column.addWidget(self.log_view)
        self.clear_log_btn = button("Clear", "ghostBtn")
        self.clear_log_btn.clicked.connect(self._clear_log)
        self.column.addWidget(self.clear_log_btn, 0, Qt.AlignmentFlag.AlignRight)

        heading = label("Sign-in file", "section")
        heading.setAlignment(Qt.AlignmentFlag.AlignCenter)
        heading.setContentsMargins(0, 20, 0, 10)
        self.column.addWidget(heading)
        self.cookie_pill = label("Off", "pill")
        self.cookie_pill.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.cookie_detail = label("", "meta", wrap=True)
        self.cookie_detail.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.column.addWidget(self.cookie_pill)
        self.column.addWidget(self.cookie_detail)

        centred = QHBoxLayout()
        centred.addStretch(1)
        centred.addWidget(column, 100)
        centred.addStretch(1)
        self.body.addLayout(centred)
        self.body.addStretch(1)
        no_wheel(self)
        self.refresh()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        side = margin_for(event.size().width())
        self.column.setContentsMargins(side, 0, side, 24)
        self._fit()

    def _fit(self) -> None:
        width = min(1100, self.width()) - 2 * margin_for(self.width())
        for row in self.sites.values():
            row.fit(width)

    # --- the log

    def _clear_log(self) -> None:
        self._log_lines.clear()
        self._log_stamps.clear()
        self.log_view.clear()

    def append_log(self, text: str) -> None:
        clean = printable(text)
        if not clean:
            return
        self._log_lines = [*self._log_lines, clean][-MAX_LOG_LINES:]
        self._log_stamps = [*self._log_stamps, time.strftime("%H:%M")][-MAX_LOG_LINES:]
        self._write(self._log_stamps[-1], clean)

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        look = theme.current().name
        if hasattr(self, "log_view") and look != self._log_look:
            self._log_look = look
            self.log_view.clear()
            for stamp, text in zip(self._log_stamps, self._log_lines, strict=True):
                self._write(stamp, text)

    def _write(self, stamp: str, clean: str) -> None:
        self.log_view.appendHtml(
            f'<span style="color:{theme.MUTED};">{stamp}&nbsp;&nbsp;</span>'
            f'<span style="color:{_log_color(clean)};">{html.escape(clean)}</span>'
        )

    # --- the sites

    def _move(self, host: str, delta: int) -> None:
        # The engine only moves hosts it has an order for, so what is on screen is saved first.
        saved = self.service.site_order
        if saved[: len(self.hosts)] != self.hosts:
            self.service.set_site_order([*self.hosts, *(h for h in saved if h not in self.hosts)])
        self.service.move_site_priority(host, delta)
        self.refresh()
        self.order_changed.emit()

    def _limit_changed(self, host: str, value: int) -> None:
        self.service.set_site_concurrency(host, value or None)

    def refresh(self) -> None:
        """Cheap to call while downloads run: rows are kept and only their words change."""
        default = int(self.service.default_site_jobs or 0)
        if self.default_site_spin.value() != default:
            self.default_site_spin.blockSignals(True)
            self.default_site_spin.setValue(default)
            self.default_site_spin.blockSignals(False)

        entries = {str(e.get("host", "")): e for e in self.service.host_pacing_snapshot()}
        order = [normalize_host(h) for h in self.service.site_order]
        hosts = sorted(
            entries,
            key=lambda h: (order.index(h) if h in order else len(order), h),
        )
        for host in [h for h in self.sites if h not in hosts]:
            row = self.sites.pop(host)
            row.hide()
            row.setParent(None)
            row.deleteLater()
        added = False
        for place, host in enumerate(hosts):
            row = self.sites.get(host)
            if row is None:
                row = self.sites[host] = _Site(host)
                row.up.clicked.connect(partial(self._move, host, -1))
                row.down.clicked.connect(partial(self._move, host, 1))
                row.limit.valueChanged.connect(partial(self._limit_changed, host))
                row.pause.clicked.connect(partial(self.pause_requested.emit, host))
                row.resume.clicked.connect(partial(self.resume_requested.emit, host))
                row.show_list.clicked.connect(partial(self.show_requested.emit, host))
                row.only.clicked.connect(partial(self.only_requested.emit, host))
                row.others.clicked.connect(partial(self.others_requested.emit, host))
                added = True
            if self.rows.indexOf(row) != place:
                focus = row.window().focusWidget()
                self.rows.insertWidget(place, row)
                row.show()
                if focus is not None and row.isAncestorOf(focus):
                    focus.setFocus()
            self._fill(row, entries[host], place, len(hosts))
        self.hosts = hosts
        self.empty.setVisible(not hosts)
        if added:
            self._fit()
        self._refresh_cookies()

    def _fill(self, row: _Site, entry: dict, place: int, count: int) -> None:
        counts = [f"{entry.get(key, 0)} {word}" for key, word in COUNTS if entry.get(key, 0)]
        row.counts.setText(", ".join(counts) or "Nothing right now")
        wait = float(entry.get("cooldown_left", 0.0) or 0.0)
        row.wait.setText(
            f"Site busy, trying again in {int(wait + 0.99)} s" if wait > 0 else "Ready"
        )
        theme.set_tone(row.wait, "warning" if wait > 0 else "")
        row.pause.setEnabled(bool(entry.get("active", 0) or entry.get("queued", 0)))
        row.resume.setEnabled(bool(entry.get("paused", 0)))
        row.up.setEnabled(place > 0)
        row.down.setEnabled(place < count - 1)
        limit = int((self.service.site_concurrency or {}).get(row.host, 0) or 0)
        if row.limit.value() != limit and not row.limit.hasFocus():
            row.limit.blockSignals(True)
            row.limit.setValue(limit)
            row.limit.blockSignals(False)

    def _refresh_cookies(self) -> None:
        path = _cookies_path(self.service)
        tone = ""
        if path:
            name = printable(os.path.basename(path))
            if os.path.isfile(path):
                state, tone = "Loaded", "success"
                detail = f"Active file: {name} (contents stay hidden)."
            else:
                state, tone = "Missing", "danger"
                detail = f"Configured file not found: {name}."
        elif browser := getattr(self.service.manager, "cookies_from_browser", ""):
            state = "Browser"
            detail = f"Signing in with the cookies of {printable(str(browser).capitalize())}."
        else:
            state = "Off"
            detail = "No cookies.txt file. Add one in Settings for sites that need a sign-in."
        self.cookie_pill.setText(state)
        theme.set_tone(self.cookie_pill, tone)
        self.cookie_detail.setText(detail)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self.refresh()
