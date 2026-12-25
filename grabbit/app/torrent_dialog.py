"""A magnet link or a .torrent file, before it joins the list: what it holds, who has it, and
where it goes. It lies over the window, in the window's own look."""

import asyncio
import logging
import re
import shutil
import sqlite3
from pathlib import Path, PurePosixPath

from PySide6.QtCore import QEvent, Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from grabbit.core.__main__ import human, printable

from .dialogs import _Folders
from .river.course import seeders_text
from .service import AppService

log = logging.getLogger(__name__)

NO_TUNNEL = (
    "Connect Underpass to see the files. You can also add it now: it starts once you connect."
)
WIDE = 760  # the sheet's widest, in the middle of a large window
JUNK = {".txt", ".nfo", ".url", ".lnk", ".exe", ".website", ".jpg", ".png", ".sfv", ".md5"}
SUBTITLES = {".srt", ".ass", ".ssa", ".vtt", ".sub", ".idx"}
KINDS = {
    "Video": {".mp4", ".mkv", ".avi", ".mov", ".webm", ".m4v", ".ts", ".wmv"},
    "Music": {".mp3", ".flac", ".m4a", ".aac", ".ogg", ".opus", ".wav"},
    "Subtitles": SUBTITLES,
    "Archive": {".zip", ".rar", ".7z", ".iso", ".tar", ".gz"},
}


def readable(name: str) -> str:
    """A release's name as words: dots and underscores become spaces."""
    stem, ext = PurePosixPath(name).stem, PurePosixPath(name).suffix
    if ext.lower() not in JUNK.union(*KINDS.values()):
        stem = name
    if " " not in stem:
        stem = re.sub(r"[._]+", " ", stem)
    return printable(stem.strip() or name)


def kind_of(path: str) -> str:
    ext = PurePosixPath(path).suffix.lower()
    kind = next((kind for kind, exts in KINDS.items() if ext in exts), "File")
    return f"{kind}, {ext[1:].upper()}" if ext else kind


def is_extra(path: str, size: int, largest: int, total: int) -> bool:
    """A small file that came along: notes, links, adverts, samples of a cover."""
    if size >= largest or PurePosixPath(path).suffix.lower() in SUBTITLES:
        return False
    if PurePosixPath(path).suffix.lower() in JUNK and size < 32 * 1024:
        return True
    return size < min(total // 100, 5 << 20)


class _Words(QLabel):
    """A stranger's words: never markup, wrapped, and never wider than their place."""

    def __init__(self, text: str = "", name: str = "meta"):
        super().__init__(text)
        self.setObjectName(name)
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setWordWrap(True)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.setMinimumWidth(1)


class _Row(QFrame):
    """One file: a tick, its name in words, what it is and how large."""

    def __init__(self, index: int, path: str, size: int, main: bool, extra: bool):
        super().__init__()
        self.index, self.size, self.extra = index, size, extra
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 8, 0, 8)
        layout.setSpacing(12)
        self.box = QCheckBox()
        self.box.setChecked(not extra)
        self.box.setAccessibleName(printable(path))
        words = QVBoxLayout()
        words.setSpacing(2)
        name = PurePosixPath(path).name
        title = _Words(readable(name), "section" if main else "")
        title.setToolTip(printable(path))
        words.addWidget(title)
        words.addWidget(_Words(f"{kind_of(path)}, {human(size)}"))
        layout.addWidget(self.box, 0, Qt.AlignmentFlag.AlignTop)
        layout.addLayout(words, 1)


