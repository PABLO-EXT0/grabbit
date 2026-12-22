"""Library: a wall of everything that finished or failed."""

from __future__ import annotations

import os

from PySide6.QtCore import QPoint, Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QComboBox, QLineEdit, QWidget

from grabbit.core.__main__ import human, printable, size_text
from grabbit.core.api import Job

from . import joblist, pictures
from .pageui import Page, PictureGrid, Segmented, Tile, button, label
from .service import AppService
from .widgets import FlowLayout

PAGE = 60  # how many more come in as the wall is scrolled
EVERYTHING = 1_000_000  # sorting and filtering by site need the whole list
TYPES = (
    ("All", ""),
    ("Video", "Video"),
    ("Audio", "Audio"),
    ("Archives", "Archives"),
    ("Documents", "Documents"),
    ("Other", "Other"),
)
SORTS = (("Newest first", "new"), ("By name", "name"), ("Largest first", "size"))


def _bytes(job: Job) -> int:
    """A finished file's size. A stream counts pieces, so the disk is asked."""
    if job.path:
        try:
            return os.stat(job.path).st_size
        except OSError:
            pass
    return 0 if job.kind == "stream" else job.size or 0


class HistoryPage(Page):
    """Finished and failed downloads, searchable (Library)."""

    chosen = Signal(int)  # show this one on the Now page
    menu = Signal(int, QPoint)
    clear_requested = Signal()

    def __init__(self, service: AppService, parent=None):
        super().__init__("Library", parent)
        self.service = service
        self.total = 0
        self.jobs: list[Job] = []
        self._seen: tuple = ()
        self._sizes: dict[int, tuple[Job, int]] = {}

        self.category = Segmented(TYPES, "Type")
        for index in range(self.category.count()):
            self.category.buttonAt(index).setProperty("tight", True)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search")
        self.search.setClearButtonEnabled(True)
        self.search.setFixedWidth(170)
        self.search.setAccessibleName("Search the library")
        self.status = QComboBox()
        self.status.setAccessibleName("Result")
        for text, value in (("Any result", ""), ("Done", "done"), ("Failed", "failed")):
            self.status.addItem(text, value)
        self.site = QComboBox()
        self.site.setAccessibleName("Site")
        self.site.addItem("All sites", "")
        self.sort = QComboBox()
        self.sort.setAccessibleName("Sort")
        for text, value in SORTS:
            self.sort.addItem(text, value)
        self.clear_btn = button("Clear list")
        self.clear_btn.setToolTip("Take finished downloads off the list")
        tools = QWidget()
        row = FlowLayout(tools, spacing=10)
        for widget in (self.category, self.search, self.status, self.site, self.sort):
            row.addWidget(widget)
        row.addWidget(self.clear_btn)
        self.head.addWidget(tools)

        self.wall = PictureGrid(pictures.of(service), "wall", "Library")
        self.body.addWidget(self.wall)
        self.empty = label("", "meta", wrap=True)
        self.empty.setContentsMargins(32, 24, 32, 24)
        self.body.addWidget(self.empty)
        self.body.addStretch(1)

        self.search.textChanged.connect(self._filtered)
        self.category.currentIndexChanged.connect(self._filtered)
        self.status.currentIndexChanged.connect(self._filtered)
        self.site.currentIndexChanged.connect(self._filtered)
        self.sort.currentIndexChanged.connect(self._filtered)
        self.clear_btn.clicked.connect(self.clear_requested)
        self.wall.chosen.connect(self.chosen)
        self.wall.menu.connect(self.menu)
        self.wall.opened.connect(self._open)
        self.area.verticalScrollBar().valueChanged.connect(self._scrolled)

    # --- loading

    def _whole(self) -> bool:
        return bool(self.site.currentData()) or self.sort.currentData() != "new"

    def _query(self, limit: int, offset: int):
        return self.service.manager.search_history(
            self.search.text().strip(),
            category=self.category.currentData(),
            status=self.status.currentData(),
            limit=limit,
            offset=offset,
        )

    def _fetch(self, want: int) -> None:
        if not self._whole():
            page = self._query(want, 0)
            self.jobs, self.total = page.items, page.total
            return
        found = self._query(EVERYTHING, 0).items
        if site := self.site.currentData():
            # By the page's site, as shown everywhere else (the engine only knows the file's).
            found = [job for job in found if joblist.site_of(job) == site]
        if self.sort.currentData() == "name":
            found.sort(key=lambda job: joblist.name(job).casefold())
        elif self.sort.currentData() == "size":
            found.sort(key=self._size_of, reverse=True)
        self.jobs, self.total = found, len(found)

    def _size_of(self, job: Job) -> int:
        known = self._sizes.get(job.id)
        if known is None or known[0] != job:
            known = self._sizes[job.id] = (job, _bytes(job))
        return known[1]

    def reload(self) -> None:
        """Ask again, keeping as much loaded as before, so the scroll position stays."""
        jobs = self.service.jobs()
        self._seen = self._signature(jobs)
        self._summarize(jobs)
        self._fetch(max(PAGE, len(self.jobs)))
        self._show()

    def _filtered(self, *_) -> None:
        self.jobs = []
        self.area.verticalScrollBar().setValue(0)
        self.reload()

    def _scrolled(self, value: int) -> None:
        bar = self.area.verticalScrollBar()
        if len(self.jobs) < self.total and value >= bar.maximum() - 600:
            self.load_more()

    def load_more(self) -> None:
        if len(self.jobs) >= self.total:
            return
        page = self._query(PAGE, len(self.jobs))
        known = {job.id for job in self.jobs}
        self.jobs = self.jobs + [job for job in page.items if job.id not in known]
        self.total = page.total
        self._show()

    @staticmethod
    def _signature(jobs: list[Job]) -> tuple:
        return tuple(
            (job.id, job.status, job.dest, job.error)
            for job in jobs
            if job.status in ("done", "failed")
        )

    def sync(self, jobs: list[Job]) -> None:
        """Called while downloads run: redraw only when something here changed."""
        if self._signature(jobs) != self._seen:
            self.reload()

    # --- showing

    def _summarize(self, jobs: list[Job]) -> None:
        done = [job for job in jobs if job.status == "done"]
        total = sum(self._size_of(job) for job in done)
        files = f"{len(done)} file{'' if len(done) == 1 else 's'}"
        self.summary.setText(f"{files}, {human(total)}" if done else "Nothing saved yet")
        self.clear_btn.setEnabled(bool(done))
        sites = sorted({joblist.site_of(j) for j in jobs if j.status in ("done", "failed")} - {""})
        box = self.site
        if [box.itemData(i) for i in range(1, box.count())] != sites:
            kept = box.currentData()
            box.blockSignals(True)
            box.clear()
            box.addItem("All sites", "")
            for site in sites:
                box.addItem(printable(site), site)
            box.setCurrentIndex(max(0, box.findData(kept)))
            box.blockSignals(False)

    def _tile(self, job: Job) -> Tile:
        name = printable(joblist.name(job))
        stem, ext = os.path.splitext(name)
        title = stem if 1 < len(ext) <= 6 else name
        if " " not in title:
            title = title.replace("_", " ")
        facts = []
        if job.max_height:
            facts.append(f"{job.max_height}p")
        elif job.max_height == 0:
            facts.append("Audio")
        elif len(ext) > 1:
            facts.append(ext[1:].upper())
        site = printable(joblist.site_of(job))
        if job.status == "failed":
            error = printable(job.error or "It did not work")
            facts = [error]
            tip = f"{name}\n{error}"
        else:
            size = self._size_of(job)
            facts.append(human(size) if size else size_text(job))
            tip = f"{name}\n{site}, added {joblist.added_text(job.created_at).lower()}"
        return Tile(
            job.id,
            job,
            title,
            ", ".join(facts),
            tag="Failed" if job.status == "failed" else "",
            bad=job.status == "failed",
            tip=tip,
        )

    def _show(self) -> None:
        self.wall.set_tiles([self._tile(job) for job in self.jobs])
        self.empty.setVisible(not self.jobs)
        filtered = (
            self.search.text().strip()
            or self.category.currentData()
            or self.status.currentData()
            or self.site.currentData()
        )
        self.empty.setText(
            "Nothing here matches." if filtered else "Finished downloads show up here, as pictures."
        )

    def _open(self, job_id: int) -> None:
        tile = self.wall.tile(job_id)
        if tile is None:
            return
        job = tile.job
        if job.status == "done" and job.path and os.path.isfile(job.path):
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(job.path)))
        else:
            self.chosen.emit(job_id)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self.reload()

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.search.clear()
        else:
            super().keyPressEvent(event)
