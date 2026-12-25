"""A closer look at one file of the library: a pool of its site's ink that holds its picture, its
facts and everything you can do with it, and where a video is made smaller."""

from __future__ import annotations

import asyncio
import math
import os
from functools import partial
from pathlib import Path

from PySide6.QtCore import QElapsedTimer, QPoint, QPointF, QRect, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QCursor, QPainter, QPen
from PySide6.QtWidgets import (
    QAbstractButton,
    QApplication,
    QButtonGroup,
    QHBoxLayout,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from grabbit.core.__main__ import human, printable
from grabbit.core.api import Job

from . import art, joblist, pictures, sendto, theme
from .pageui import NARROW, Tile, _font, button, clear_layout, label
from .service import AppService
from .widgets import FlowLayout

# What is usually left of a video after compressing it. Only ever shown as "about".
ABOUT = {"light": 0.74, "balanced": 0.55, "small": 0.36}
SMALLER = (
    ("light", "Light", "Looks the same"),
    ("balanced", "Balanced", "Hardly any difference"),
    ("small", "Small", "A softer picture"),
)
OPEN_MS = 260


class _Film(QWidget):
    """The picture, in its soft shape."""

    def __init__(self, look: Look):
        super().__init__(look)
        self.look = look

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        picture = self.look.pictures.large(self.look.job)
        painter.setClipPath(art.vessel(QRectF(self.rect()), 24))
        painter.drawImage(
            QRectF(self.rect()), picture, art.cover(picture, self.width(), self.height())
        )


class Drop(QAbstractButton):
    """A choice drawn as a drop as big as the file would be."""

    MOST = 44  # the radius of the whole file

    def __init__(
        self, share: float, words: tuple[str, ...], on: str, off: str, *, small: bool = False
    ):
        super().__init__()
        self.share, self.small = share, small
        self.words = words[:2] if small else words
        self.setToolTip("" if len(words) < 3 else words[2])
        self.colors = on, off
        self.setCheckable(True)
        self.setAccessibleName(", ".join(words))
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def sizeHint(self) -> QSize:
        return QSize(112 if self.small else 158, 2 * self.MOST + (54 if self.small else 74))

    minimumSizeHint = sizeHint

    def paintEvent(self, event) -> None:
        on, off = self.colors
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        radius = self.MOST * math.sqrt(self.share)
        spot = QPointF(self.width() / 2, 2 * self.MOST + 2 - radius)
        ink = QColor(on)
        if not self.isCheckable():
            painter.setPen(QPen(ink, 3))
            radius -= 1.5
        else:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(ink if self.isChecked() else QColor(off))
        painter.drawEllipse(spot, radius, radius)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(ink)
        y = 2 * self.MOST + 8
        for row, words in enumerate(self.words):
            font = _font(14 if row else 17, bold=row < 2)
            font.setUnderline(not row and self.isChecked())
            painter.setFont(font)
            high = painter.fontMetrics().height()
            painter.drawText(QRect(0, y, self.width(), high), Qt.AlignmentFlag.AlignCenter, words)
            y += high
        if self.hasFocus():
            painter.setPen(QPen(ink, 2))
            painter.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 16, 16)