class TorrentDialog(_Folders, QDialog):
    def __init__(self, service: AppService, source: str | bytes, parent: QWidget | None = None):
        """Raises TorrentError or ValueError when `source` can't be read."""
        info = service.manager.read_torrent(source)  # before there is a widget to leave behind
        super().__init__(parent)
        self.service, self.source, self.info = service, source, info
        if parent:
            self.setWindowFlags(Qt.WindowType.Widget)  # QDialog would make a window of its own
        self.setWindowTitle("Add torrent")
        self.setObjectName("page")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.setAutoFillBackground(True)
        self.rows: list[_Row] = []
        self.task: asyncio.Task | None = None
        self.watch: asyncio.Task | None = None

        outer = QHBoxLayout(self)
        outer.setContentsMargins(16, 12, 16, 12)
        column = QWidget()
        column.setMaximumWidth(WIDE)
        outer.addStretch(1)
        outer.addWidget(column, 100)
        outer.addStretch(1)
        layout = QVBoxLayout(column)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        layout.addStretch(1)  # a short list stands in the middle, its buttons close under it

        # everything above the buttons scrolls, so a small window loses nothing
        body = QWidget()
        inside = QVBoxLayout(body)
        inside.setContentsMargins(0, 0, 8, 0)
        inside.setSpacing(6)
        self.title = _Words(readable(info.name), "title")
        self.total = _Words()
        self.seeders = _Words(name="section")
        inside.addWidget(self.title)
        inside.addWidget(self.total)
        inside.addWidget(self.seeders)
        self.list = QVBoxLayout()
        self.list.setSpacing(0)
        inside.addLayout(self.list)
        self.more = QPushButton()
        self.more.setObjectName("chip")
        self.more.setCheckable(True)
        self.more.setAutoDefault(False)
        self.more.toggled.connect(self._show_extras)
        self.more.hide()
        inside.addWidget(self.more, 0, Qt.AlignmentFlag.AlignLeft)
        inside.addStretch(1)
        self.scroll = scroll = QScrollArea()
        self.body = body
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setWidget(body)
        layout.addWidget(scroll, 100)

        saving = QHBoxLayout()
        caption = QLabel("&Save to")
        self.folder = self._folder = QLineEdit(str(service.settings.folder))
        caption.setBuddy(self.folder)
        browse = QPushButton("Browse…")
        browse.setAutoDefault(False)
        browse.clicked.connect(self._browse)
        saving.addWidget(caption)
        saving.addWidget(self.folder, 1)
        saving.addWidget(browse)
        layout.addLayout(saving)
        self.space = _Words()
        layout.addWidget(self.space)
        self.state = _Words()
        layout.addWidget(self.state)
        buttons = QHBoxLayout()
        cancel = QPushButton("Cancel")
        cancel.setAutoDefault(False)
        cancel.clicked.connect(self.reject)
        self.ok = QPushButton("Download")
        self.ok.setObjectName("accentBtn")
        self.ok.setDefault(True)
        self.ok.clicked.connect(self.accept)
        buttons.addStretch(1)
        buttons.addWidget(cancel)
        buttons.addWidget(self.ok)
        layout.addLayout(buttons)
        layout.addStretch(1)

        self.folder.textChanged.connect(self._count)
        if parent:
            self.setGeometry(parent.rect())
        if info.files:
            self._fill()
        else:
            self.state.setText(NO_TUNNEL)
            self.seeders.hide()
            self.task = asyncio.ensure_future(self._ask())

    async def _ask(self) -> None:
        """A magnet link names no files: the other side of the swarm has to be asked."""
        manager = self.service.manager
        try:
            while not await manager.underpass():
                self.state.setText(NO_TUNNEL)
                await asyncio.sleep(1)
            self.state.setText("Finding the files…")
            self.info = await manager.torrent_metadata(self.source)
        except asyncio.CancelledError:
            raise
        except Exception as error:  # whatever went wrong, the user has to hear about it
            log.warning("could not list a torrent's files", exc_info=True)
            self.state.setText(printable(str(error)))
            return
        self.title.setText(readable(self.info.name))
        self._fill()

    async def _watch(self) -> None:
        try:
            await self.service.manager.watch_swarm(self.source, self._heard)
        except asyncio.CancelledError:
            raise
        except Exception:  # the count is a help, never in the way of the download
            log.warning("could not look for seeders", exc_info=True)
            self.seeders.hide()

    def _heard(self, swarm) -> None:
        self.seeders.setText(seeders_text(swarm))
        self.seeders.show()
        self._fit()

    def _fill(self) -> None:
        files = self.info.files
        total = sum(size for _, _, size in files)
        largest = max(size for _, _, size in files)
        marked = [(is_extra(path, size, largest, total), i, path, size) for i, path, size in files]
        # the biggest first, what only came along last
        for extra, index, path, size in sorted(marked, key=lambda f: (f[0], -f[3], f[2])):
            row = _Row(index, path, size, size == largest, extra)
            row.box.toggled.connect(self._count)
            row.setVisible(not extra)
            self.rows.append(row)
            self.list.addWidget(row)
        extras = [row for row in self.rows if row.extra]
        if extras:
            plural = "file" if len(extras) == 1 else "files"
            small = human(sum(row.size for row in extras))
            self.more.setText(f"{len(extras)} small extra {plural}, {small}")
            self.more.show()
        self._fit()
        self.total.setText(
            f"{human(total)} in {len(files)} {'file' if len(files) == 1 else 'files'}"
        )
        self.seeders.setText("Seeders show once Underpass is connected")
        self.seeders.show()
        self.watch = asyncio.ensure_future(self._watch())
        self._count()

    def _show_extras(self, shown: bool) -> None:
        for row in self.rows:
            if row.extra:
                row.setVisible(shown)
        self._fit()

    def chosen(self) -> list[int] | None:
        """The ticked files' numbers; None for all of them, or while they are unknown."""
        ticked = sorted(row.index for row in self.rows if row.box.isChecked())
        return None if len(ticked) == len(self.rows) else ticked

    def _free(self) -> int | None:
        """Room on the drive that holds the folder, which need not exist yet."""
        folder = Path(self.folder.text().strip() or ".").expanduser()
        try:
            while not folder.exists() and folder != folder.parent:
                folder = folder.parent
            return shutil.disk_usage(folder).free
        except OSError:
            return None

    def _count(self, *_) -> None:
        picked = [row for row in self.rows if row.box.isChecked()]
        total = sum(row.size for row in picked)
        free = self._free()
        short = free is not None and total > free
        self.space.setText(
            ""
            if free is None
            else f"Not enough room: {human(free)} free, {human(total)} needed"
            if short
            else f"{human(free)} free on this drive"
        )
        self.space.setObjectName("error" if short else "meta")
        self.space.style().unpolish(self.space)
        self.space.style().polish(self.space)
        if not self.rows:
            return
        self.state.setText(
            f"{len(picked)} of {len(self.rows)} files, {human(total)}. "
            "Downloads only through Underpass, and stops sharing when done."
        )
        self.ok.setEnabled(bool(picked))

    def event(self, event) -> bool:
        if event.type() == QEvent.Type.ShortcutOverride and event.key() == Qt.Key.Key_Escape:
            event.accept()  # ours, not the window's
        return super().event(event)

    def _fit(self) -> None:
        """The list is as tall as what is in it, until the window has less; then it scrolls."""
        name = "section" if self.height() < 600 else "title"
        if self.title.objectName() != name:
            self.title.setObjectName(name)
            self.title.style().unpolish(self.title)
            self.title.style().polish(self.title)
        inside = self.body.layout()
        inside.activate()
        width = self.scroll.viewport().width()
        tall = inside.totalHeightForWidth(width)
        self.scroll.setMaximumHeight(max(tall if tall > 0 else inside.sizeHint().height(), 60))

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._fit()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._fit()
        self.ok.setFocus()

    def accept(self) -> None:
        if self.watch:
            self.watch.cancel()  # first: the download takes over the same torrent
        try:
            self.service.manager.add_torrent(self.source, self.folder.text().strip(), self.chosen())
        except (ValueError, OSError, RuntimeError, sqlite3.Error) as error:
            self.state.setText(printable(f"Could not add it: {error}"))
            return
        except Exception as error:  # TorrentError
            self.state.setText(printable(str(error)))
            return
        super().accept()

    def done(self, result: int) -> None:
        for task in (self.task, self.watch):
            if task:
                task.cancel()
        super().done(result)
