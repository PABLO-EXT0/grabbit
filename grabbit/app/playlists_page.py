"""Playlists: paste a playlist link, and one reel of pictures for each folder."""

from __future__ import annotations

import os
from collections import defaultdict
from functools import partial
from pathlib import Path

from PySide6.QtCore import QPoint, Qt, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLineEdit, QScrollArea, QVBoxLayout, QWidget

from grabbit.core.__main__ import printable
from grabbit.core.api import Job

from . import joblist, pictures, theme
from .pageui import Page, PictureGrid, Tile, button, label, margin_for
from .service import AppService


class _Sideways(QScrollArea):
    """Scrolls a reel sideways; an up-and-down wheel still scrolls the page."""

    def __init__(self, inner: QWidget):
        super().__init__()
        self.setWidget(inner)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)

    def wheelEvent(self, event) -> None:
        delta = event.angleDelta()
        sideways = delta.x()
        if event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
            sideways = sideways or delta.y()
        if not sideways:
            event.ignore()
            return
        bar = self.horizontalScrollBar()
        bar.setValue(bar.value() - sideways)
        event.accept()


class _Reel(QWidget):
    """One folder: its name, how much is saved in words and as a thin line, and the pictures."""

    def __init__(self, shared: pictures.Pictures):
        super().__init__()
        self.failed: list[int] = []
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 28)
        layout.setSpacing(10)
        self.top = QHBoxLayout()
        self.top.setContentsMargins(theme.MARGIN, 0, theme.MARGIN, 0)
        self.top.setSpacing(16)
        self.name = label("", "section")
        self.counts = label("", "meta")
        self.retry = button("Retry failed", "dangerBtn")
        self.top.addWidget(self.name)
        self.top.addWidget(self.counts)
        self.top.addStretch(1)
        self.top.addWidget(self.retry)
        layout.addLayout(self.top)
        self.line = _Line()
        row = QHBoxLayout()
        row.setContentsMargins(theme.MARGIN, 0, theme.MARGIN, 0)
        row.addWidget(self.line)
        self.line_row = row
        layout.addLayout(row)
        self.grid = PictureGrid(shared, "reel", "Videos")
        self.scroll = _Sideways(self.grid)
        layout.addWidget(self.scroll)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        side = margin_for(self.window().width())
        self.top.setContentsMargins(side, 0, side, 0)
        self.line_row.setContentsMargins(side, 0, side, 0)
        # The pictures run to the window's edge; their scrollbar keeps to the page's margins.
        self.scroll.horizontalScrollBar().setStyleSheet(
            f"QScrollBar:horizontal {{ margin: 0 {side}px; }}"
        )

    def fill(self, name: str, jobs: list[Job]) -> None:
        done = sum(1 for job in jobs if job.status == "done")
        running = sum(1 for job in jobs if job.status == "running")
        waiting = sum(1 for job in jobs if job.status in ("queued", "paused"))
        self.failed = [job.id for job in jobs if job.status == "failed"]
        self.name.setText(printable(name))
        parts = [f"{done} of {len(jobs)} saved"]
        if running:
            parts.append(f"{running} running")
        if waiting:
            parts.append(f"{waiting} waiting")
        if self.failed:
            parts.append(f"{len(self.failed)} failed")
        self.counts.setText(", ".join(parts))
        self.retry.setVisible(bool(self.failed))
        self.line.set_share(done / max(1, len(jobs)))
        words = {"queued": "Waiting", "paused": "Paused", "failed": "Failed"}
        tiles = []
        for job in sorted(jobs, key=lambda j: (joblist.name(j).casefold(), j.id)):
            title = printable(joblist.name(job))
            stem, ext = os.path.splitext(title)
            title = stem if 1 < len(ext) <= 6 else title
            tag = words.get(job.status, "")
            if job.status == "running":
                tag = f"{int(100 * job.downloaded / job.size)}%" if job.size else "Running"
            tiles.append(Tile(job.id, job, title, tag=tag, bad=job.status == "failed"))
        self.grid.set_tiles(tiles)
        high = self.grid.height() + 10
        if self.scroll.height() != high:
            self.scroll.setFixedHeight(high)


class _Line(QFrame):
    """How much of a playlist is saved."""

    def __init__(self):
        super().__init__()
        self.share = 0.0
        self.setFixedHeight(6)

    def set_share(self, share: float) -> None:
        if share != self.share:
            self.share = share
            self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        for share, color in ((1.0, theme.ELEVATED), (self.share, theme.ACCENT)):
            if share:
                painter.setBrush(QColor(color))
                painter.drawRoundedRect(0, 0, max(6, round(self.width() * share)), 6, 3, 3)