class Look(QWidget):
    """Covers the page it belongs to; a click beside the pool, or Escape, closes it."""

    open_file = Signal(int)
    folder = Signal(int)
    again = Signal(int)
    remove = Signal(int)
    more = Signal(int, QPoint)
    changed = Signal()
    closed = Signal()

    def __init__(self, page: QWidget, service: AppService, tile: Tile, size: int):
        super().__init__(page)
        self.service, self.pictures = service, pictures.of(service)
        self.job, self.title, self.size_now = tile.job, tile.title, size
        self.view = ""
        self.pct: int | None = None
        self.trouble = ""
        self._queue = None
        self._listener: asyncio.Task | None = None
        self._from = QRect()
        self._gone = False
        self._phase = 0.0 if not theme.still() else 1.0
        self._since = QElapsedTimer()
        self._timer = QTimer(self)
        self._timer.setInterval(16)
        self._timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._timer.timeout.connect(self._grow)

        self.host = joblist.site_of(self.job)
        self.ground, self.on = theme.pool_for(self.host)
        self.setAccessibleName(self.title)
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.inside = QWidget(self)
        self.inside.setObjectName("pool")
        self.inside.setStyleSheet(self._sheet())
        self.film = _Film(self)
        self.film.setParent(self.inside)
        self.name = label(self.title, "poolTitle", wrap=True)
        self.facts = label("", "poolFacts", wrap=True)
        self.file = label("", wrap=True)
        self.close_btn = button("", "poolClose")
        self.close_btn.setIcon(art._tinted("close", self.on))
        self.close_btn.setAccessibleName("Close")
        self.close_btn.setToolTip("Close (Esc)")
        self.close_btn.clicked.connect(self.close_soon)
        words = QVBoxLayout()
        words.setSpacing(6)
        words.addStretch(1)
        for each in (self.name, self.facts, self.file):
            words.addWidget(each)
        words.addStretch(1)
        self.top = QHBoxLayout()
        self.top.setSpacing(22)
        self.top.addWidget(self.film, 0, Qt.AlignmentFlag.AlignVCenter)
        self.top.addLayout(words, 1)
        self.top.addWidget(self.close_btn, 0, Qt.AlignmentFlag.AlignTop)
        self.body = QVBoxLayout()
        self.body.setSpacing(8)
        self.column = QVBoxLayout(self.inside)
        self.column.setSpacing(14)
        self.column.addLayout(self.top)
        self.column.addLayout(self.body)
        self.pictures.changed.connect(self._picture_found)
        self.show_view("wait" if self.job.compress_queued else "main")

    def _sheet(self) -> str:
        soft = QColor(self.on)
        soft.setAlpha(46)
        hover = f"rgba({soft.red()}, {soft.green()}, {soft.blue()}, {soft.alpha()})"
        return f"""
            QWidget#pool QLabel {{ color: {self.on}; font-weight: 600; }}
            QWidget#pool QLabel#poolTitle {{
                font-size: 28px; font-weight: 700; letter-spacing: -0.7px; }}
            QWidget#pool QLabel#poolFacts {{ font-size: 16px; }}
            QWidget#pool QLabel#poolBig {{
                font-size: 40px; font-weight: 700; letter-spacing: -1.4px; }}
            QWidget#pool QPushButton {{ color: {self.on}; border-color: {self.on}; }}
            QWidget#pool QPushButton:hover {{ background: {hover}; }}
            QWidget#pool QPushButton#accentBtn {{
                background: {self.on}; color: {self.ground}; border-color: {self.on}; }}
            QWidget#pool QPushButton#ghostBtn, QWidget#pool QPushButton#poolClose {{
                border-color: transparent; }}
            QWidget#pool QPushButton#ghostBtn {{ text-decoration: underline; }}
            QWidget#pool QPushButton#poolClose {{
                padding: 0; min-width: 34px; max-width: 34px; }}
            QWidget#pool QPushButton#accentBtn:focus {{ border: 3px solid {self.ground};
                outline: 0; }}
            QWidget#pool QPushButton:focus {{ border: 3px solid {self.on}; }}
            QWidget#pool QProgressBar {{ background: {hover}; }}
            QWidget#pool QProgressBar::chunk {{ background: {self.on}; }}
        """

    # --- what it says

    def set_job(self, job: Job, size: int) -> None:
        """The library was read again: show what changed."""
        if (job, size) == (self.job, self.size_now):
            return
        was, self.job, self.size_now = self.job, job, size
        if was.compress_queued and not job.compress_queued:
            self._unsubscribe()
            self.show_view("main")
        elif self.view != "choose":
            self.show_view("wait" if job.compress_queued else "main")

    def _is_there(self) -> bool:
        return bool(self.job.path) and os.path.isfile(self.job.path)

    def show_view(self, view: str) -> None:
        self.view = view
        job, there = self.job, self._is_there()
        clear_layout(self.body)
        parts = [human(self.size_now) if self.size_now else ""]
        if job.compressed_from and self.size_now:
            parts[0] += f", was {human(job.compressed_from)}"
        if job.max_height:
            parts.append(f"{job.max_height}p")
        if self.host:
            parts.append(f"from {printable(self.host)}")
        if added := joblist.added_text(job.created_at):
            parts.append(f"added {added.lower()}")
        self.facts.setText(", ".join(part for part in parts if part))
        self.file.setText(printable(joblist.name(job)))
        build = {"main": self._main, "choose": self._choose, "wait": self._wait}[view]
        self.first = build(job, there)
        self.fit()
        if self.isVisible():
            self.first.setFocus()

    def _say(self, text: str) -> None:
        if text:
            self.body.addWidget(label(text, wrap=True))

    def _row(self, *buttons: QPushButton) -> None:
        holder = QWidget()
        flow = FlowLayout(holder, spacing=10)
        for each in buttons:
            flow.addWidget(each)
        self.body.addWidget(holder)

    def _button(self, text: str, handler, name: str = "") -> QPushButton:
        made = button(text, name)
        made.clicked.connect(handler)
        return made

    def _main(self, job: Job, there: bool) -> QPushButton:
        send = lambda signal: partial(self._send, signal)  # noqa: E731
        first = []
        if job.status == "failed":
            self._say(printable(job.error or "It did not work."))
            first.append(self._button("Try again", send(self.again), "accentBtn"))
        elif not there:
            self._say("The file is not there any more. It was moved, renamed or deleted.")
            first.append(self._button("Download again", send(self.again), "accentBtn"))
        else:
            first.append(self._button("Open", send(self.open_file), "accentBtn"))
            first.append(self._button("Send to", self._send_to))
        if job.path or job.dest:
            first.append(self._button("Show in folder", send(self.folder)))
        saved = (job.compressed_from or 0) - self.size_now
        if there and job.compressed_from and saved > 0:
            share = round(100 * saved / job.compressed_from)
            self._say(f"{human(saved)} freed, {share}% smaller")
        elif there and joblist.type_of(job) == "Video" and self.size_now:
            first.append(self._button("Make smaller", partial(self.show_view, "choose")))
        self._say(self.trouble)
        more = self._button("More", self._more, "ghostBtn")
        more.setToolTip("Rename, copy the link, download again and the rest")
        self.more_btn = more
        self._row(*first, more, self._button("Remove", send(self.remove), "ghostBtn"))
        return first[0]

    def _send_to(self) -> None:
        menu = sendto.menu_for([Path(self.job.path)], self.window())
        menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        menu.popup(QCursor.pos())

    def _choose(self, job: Job, there: bool) -> QPushButton:
        pale = theme.tones_for(self.host)[3 if self.on == "#FFFFFF" else 1]
        small = self.width() < 720
        row = QWidget()
        flow = QHBoxLayout(row)
        flow.setContentsMargins(0, 0, 0, 0)
        flow.setSpacing(2)
        now = Drop(1.0, ("Now", human(self.size_now)), self.on, pale, small=small)
        now.setCheckable(False)
        now.setEnabled(False)
        flow.addWidget(now)
        self.drops = QButtonGroup(row)
        for preset, name, means in SMALLER:
            about = f"about {human(round(self.size_now * ABOUT[preset]))}"
            drop = Drop(ABOUT[preset], (name, about, means), self.on, pale, small=small)
            drop.setProperty("preset", preset)
            self.drops.addButton(drop)
            flow.addWidget(drop)
            drop.setChecked(preset == "balanced")
        flow.addStretch(1)
        self.body.addWidget(row)
        go = self._button("Make it smaller", self._squeeze, "accentBtn")
        self._row(go, self._button("Back", partial(self.show_view, "main"), "ghostBtn"))
        return self.drops.checkedButton()

    def _wait(self, job: Job, there: bool) -> QPushButton:
        self.progress = label("", "poolBig")
        self.body.addWidget(self.progress)
        self.bar = QProgressBar()
        self.bar.setRange(0, 100)
        self.bar.setTextVisible(False)
        self.body.addWidget(self.bar)
        self._say("You can close this, it goes on by itself.")
        self._show_pct()
        self._follow()
        return self.close_btn

    def _show_pct(self) -> None:
        if self.view == "wait":
            self.progress.setText(
                "Waiting for its turn" if self.pct is None else f"Making it smaller, {self.pct}%"
            )
            self.bar.setValue(self.pct or 0)

    # --- making it smaller

    def _squeeze(self) -> None:
        preset = self.drops.checkedButton().property("preset")
        self.pct, self.trouble = None, ""
        if self.service.manager.compress_later([self.job.id], preset):
            self.job.compress_queued = 1
            self.show_view("wait")
            self.changed.emit()
        else:
            self.trouble = "This file cannot be made smaller now."
            self.show_view("main")

    def _follow(self) -> None:
        if self._queue is None:
            try:
                loop = asyncio.get_running_loop()
            except RuntimeError:  # no event loop yet: the library's own reload tells the end
                return
            self._queue = self.service.manager.subscribe_compress()
            self._listener = loop.create_task(self._listen(self._queue))

    async def _listen(self, queue) -> None:
        while True:
            event = await queue.get()
            if event.job_id != self.job.id:
                continue
            if event.state == "compressing":
                self.pct = event.pct
                self._show_pct()
            elif event.state in ("compressed", "skipped", "failed", "cancelled"):
                if event.state in ("skipped", "failed"):
                    self.trouble = f"It stayed as it was: {printable(event.reason)}"
                self._queue_done()
                return

    def _queue_done(self) -> None:
        self._unsubscribe()
        self.job.compress_queued = 0
        self.show_view("main")
        self.changed.emit()  # reads the new size

    def _unsubscribe(self) -> None:
        if self._queue is not None:
            self.service.manager.unsubscribe_compress(self._queue)
            self._queue = None
        listener, self._listener = self._listener, None
        if listener is not None and listener is not _current_task():
            listener.cancel()

    # --- shape

    def come_from(self, box: QRect) -> None:
        """Open, growing out of `box` (the picture that was touched)."""
        self._from = box
        self.fit()
        self.show()
        self.raise_()
        self.setFocus()
        if self._phase < 1:
            self.inside.hide()
            self._since.start()
            self._timer.start()
        else:
            self._opened()

    def _grow(self) -> None:
        self._phase = min(1.0, self._since.elapsed() / OPEN_MS)
        if self._phase >= 1:
            self._timer.stop()
            self._opened()
        self.update()

    def _opened(self) -> None:
        self.inside.show()
        self.first.setFocus()

    def fit(self) -> None:
        """Take the size the contents need, inside the page."""
        page = self.parentWidget()
        self.setGeometry(page.rect())
        narrow = self.width() < NARROW
        low = self.height() < 420
        wide = min(800, self.width() - 16)
        side = 26 if narrow else 40
        self.column.setContentsMargins(side, 24 if low else 32, side, 24 if low else 32)
        film = 130 if self.width() < 480 else 190 if narrow or low else 330
        if self.view == "choose":
            film = min(film, 190)
        self.film.setFixedSize(film, round(film * 9 / 16))
        crowded = self.view == "choose" and self.height() < 460
        for each in (self.film, self.facts, self.file):
            each.setVisible(not crowded)
        for index in range(self.body.count()):
            self.body.itemAt(index).widget().show()  # a hidden one would not count below
        # The longest names stay a few lines; the whole name is in the tooltip.
        self.name.setMaximumHeight(4 * self.name.fontMetrics().lineSpacing())
        self.name.setToolTip(self.title)
        self.column.invalidate()
        self.column.activate()
        high = self.column.heightForWidth(wide) if self.column.hasHeightForWidth() else 0
        high = min(max(high, self.column.minimumSize().height()), self.height() - 12)
        self.box = QRect((self.width() - wide) // 2, (self.height() - high) // 2, wide, high)
        self.inside.setGeometry(self.box)
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        t = self._phase
        ease = 1 + 2.2 * (t - 1) ** 3 + 1.2 * (t - 1) ** 2  # a little beyond, then back
        a, b = QRectF(self._from), QRectF(self.box)
        box = QRectF(
            a.x() + (b.x() - a.x()) * ease,
            a.y() + (b.y() - a.y()) * ease,
            max(8.0, a.width() + (b.width() - a.width()) * ease),
            max(8.0, a.height() + (b.height() - a.height()) * ease),
        )
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(self.ground))
        painter.drawPath(art.pool(box, self.job.id))

    def _picture_found(self, job_id: int) -> None:
        if job_id == self.job.id:
            self.film.update()

    # --- hands

    def _send(self, signal, *_) -> None:
        job_id = self.job.id
        if signal is self.remove or signal is self.again:
            self.shut()
        signal.emit(job_id)

    def _more(self) -> None:
        corner = self.more_btn.mapToGlobal(QPoint(0, self.more_btn.height()))
        self.more.emit(self.job.id, corner)

    def mousePressEvent(self, event) -> None:
        # The second press of a double click lands here: that one opens the file.
        if self._phase >= 1 and not self.box.contains(event.position().toPoint()):
            self.close_soon()

    def mouseDoubleClickEvent(self, event) -> None:
        if self._phase < 1 or self._since.elapsed() < QApplication.doubleClickInterval():
            job_id = self.job.id
            self.shut()
            self.open_file.emit(job_id)
        else:
            self.mousePressEvent(event)

    def wheelEvent(self, event) -> None:
        event.accept()  # the page behind stays where it is

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.close_soon()
        else:
            super().keyPressEvent(event)

    def focusNextPrevChild(self, forward: bool) -> bool:
        """Tab stays inside while it is open."""
        stops = [
            w
            for w in self.inside.findChildren(QAbstractButton)
            if w.isEnabled() and w.isVisible() and w.focusPolicy() & Qt.FocusPolicy.TabFocus
        ]
        if stops:
            here = self.focusWidget()
            at = stops.index(here) if here in stops else (-1 if forward else 0)
            stops[(at + (1 if forward else -1)) % len(stops)].setFocus(
                Qt.FocusReason.TabFocusReason if forward else Qt.FocusReason.BacktabFocusReason
            )
        return True

    def close_soon(self) -> None:
        self.shut()

    def shut(self) -> None:
        if not self._gone:
            self._gone = True
            self._timer.stop()
            self._unsubscribe()
            self.hide()
            self.closed.emit()


def _current_task() -> asyncio.Task | None:
    try:
        return asyncio.current_task()
    except RuntimeError:
        return None
