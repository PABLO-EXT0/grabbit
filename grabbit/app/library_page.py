"""Library: everything that finished or failed, afloat, and a closer look at one of them."""

from __future__ import annotations

import os
from collections import Counter
from pathlib import Path

from PySide6.QtCore import QEvent, QPoint, Qt, QUrl, Signal
from PySide6.QtGui import QAction, QCursor, QDesktopServices
from PySide6.QtWidgets import (
    QApplication,
    QBoxLayout,
    QComboBox,
    QHBoxLayout,
    QLineEdit,
    QWidget,
)

from grabbit.core.__main__ import human, printable, size_text
from grabbit.core.api import Job

from . import art, joblist, pictures, sendto
from .afloat import Afloat
from .look import Look
from .pageui import NARROW, Page, Segmented, Tile, button, label, margin_for
from .service import AppService
from .widgets import FlowLayout

PAGE = 60  # how many more come in as the page is scrolled
EVERYTHING = 1_000_000  # sorting and filtering by site need the whole list
TYPES = (
    ("All", ""),
    ("Videos", "Video"),
    ("Music", "Audio"),
    ("Archives", "Archives"),
    ("Documents", "Documents"),
    ("Other", "Other"),
)
SORTS = (("Newest first", "new"), ("By name", "name"), ("Largest first", "size"))


def _on_disk(job: Job) -> tuple[int, bool]:
    """A finished file's size, and whether it is gone. A stream counts pieces, so the disk is
    asked."""
    gone = False
    if job.path:
        try:
            return os.stat(job.path).st_size, False
        except FileNotFoundError:
            gone = job.status == "done"
        except OSError:
            pass
    return 0 if job.kind == "stream" else job.size or 0, gone