class PlaylistsPage(Page):
    """Grouped view of active and recent playlist or batch download folders."""

    retry_failed_requested = Signal()
    retry_requested = Signal(list)  # job ids of one folder
    list_requested = Signal(str)  # a playlist or channel link
    chosen = Signal(int)
    menu = Signal(int, QPoint)

    def __init__(self, service: AppService, parent=None):
        super().__init__("Playlists", parent)
        self.service = service
        self.pictures = pictures.of(service)
        self.reels: dict[str, _Reel] = {}
        self._seen: tuple | None = None

        self.link = QLineEdit()
        self.link.setPlaceholderText("Paste a playlist or channel link")
        self.link.setAccessibleName("Playlist or channel link")
        self.link.setClearButtonEnabled(True)
        self.link.setMaximumWidth(620)
        self.list_btn = button("List videos", "accentBtn")
        self.retry_all = button("Retry failed")
        row = QHBoxLayout()
        row.setSpacing(8)
        row.addWidget(self.link, 5)
        row.addWidget(self.list_btn)
        row.addStretch(1)
        row.addWidget(self.retry_all)
        self.head.addLayout(row)

        self.empty = label(
            "No playlists yet. Paste a link above and choose what to save. Each playlist gets "
            "its own folder, and shows here with its pictures.",
            "meta",
            wrap=True,
        )
        self.empty.setContentsMargins(theme.MARGIN, 12, theme.MARGIN, 0)
        self.body.addWidget(self.empty)
        self.groups_layout = QVBoxLayout()
        self.groups_layout.setContentsMargins(0, 8, 0, 0)
        self.groups_layout.setSpacing(0)
        self.body.addLayout(self.groups_layout)
        self.body.addStretch(1)

        self.list_btn.clicked.connect(self._list)
        self.link.returnPressed.connect(self._list)
        self.retry_all.clicked.connect(self.retry_failed_requested)
        self.refresh()

    def _list(self) -> None:
        if url := self.link.text().strip():
            self.link.clear()
            self.list_requested.emit(url)
        else:
            self.link.setFocus()

    def _group_jobs(self, jobs: list) -> list[tuple[str, str, list]]:
        """(folder, name, jobs) for every folder that holds a playlist or a batch."""
        root = Path(self.service.settings.folder).expanduser().resolve()
        buckets: dict[str, list] = defaultdict(list)
        for job in jobs:
            dest = str(job.dest or "")
            if dest.endswith(os.sep) or os.path.isdir(dest):
                folder = dest.rstrip(os.sep)
            else:
                folder = os.path.dirname(dest)
            if folder:
                buckets[folder].append(job)
        groups = []
        for folder, items in buckets.items():
            try:
                resolved = Path(folder).expanduser().resolve()
            except OSError:
                resolved = root
            if (resolved != root and root in resolved.parents) or len(items) > 1:
                name = os.path.basename(folder) or folder
                groups.append((folder, "Download folder" if resolved == root else name, items))
        groups.sort(
            key=lambda g: (
                g[1] == "Download folder",  # not a playlist: after the playlists
                -sum(1 for j in g[2] if j.status in ("running", "queued")),
                g[1].casefold(),
            )
        )
        return groups

    def refresh(self, jobs=None) -> None:
        """Cheap to call while downloads run: reels are kept, so focus and scroll stay."""
        jobs = list(self.service.jobs() if jobs is None else jobs)
        seen = tuple((j.id, j.status, j.dest, j.downloaded, j.size) for j in jobs)
        if seen == self._seen:
            return
        self._seen = seen
        groups = self._group_jobs(jobs)
        keys = [folder for folder, _, _ in groups]
        for folder in [f for f in self.reels if f not in keys]:
            reel = self.reels.pop(folder)
            reel.hide()
            reel.setParent(None)
            reel.deleteLater()
        for place, (folder, name, items) in enumerate(groups):
            reel = self.reels.get(folder)
            if reel is None:
                reel = self.reels[folder] = _Reel(self.pictures)
                reel.retry.clicked.connect(partial(self._retry, folder))
                reel.grid.chosen.connect(self.chosen)
                reel.grid.opened.connect(self.chosen)
                reel.grid.menu.connect(self.menu)
            if self.groups_layout.indexOf(reel) != place:
                self.groups_layout.insertWidget(place, reel)
                reel.show()
            reel.fill(name, items)
        count = len(groups)
        self.summary.setText(
            f"{count} folder{'' if count == 1 else 's'} of videos"
            if count
            else "Whole channels and playlists, one folder each"
        )
        self.empty.setVisible(not groups)
        failed = sum(1 for j in jobs if j.status == "failed")
        self.retry_all.setEnabled(failed > 0)
        self.retry_all.setVisible(bool(jobs))

    def _retry(self, folder: str) -> None:
        if reel := self.reels.get(folder):
            self.retry_requested.emit(list(reel.failed))

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._seen = None
        self.refresh()
