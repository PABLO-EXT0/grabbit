"""Compress: finished videos made smaller, one at a time, at low priority."""

from __future__ import annotations

import asyncio
import os

from PySide6.QtCore import QPoint, QRect, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QLinearGradient, QPainter
from PySide6.QtWidgets import (
    QBoxLayout,
    QCheckBox,
    QHBoxLayout,
    QLabel,
    QMenu,
    QProgressBar,
    QVBoxLayout,
    QWidget,
)

from grabbit.core.__main__ import human, printable
from grabbit.core.categories import category

from . import art, joblist, pictures, theme
from .dialogs import COMPRESS_LABELS
from .look import ABOUT
from .pageui import NARROW, Page, PictureGrid, Segmented, Tile, button, label, margin_for
from .service import AppService

SHORT = {"light": "Light", "balanced": "Balanced", "small": "Small"}
MEANS = {
    "light": "Best quality, a smaller saving.",
    "balanced": "Good quality, a good saving.",
    "small": "The smallest file, with some loss you may see.",
}


def _compressed_text(before: int, after: int) -> str:
    if before > 0 and after < before:
        pct = round((before - after) * 100 / before)
        return f"Compressed {human(before)} → {human(after)} (-{pct}%)"
    return f"Compressed {human(before)} → {human(after)}"


def _preset_label(preset: str | None) -> str:
    if not preset or preset == "off":
        return ""
    return COMPRESS_LABELS.get(preset, preset)


def _queued_text(preset: str | None) -> str:
    return f"Queued ({_preset_label(preset)})"


class _Stage(QWidget):
    """The big picture: what is being compressed, or what is about to be."""

    def __init__(self):
        super().__init__()
        self.setObjectName("lit")  # its words stand on a darkened picture, day and night
        self.picture = QImage()
        self.setMinimumHeight(290)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(theme.MARGIN, 16, theme.MARGIN, 18)
        layout.setSpacing(8)
        layout.addStretch(1)
        self.title = label("", "section", wrap=True)
        self.detail = label("", wrap=True)
        self.bar = QProgressBar()
        self.bar.setRange(0, 100)
        self.stop = button("Stop")
        layout.addWidget(self.title)
        layout.addWidget(self.detail)
        layout.addWidget(self.bar)
        layout.addWidget(self.stop, 0, Qt.AlignmentFlag.AlignLeft)

    def set_picture(self, picture: QImage) -> None:
        if picture.cacheKey() != self.picture.cacheKey():
            self.picture = picture
            self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setClipPath(art.vessel(QRectF(self.rect()), 24))
        if self.picture.isNull():
            painter.fillRect(self.rect(), QColor(theme.current().paper))
            return
        painter.drawImage(
            QRectF(self.rect()), self.picture, art.cover(self.picture, self.width(), self.height())
        )
        # Dark enough behind the words for white on a white picture, clear above them.
        words = self.title.geometry().top() - 10
        start = min(words - 1, max(-40, words - 90))
        shade = QLinearGradient(0, start, 0, self.height())
        whole = max(1, self.height() - start)
        for at, alpha in ((0, 0), (min(0.99, (words - start) / whole), 160), (1, 215)):
            shade.setColorAt(at, QColor(11, 11, 28, alpha))
        painter.fillRect(self.rect(), shade)


class _Bars(QWidget):
    """Now and after, as two lines of the same scale."""

    def __init__(self):
        super().__init__()
        self.setFixedHeight(128)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)
        self.values: list[QLabel] = []
        for text in ("Now", "After, about"):
            row = QHBoxLayout()
            row.addWidget(label(text, "meta"), 0, Qt.AlignmentFlag.AlignBottom)
            row.addStretch(1)
            value = label("", "kpi")
            row.addWidget(value)
            self.values.append(value)
            layout.addLayout(row)
            layout.addSpacing(26)
        self.share = 1.0

    def set(self, now: str, after: str, share: float) -> None:
        self.values[0].setText(now)
        self.values[1].setText(after)
        self.share = share
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        self.layout().activate()
        for value, share, color in (
            (self.values[0], 1.0, QColor(theme.current().border)),
            (self.values[1], self.share, QColor(theme.ACCENT)),
        ):
            top = value.geometry().bottom() + 5
            painter.setBrush(color)
            painter.drawRoundedRect(QRect(0, top, round(self.width() * share), 18), 9, 9)