class HistoryPage(Page):
    """Finished and failed downloads, searchable (Library)."""

    chosen = Signal(int)  # show this one on the Now page
    menu = Signal(int, QPoint)
    clear_requested = Signal()
    folder_requested = Signal(int)
    remove_requested = Signal(int)
    again_requested = Signal(int)  # try a failed one again, fetch a missing one again

    def __init__(self, service: AppService, parent=None):
        super().__init__("Library", parent)
        self.service = service
        self.total = 0
        self.jobs: list[Job] = []
        self._seen: tuple = ()
        self._sizes: dict[int, tuple[Job, int, bool]] = {}
        self.look: Look | None = None  # the open puddle

        self.category = Segmented(TYPES, "Type")
        self.category.setAccessibleName("Type")
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search")
        self.search.setClearButtonEnabled(True)
        self.search.setMinimumWidth(170)
        self.search.setMaximumWidth(270)
        self.search.setAccessibleName("Search the library")
        self.lens = QAction(self.search)
        self.search.addAction(self.lens, QLineEdit.ActionPosition.LeadingPosition)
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
        self.clear_btn = button("Clear list", "ghostBtn")
        self.clear_btn.setToolTip("Take finished downloads off the list")
        self.pick_btn = button("Select", "ghostBtn")
        self.pick_btn.setCheckable(True)
        self.pick_btn.setMinimumWidth(80)  # "Select" must fit where "Done" was
        self.pick_btn.setToolTip("Pick several files (or Ctrl+click them)")
        self.send_btn = button("Send to", "accentBtn")
        self.send_btn.hide()
        self.title.hide()  # the river's course above already says Library
        self.head.setSpacing(6)
        self.top = QHBoxLayout()
        self.top.setSpacing(18)
        self.kinds = QWidget()
        kinds = FlowLayout(self.kinds)
        kinds.addWidget(self.category)
        self.top.addWidget(self.kinds, 3)
        self.top.addWidget(self.search, 1)
        self.head.addLayout(self.top)
        tools = QWidget()
        row = FlowLayout(tools, spacing=16)
        self.summary.setContentsMargins(0, 0, 0, 0)
        self.summary.setWordWrap(False)
        for widget in (
            self.status,
            self.site,
            self.sort,
            self.pick_btn,
            self.send_btn,
            self.clear_btn,
            self.summary,
        ):
            row.addWidget(widget)
        self.head.addWidget(tools)

        self.wall = Afloat(pictures.of(service), "Library")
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
        self.wall.chosen.connect(self._chosen)
        self.wall.picked_changed.connect(self._picked)
        self.pick_btn.toggled.connect(self._picking)
        self.send_btn.clicked.connect(lambda: self.send_menu(QCursor.pos()))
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

    def _known(self, job: Job) -> tuple[Job, int, bool]:
        known = self._sizes.get(job.id)
        if known is None or known[0] != job:
            known = self._sizes[job.id] = (job, *_on_disk(job))
        return known

    def _size_of(self, job: Job) -> int:
        return self._known(job)[1]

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
            (
                job.id,
                job.status,
                job.dest,
                job.error,
                job.path,
                job.compress_queued,
                job.compressed_from,
            )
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
        kinds = Counter(joblist.type_of(j) for j in jobs if j.status in ("done", "failed"))
        for index, (text, kind) in enumerate(TYPES):
            count = kinds[kind] if kind else kinds.total()
            chip = self.category.buttonAt(index)
            if chip.text() != (wanted := f"{text}  {count}" if count else text):
                chip.setText(wanted)
            chip.setVisible(bool(count) or not kind or chip.isChecked())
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
            if self._known(job)[2]:
                facts = ["The file is not there any more"]
            elif job.compress_queued:
                facts.append("being made smaller")
            else:
                facts.append(joblist.added_text(job.created_at).lower())
            tip = f"{name}\n{site}, added {joblist.added_text(job.created_at).lower()}"
        tag = ""
        if job.status == "failed":
            tag = "Failed"
        elif self._known(job)[2]:
            tag = "Missing"
        elif joblist.type_of(job) == "Audio":
            tag = "Music"
        return Tile(
            job.id,
            job,
            title,
            ", ".join(fact for fact in facts if fact),
            tag=tag,
            bad=tag in ("Failed", "Missing"),
            tip=tip,
        )

    def _show(self) -> None:
        self.wall.set_tiles([self._tile(job) for job in self.jobs])
        self._picked()  # what is no longer shown is no longer picked
        self.empty.setVisible(not self.jobs)
        filtered = (
            self.search.text().strip()
            or self.category.currentData()
            or self.status.currentData()
            or self.site.currentData()
        )
        self.empty.setText(
            "Nothing here matches."
            if filtered
            else "Nothing here yet. Finished downloads drift down to this place."
        )
        if self.look is not None:
            tile = self.wall.tile(self.look.job.id)
            if tile is None:
                self.look.close_soon()
            else:
                self.look.set_job(tile.job, self._size_of(tile.job))

    # --- picking several

    def _chosen(self, job_id: int) -> None:
        held = QApplication.keyboardModifiers() & Qt.KeyboardModifier.ControlModifier
        if held or self.pick_btn.isChecked() or self.wall.picked:
            tile = self.wall.tile(job_id)
            if tile is not None and tile.job.status == "done":
                self.wall.toggle(job_id)
                return
        self.show_look(job_id)

    def _picking(self, on: bool) -> None:
        self.pick_btn.setText("Done" if on else "Select")
        if not on:
            self.wall.set_picked(set())

    def _picked(self) -> None:
        count = len(self.wall.picked)
        if count and not self.pick_btn.isChecked():
            self.pick_btn.setChecked(True)
        self.send_btn.setText(f"Send to ({count})")
        self.send_btn.setVisible(bool(count))

    def picked_paths(self) -> list[Path]:
        return [
            Path(job.path)
            for job in self.jobs
            if job.id in self.wall.picked and job.status == "done" and job.path
        ]

    def send_menu(self, where: QPoint) -> None:
        menu = sendto.menu_for(self.picked_paths(), self)
        menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        menu.popup(where)

    # --- a closer look

    def show_look(self, job_id: int) -> None:
        """One file up close, in a pool of its site's ink, with everything you can do with it."""
        tile = self.wall.tile(job_id)
        if tile is None:
            return
        if self.look is not None:
            self.look.shut()
        self._sizes.pop(job_id, None)  # look again: the file may have been moved since
        look = Look(self, self.service, tile, self._size_of(tile.job))
        box = self.wall.picture_box(job_id)
        look.come_from(box.translated(self.wall.mapTo(self, QPoint(0, 0))))
        look.open_file.connect(self._open)
        look.folder.connect(self.folder_requested)
        look.again.connect(self.again_requested)
        look.remove.connect(self.remove_requested)
        look.more.connect(self.menu)
        look.closed.connect(self._look_closed)
        look.changed.connect(self.reload)
        self.look = look

    def _look_closed(self) -> None:
        look, self.look = self.look, None
        if look is not None:
            look.deleteLater()
        self.wall.setFocus()

    def _open(self, job_id: int) -> None:
        tile = self.wall.tile(job_id)
        if tile is None or self.pick_btn.isChecked():
            return
        job = tile.job
        if job.status == "done" and job.path and os.path.isfile(job.path):
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(job.path)))
        else:
            self.show_look(job_id)  # it says what is wrong, and what can be done

    # --- the frame

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        width = event.size().width()
        side = margin_for(width)
        self.head.setContentsMargins(side, 10, side, 4)
        self.empty.setContentsMargins(side, 24, side, 24)
        self.top.setDirection(
            QBoxLayout.Direction.TopToBottom if width < NARROW else QBoxLayout.Direction.LeftToRight
        )
        if self.look is not None:
            self.look.fit()

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.StyleChange:
            self.lens.setIcon(art.icon("search"))

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self.lens.setIcon(art.icon("search"))
        for job in self.jobs:  # files may have come or gone meanwhile
            self._sizes.pop(job.id, None)
        self.reload()

    def hideEvent(self, event) -> None:
        super().hideEvent(event)
        self.pick_btn.setChecked(False)
        if self.look is not None:
            self.look.shut()

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Escape and self.pick_btn.isChecked():
            self.pick_btn.setChecked(False)
        elif event.key() == Qt.Key.Key_Escape:
            self.search.clear()
        else:
            super().keyPressEvent(event)