class CompressPage(Page):
    """Compress finished videos later, one at a time, at low priority."""

    def __init__(self, service: AppService, parent=None):
        super().__init__("Compress", parent)
        self.service = service
        self.status: dict[int, str] = {}  # live text per job id, from the compress events
        self._states: dict[int, str] = {}  # queued, compressing, skipped, or failed
        self._active_id: int | None = None
        self._active_pct: int = 0
        self._last_picked = 0
        self.jobs: list = []
        self._sizes: dict[int, int] = {}
        self._listener: asyncio.Task | None = None
        self.pictures = pictures.of(service)
        self.summary.setText(
            "Makes finished videos smaller with H.265. A file is only replaced if it shrinks."
        )

        self.stage = _Stage()
        self.active_label = self.stage.title
        self.active_bar = self.stage.bar
        self.stop = self.stage.stop

        self.preset = Segmented(
            [(SHORT[value], value) for value in COMPRESS_LABELS if value != "off"],
            "Compression preset",
        )
        for index in range(self.preset.count()):
            value = self.preset.itemData(index)
            self.preset.buttonAt(index).setToolTip(COMPRESS_LABELS[value])
        default = service.manager.settings.tab_preset()
        self.preset.setCurrentIndex(
            max(0, self.preset.findData(default if default != "off" else "balanced"))
        )
        self.means = label("", "meta", wrap=True)
        self.bars = _Bars()
        self.start = button("Compress", "accentBtn")
        self.start.setDefault(True)
        self.select_all = button("Select all")
        self.select_none = button("Select none")
        self.hide_done = QCheckBox("Hide already compressed")
        self.hide_done.setChecked(True)
        self.refresh_btn = button("Refresh", "ghostBtn")
        self.count_label = label("0 videos ready", "meta")
        self.mode_banner = label("", "meta", wrap=True)

        side = QWidget()
        side.setMaximumWidth(620)
        controls = QVBoxLayout(side)
        controls.setContentsMargins(0, 0, 0, 0)
        controls.setSpacing(12)
        controls.addStretch(1)
        controls.addWidget(self.preset)
        controls.addWidget(self.means)
        controls.addWidget(self.bars)
        row = QHBoxLayout()
        row.setSpacing(8)
        for widget in (self.start, self.select_all, self.select_none):
            row.addWidget(widget)
        row.addStretch(1)
        controls.addLayout(row)
        controls.addStretch(1)
        self.side = side

        self.top = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        self.top.setContentsMargins(theme.MARGIN, 0, theme.MARGIN, 0)
        self.top.setSpacing(36)
        self.top.addWidget(self.stage, 11)
        self.top.addWidget(side, 9)
        self.body.addLayout(self.top)

        self.tools = QHBoxLayout()
        self.tools.setContentsMargins(theme.MARGIN, 18, theme.MARGIN, 8)
        self.tools.setSpacing(12)
        self.tools.addWidget(self.count_label)
        self.tools.addStretch(1)
        self.tools.addWidget(self.hide_done)
        self.tools.addWidget(self.refresh_btn)
        self.body.addLayout(self.tools)

        self.grid = PictureGrid(self.pictures, "grid", "Videos to compress")
        self.body.addWidget(self.grid)
        self.empty = label("", "meta", wrap=True)
        self.empty.setContentsMargins(theme.MARGIN, 8, theme.MARGIN, 0)
        self.body.addWidget(self.empty)
        self.mode_banner.setContentsMargins(theme.MARGIN, 8, theme.MARGIN, 20)
        self.body.addWidget(self.mode_banner)
        self.body.addStretch(1)

        self.hide_done.toggled.connect(self.reload)
        self.select_all.clicked.connect(self._select_all)
        self.select_none.clicked.connect(self._select_none)
        self.start.clicked.connect(self.compress_selected)
        self.stop.clicked.connect(self.stop_all)
        self.refresh_btn.clicked.connect(self.reload)
        self.preset.activated.connect(self._preset_changed)
        self.preset.currentIndexChanged.connect(self._totals)
        self.grid.picked_changed.connect(self._picked)
        self.grid.chipped.connect(self._chip_clicked)
        self.pictures.changed.connect(self._picture_found)
        self.reload()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        width = event.size().width()
        narrow = width < NARROW
        side = margin_for(width)
        self.top.setDirection(
            QBoxLayout.Direction.TopToBottom if narrow else QBoxLayout.Direction.LeftToRight
        )
        self.top.setContentsMargins(side, 0, side, 0)
        self.side.setMaximumWidth(16777215 if narrow else 620)
        self.stage.setMinimumHeight(180 if narrow else 290)
        self.stage.setMaximumHeight(200 if narrow else 16777215)
        self.stage.layout().setContentsMargins(side, 16, side, 18)
        self.tools.setContentsMargins(side, 18, side, 8)
        for widget in (self.empty, self.mode_banner):
            margins = widget.contentsMargins()
            widget.setContentsMargins(side, margins.top(), side, margins.bottom())

    def _refresh_mode_banner(self) -> None:
        mode = self.service.manager.settings.compress
        if mode == "off":
            self.mode_banner.setText("Auto-compress on download: Off (compress here manually)")
        else:
            self.mode_banner.setText(f"Auto-compress on download: {_preset_label(mode)}")

    # --- the big picture and the estimate

    def _job(self, job_id: int | None):
        return next((job for job in self.jobs if job.id == job_id), None)

    def _refresh_active(self) -> None:
        queued = sum(1 for state in self._states.values() if state == "queued")
        picked = len(self.grid.picked)
        running = self._active_id is not None
        if running:
            job = self._job(self._active_id)
            name = joblist.name(job) if job else f"video {self._active_id}"
            self.active_label.setText(printable(f"Compressing {name}"))
            self.stage.detail.setText(
                f"{self._active_pct}%" + (f", {queued} more after this" if queued else "")
            )
            self.active_bar.setValue(self._active_pct)
        else:
            if queued:
                self.active_label.setText(f"{queued} queued")
            elif picked:
                self.active_label.setText(f"{picked} video{'' if picked == 1 else 's'} picked")
            else:
                self.active_label.setText("Pick videos below" if self.jobs else "No videos yet")
            self.stage.detail.setText("")
            self.active_bar.setValue(0)
        self.stage.detail.setVisible(running)
        self.active_bar.setVisible(running)
        self.stop.setVisible(running or queued > 0)
        lead = self._job(self._active_id) or self._job(self._last_picked)
        lead = lead if lead and (running or lead.id in self.grid.picked) else None
        lead = lead or next((j for j in self.jobs if j.id in self.grid.picked), None)
        lead = lead or (self.jobs[0] if self.jobs else None)
        if lead:
            self.pictures.want(lead)
        self.stage.set_picture(self.pictures.large(lead) if lead else art.leader("", "MP4"))

    def _totals(self, *_) -> None:
        preset = self.preset.currentData()
        share = ABOUT[preset]
        self.means.setText(MEANS[preset])
        picked = self.grid.picked
        if picked:
            total = sum(self._sizes.get(job_id, 0) for job_id in picked)
            self.bars.set(human(total), human(total * share), share)
        else:
            self.bars.set("100%", f"{round(share * 100)}%", share)
        self.start.setText(f"Compress {len(picked)}" if picked else "Compress")
        self.start.setEnabled(bool(picked))

    def _picked(self) -> None:
        if self.grid.current in self.grid.picked:
            self._last_picked = self.grid.current
        self._totals()
        self._refresh_active()

    def _picture_found(self, job_id: int) -> None:
        if self._job(job_id):
            self._refresh_active()

    def _select_all(self) -> None:
        self.grid.set_picked({job.id for job in self.jobs})

    def _select_none(self) -> None:
        self.grid.set_picked(set())

    # --- per-video presets

    def _job_preset(self, job_id: int) -> str:
        for job in (*self.jobs, *self.service.manager.list()):
            if job.id == job_id and job.compress_preset and job.compress_preset != "off":
                return job.compress_preset
        return self.preset.currentData()

    def preset_menu(self, job_id: int) -> QMenu:
        """The choices for one queued video."""
        menu = QMenu(self)
        menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        current = self._job_preset(job_id)
        for value, text in COMPRESS_LABELS.items():
            if value == "off":
                continue
            action = menu.addAction(text)
            action.setCheckable(True)
            action.setChecked(value == current)
            action.setData(value)
            action.triggered.connect(lambda _=False, v=value: self.set_job_preset(job_id, v))
        return menu

    def _chip_clicked(self, job_id: int, where: QPoint) -> None:
        self.preset_menu(job_id).popup(where)

    def set_job_preset(self, job_id: int, preset: str) -> None:
        if self._states.get(job_id) != "queued":
            return
        self.service.manager.set_compress_preset([job_id], preset)
        self.status[job_id] = _queued_text(preset)
        self.reload()

    def _preset_changed(self, *_) -> None:
        """Save the picked preset to the queued jobs that are picked or under the keyboard."""
        ids = set(self.grid.picked)
        if self.grid.hasFocus():
            ids.add(self.grid.current)
        queued = [j for j in ids if self._states.get(j) == "queued"]
        if queued:
            preset = self.preset.currentData()
            self.service.manager.set_compress_preset(queued, preset)
            for job_id in queued:
                self.status[job_id] = _queued_text(preset)
            self.reload()

    # --- the videos

    def _candidates(self) -> list:
        found = []
        for job in (j for j in self.service.manager.list() if j.status == "done"):
            if not job.path or category(job.path.name) != "Video" or not job.path.is_file():
                continue
            if self.hide_done.isChecked() and job.compressed_from and job.id not in self.status:
                continue
            found.append(job)
        return found

    def _size(self, job) -> int:
        return job.path.stat().st_size if job.path and job.path.is_file() else job.size or 0

    def _status_text(self, job) -> str:
        if job.id in self.status:
            return self.status[job.id]
        if job.compressed_from:
            return _compressed_text(job.compressed_from, self._size(job))
        return "Not compressed"

    def _tile(self, job) -> Tile:
        state = self._status_text(job)
        size = self._sizes[job.id]
        kind = self._states.get(job.id)
        chip = tag = ""
        if kind == "queued":
            chip = SHORT.get(self._job_preset(job.id), "")
            tag = "Queued"
        elif kind == "compressing":
            tag = state
        sub = human(size)
        if kind in ("skipped", "failed") or (not kind and job.compressed_from):
            sub = printable(state)
        name = printable(joblist.name(job))
        return Tile(
            job.id,
            job,
            os.path.splitext(name)[0],
            sub,
            tag=tag,
            bad=kind == "failed",
            chip=chip,
            state=state,
            tip=f"{name}\n{printable(state)}",
        )

    def reload(self, *_) -> None:
        self._refresh_mode_banner()
        self.jobs = self._candidates()
        self._sizes = {job.id: self._size(job) for job in self.jobs}
        # Also what waits without being asked for here: after a download, or before a restart.
        for job in self.jobs:
            if job.compress_queued and job.id not in self._states:
                self._states[job.id] = "queued"
                self.status[job.id] = _queued_text(job.compress_preset)
        if any(job.compress_queued for job in self.jobs):
            self._follow()
        self.grid.set_tiles([self._tile(job) for job in self.jobs])
        count = len(self.jobs)
        self.count_label.setText(f"{count} video{'s' if count != 1 else ''} ready")
        self.empty.setVisible(not count)
        self.empty.setText("Finished videos show up here, ready to be made smaller.")
        self.select_all.setEnabled(bool(count))
        self.select_none.setEnabled(bool(count))
        self._totals()
        self._refresh_active()

    def checked_ids(self) -> list[int]:
        return [job.id for job in self.jobs if job.id in self.grid.picked]

    def compress_selected(self) -> None:
        ids = self.checked_ids()
        if not ids:
            return
        self._follow()
        preset = self.preset.currentData()
        accepted = self.service.manager.compress_later(ids, preset)
        for job_id in accepted:
            self._states[job_id] = "queued"
            self.status[job_id] = _queued_text(preset)
        if accepted:
            self.reload()

    def _follow(self) -> None:
        """Hear how compressing goes: one subscription for our lifetime."""
        if self._listener is None or self._listener.done():
            try:
                asyncio.get_running_loop()
            except RuntimeError:  # not running yet; the next reload tries again
                return
            queue = self.service.manager.subscribe_compress()
            self._listener = asyncio.ensure_future(self._listen(queue))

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
            self.status.pop(event.job_id, None)  # now read from the database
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
        else:
            if self._active_id == event.job_id:
                self._active_id = None
                self._active_pct = 0
            text = f"{'Skipped' if event.state == 'skipped' else 'Failed'}: {event.reason}"
        self.status[event.job_id] = text
        if (event.state == "queued") != (prev_state == "queued"):
            self.reload()
            return
        if job := self._job(event.job_id):
            tile = self._tile(job)
            self.grid.tiles[self.jobs.index(job)] = tile
            self.grid.refresh_tile(job.id)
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
