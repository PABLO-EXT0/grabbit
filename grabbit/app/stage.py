"""The Now page: the video being downloaded, as big as the window, with its controls on it."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from PySide6.QtCore import QEvent, QPoint, QRect, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetrics,
    QIcon,
    QImage,
    QKeyEvent,
    QLinearGradient,
    QPainter,
)
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from . import art, theme

ICONS = Path(__file__).with_name("icons")
FLASH_MS, FLASH_STEP = 33, 0.09  # a tile's flash lasts about a third of a second
STAGE_TILES, CELL_TILES = (48, 27), (16, 9)


@lru_cache(maxsize=32)
def icon(name: str) -> QIcon:
    return QIcon(str(ICONS / f"{name}.png"))


@dataclass(frozen=True)
class Show:
    """What the page says about one download."""

    id: int
    status: str
    title: str
    source: str  # above the title: the site
    state: str  # below it: speed and time left, or what is wrong
    facts: str  # beside the buttons: quality and sizes
    share: float | None  # 0 to 1; None when the size is not known
    filled: tuple[art.Run, ...]
    marks: tuple[float, ...] = ()  # where one connection's part of the file ends
    badge: str = ""  # on its small picture
    picture: QImage = field(default_factory=QImage, compare=False)
    small: QImage = field(default_factory=QImage, compare=False)


class Backdrop(QWidget):
    """The window's background: the picture on the Now page, plain dark behind the others."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("root")
        self.mosaic = art.Mosaic(*STAGE_TILES)
        self.lit = True
        self._picture, self._filled = QImage(), ()
        self._timer = QTimer(self)
        self._timer.setInterval(FLASH_MS)
        self._timer.timeout.connect(self._cool)

    def set_lit(self, lit: bool) -> None:
        """Whether the picture shows (the Now page) or not (every other page)."""
        self.lit = lit
        self.update()

    def set_picture(self, picture: QImage, filled: Sequence[art.Run]) -> None:
        self._picture, self._filled = picture, tuple(filled)
        self._compose()

    def _compose(self) -> None:
        if not self.lit or not self.isVisible():
            return  # composed when it is next painted
        ratio = min(self.devicePixelRatioF(), 1.5)
        size = QSize(round(self.width() * ratio), round(self.height() * ratio))
        if self.mosaic.update(self._picture, self._filled, size.width(), size.height()):
            self.update()
        if self.mosaic.hot and not self._timer.isActive():
            self._timer.start()

    def _cool(self) -> None:
        self.mosaic.cool(FLASH_STEP)
        if not self.mosaic.hot or not self.isVisible():
            self._timer.stop()
        self.update()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._compose()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._compose()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.fillRect(event.rect(), QColor(theme.BG))
        if not self.lit:
            return
        if self._picture.isNull():
            return
        self._compose()
        rect = QRectF(self.rect())
        self.mosaic.paint(painter, rect)
        for start, end, stops in (
            # behind the title, the menu and the controls, so that white text reads on any picture
            (rect.topLeft(), rect.topRight(), ((0, 200), (0.34, 150), (0.66, 0))),
            (rect.topLeft(), rect.bottomLeft(), ((0, 215), (0.09, 120), (0.2, 0))),
            (rect.bottomLeft(), rect.topLeft(), ((0, 255), (0.16, 250), (0.36, 175), (0.68, 0))),
        ):
            shade = QLinearGradient(start, end)
            for at, alpha in stops:
                shade.setColorAt(at, QColor(11, 9, 14, alpha))
            painter.fillRect(rect, shade)


class FileMap(QWidget):
    """The whole file as one line: each connection fills its own part."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(9)
        self.filled: tuple[art.Run, ...] = ()
        self.marks: tuple[float, ...] = ()
        self.setAccessibleName("Parts of the file")

    def show_parts(self, filled: tuple[art.Run, ...], marks: tuple[float, ...]) -> None:
        if (filled, marks) != (self.filled, self.marks):
            self.filled, self.marks = filled, marks
            self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        width, height = self.width(), self.height()
        edges = [0.0, *self.marks, 1.0]
        # Many short parts would leave more gap than line.
        gap = 4 if width / len(edges) > 24 else 1
        for left, right in zip(edges, edges[1:], strict=False):
            box = QRectF(left * width, 0, max(1.0, (right - left) * width - gap), height)
            painter.fillRect(box, QColor(255, 255, 255, 62))
            for start, stop in self.filled:
                part = QRectF(start * width, 0, (stop - start) * width, height).intersected(box)
                if part.width() > 0:
                    painter.fillRect(part, QColor(theme.ACCENT))


LOW = 480  # a window this low has no room for the biggest letters


class _Title(QWidget):
    """The download's title, as large as fits: up to three lines, then cut with an ellipsis."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.text = ""
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setFixedHeight(60)

    def set_text(self, text: str) -> None:
        if text != self.text:
            self.text = text
            self.setAccessibleName(text)
            self.setToolTip(text)
            self.arrange()

    def _lines(self, size: int) -> tuple[list[str], QFont]:
        font = QFont(theme.DISPLAY)
        font.setBold(True)
        font.setPixelSize(size)
        font.setLetterSpacing(QFont.SpacingType.PercentageSpacing, 97.5)
        metrics, width = QFontMetrics(font), self.width()
        lines: list[str] = []
        for word in self.text.split():
            joined = f"{lines[-1]} {word}" if lines else word
            if lines and metrics.horizontalAdvance(joined) <= width:
                lines[-1] = joined
            else:
                while metrics.horizontalAdvance(word) > width and len(word) > 1:
                    cut = max(1, len(word) * width // max(1, metrics.horizontalAdvance(word)) - 1)
                    lines.append(word[:cut])  # a file name without spaces
                    word = word[cut:]
                lines.append(word)
        return lines, font

    def arrange(self) -> None:
        window = self.window()
        big = max(30, min(80, round(min(window.width() / 17, window.height() / 9.5))))
        if window.height() < LOW:
            big = min(big, 30)
        lines, font = self._lines(big)
        while len(lines) > 2 and big > 28:
            big = round(big * 0.86)
            lines, font = self._lines(big)
        if len(lines) > 3:
            rest = " ".join(lines[2:])
            elided = QFontMetrics(font).elidedText(rest, Qt.TextElideMode.ElideRight, self.width())
            lines = [*lines[:2], elided]
        self._shown, self._font, self._step = lines, font, round(big * 1.02)
        self.setFixedHeight(max(1, len(lines)) * self._step + round(big * 0.2))
        self.update()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if event.size().width() != event.oldSize().width():
            self.arrange()

    def paintEvent(self, event) -> None:
        if not self.text:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        painter.setFont(self._font)
        painter.setPen(QColor(theme.TEXT))
        ascent = round(self._font.pixelSize() * 0.86)
        for number, line in enumerate(self._shown):
            painter.drawText(QPoint(0, ascent + number * self._step), line)


class Film(QWidget):
    """The strip of small pictures: everything that is not finished, in queue order.

    It paints only the cells in view, so a queue of thousands costs nothing."""

    chosen = Signal(int)
    menu = Signal(int, QPoint)
    CELL, GAP = QSize(160, 90), 8

    def __init__(self, parent=None):
        super().__init__(parent)
        self.shows: list[Show] = []
        self.current = 0
        self.mosaics: dict[int, art.Mosaic] = {}
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)
        self.setAccessibleName("Downloads")
        self._timer = QTimer(self)
        self._timer.setInterval(FLASH_MS)
        self._timer.timeout.connect(self._cool)
        self.set_shows([], 0)

    def set_shows(self, shows: list[Show], current: int) -> None:
        if len(shows) != len(self.shows) or not shows:
            self.setFixedSize(
                max(1, len(shows) * (self.CELL.width() + self.GAP) - self.GAP + 8),
                self.CELL.height() + 8,
            )
        alive = {show.id for show in shows}
        self.mosaics = {i: m for i, m in self.mosaics.items() if i in alive}
        if (shows, current) != (self.shows, self.current) or any(
            a.small.cacheKey() != b.small.cacheKey()
            for a, b in zip(shows, self.shows, strict=False)
        ):
            self.shows, self.current = shows, current
            self.update()

    def cell(self, index: int) -> QRect:
        return QRect(QPoint(4 + index * (self.CELL.width() + self.GAP), 4), self.CELL)

    def index_at(self, point: QPoint) -> int | None:
        for index in range(len(self.shows)):
            if self.cell(index).contains(point):
                return index
        return None

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        step = self.CELL.width() + self.GAP
        first = max(0, event.rect().left() // step)
        last = min(len(self.shows), event.rect().right() // step + 1)
        ratio = min(self.devicePixelRatioF(), 2.0)
        font = QFont(theme.SANS)
        font.setBold(True)
        font.setPixelSize(13)
        for index in range(first, last):
            show, rect = self.shows[index], self.cell(index)
            mosaic = self.mosaics.setdefault(show.id, art.Mosaic(*CELL_TILES, dim=0.42))
            mosaic.update(
                show.small,
                show.filled,
                round(rect.width() * ratio),
                round(rect.height() * ratio),
            )
            mosaic.paint(painter, QRectF(rect))
            if show.status == "paused":
                painter.fillRect(rect, QColor(11, 9, 14, 120))
            failed = show.status == "failed"
            painter.setFont(font)
            text = painter.fontMetrics().elidedText(
                show.badge, Qt.TextElideMode.ElideRight, rect.width() - 30
            )
            width = painter.fontMetrics().horizontalAdvance(text) + 16
            tag = QRect(rect.left() + 6, rect.bottom() - 28, width, 23)
            painter.fillRect(tag, QColor(theme.DANGER) if failed else QColor(11, 9, 14, 225))
            painter.setPen(QColor("#2C0A02") if failed else QColor(theme.TEXT))
            painter.drawText(tag, Qt.AlignmentFlag.AlignCenter, text)
            if show.id == self.current:
                painter.setPen(Qt.PenStyle.NoPen)
                color = QColor(theme.ACCENT if self.hasFocus() else theme.TEXT)
                outer = rect.adjusted(-3, -3, 3, 3)
                for edge in (
                    QRect(outer.left(), outer.top(), outer.width(), 3),
                    QRect(outer.left(), outer.bottom() - 2, outer.width(), 3),
                    QRect(outer.left(), outer.top(), 3, outer.height()),
                    QRect(outer.right() - 2, outer.top(), 3, outer.height()),
                ):
                    painter.fillRect(edge, color)
        if any(m.hot for m in self.mosaics.values()) and not self._timer.isActive():
            self._timer.start()

    def _cool(self) -> None:
        for mosaic in self.mosaics.values():
            mosaic.cool(FLASH_STEP)
        if not self.isVisible() or not any(m.hot for m in self.mosaics.values()):
            self._timer.stop()
        self.update()

    def event(self, event) -> bool:
        if event.type() == QEvent.Type.ToolTip:
            index = self.index_at(event.pos())
            self.setToolTip(self.shows[index].title if index is not None else "")
        return super().event(event)

    def mouseMoveEvent(self, event) -> None:
        over = self.index_at(event.position().toPoint()) is not None
        self.setCursor(Qt.CursorShape.PointingHandCursor if over else Qt.CursorShape.ArrowCursor)

    def mousePressEvent(self, event) -> None:
        index = self.index_at(event.position().toPoint())
        if index is None:
            return
        self.chosen.emit(self.shows[index].id)
        if event.button() == Qt.MouseButton.RightButton:
            self.menu.emit(self.shows[index].id, event.globalPosition().toPoint())

    def keyPressEvent(self, event: QKeyEvent) -> None:
        step = {Qt.Key.Key_Left: -1, Qt.Key.Key_Right: 1}.get(event.key())
        if step is None or not self.shows:
            super().keyPressEvent(event)
            return
        ids = [show.id for show in self.shows]
        at = ids.index(self.current) if self.current in ids else -step
        self.chosen.emit(ids[max(0, min(len(ids) - 1, at + step))])


class _FilmScroll(QScrollArea):
    """Scrolls the strip sideways, also with an ordinary mouse wheel."""

    def __init__(self, film: Film):
        super().__init__()
        self.setWidget(film)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setFixedHeight(film.CELL.height() + 20)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)

    def wheelEvent(self, event) -> None:
        delta = event.angleDelta()
        bar = self.horizontalScrollBar()
        bar.setValue(bar.value() - (delta.x() or delta.y()))
        event.accept()


class NowPage(QWidget):
    """Title, controls and the line of parts over the picture; the film strip below."""

    toggle = Signal(int)  # the main button: pause, resume, try again or open
    menu = Signal(int, QPoint)
    first = Signal(int)
    folder = Signal(int)
    chosen = Signal(int)
    typed = Signal(str)  # the link field changed
    submitted = Signal()
    picked = Signal(int)  # a quality for the typed links: -1 best, 0 audio, or a height
    dropped = Signal()  # never mind the typed links
    options = Signal()
    playlist = Signal()

    MAIN = {
        "running": ("Pause", "pause"),
        "queued": ("Pause", "pause"),
        "paused": ("Resume", "play"),
        "failed": ("Try again", "retry"),
        "cancelled": ("Download again", "retry"),
        "done": ("Open", "play"),
    }

    def __init__(self, qualities: Sequence[tuple[str, int]], parent=None):
        super().__init__(parent)
        self.current: Show | None = None
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        self.panel = QWidget()
        body = QVBoxLayout(self.panel)
        body.setContentsMargins(theme.MARGIN, 0, theme.MARGIN, 18)
        body.setSpacing(0)
        body.addStretch(1)
        self.source = QLabel()
        self.source.setObjectName("strong")
        self.title = _Title()
        self.state = QLabel()
        self.state.setWordWrap(True)
        for label in (self.source, self.state):
            label.setTextFormat(Qt.TextFormat.PlainText)
        body.addWidget(self.source)
        body.addSpacing(6)
        head = QHBoxLayout()
        head.addWidget(self.title, 5)
        head.addStretch(1)
        body.addLayout(head)
        body.addSpacing(6)
        body.addWidget(self.state)
        body.addSpacing(18)

        self.deck = QWidget()
        deck = QGridLayout(self.deck)
        deck.setContentsMargins(0, 0, 0, 0)
        deck.setHorizontalSpacing(8)
        deck.setVerticalSpacing(12)
        self.main = QPushButton()
        self.main.setObjectName("accentBtn")
        self.first_btn = QPushButton("Go first")
        self.folder_btn = QPushButton("Show in folder")
        self.folder_btn.setIcon(icon("folder"))
        self.more = QPushButton()
        self.more.setObjectName("square")
        self.more.setIcon(icon("more"))
        self.more.setAccessibleName("More")
        self.more.setToolTip("Everything else you can do with this download")
        self.facts = QLabel()
        self.facts.setTextFormat(Qt.TextFormat.PlainText)
        self.percent = QLabel()
        self.percent.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignBottom)
        self.map = FileMap()
        for column, widget in enumerate((self.main, self.first_btn, self.folder_btn, self.more)):
            widget.setCursor(Qt.CursorShape.PointingHandCursor)
            deck.addWidget(widget, 0, column, Qt.AlignmentFlag.AlignBottom)
        deck.addWidget(self.facts, 0, 4, Qt.AlignmentFlag.AlignBottom)
        self.facts.setContentsMargins(12, 0, 0, 11)
        deck.addWidget(self.percent, 0, 5, Qt.AlignmentFlag.AlignBottom)
        deck.setColumnStretch(5, 1)
        deck.addWidget(self.map, 1, 0, 1, 6)
        body.addWidget(self.deck)

        self.finder = QWidget()  # shown instead of the deck while the field holds a link
        finder = QVBoxLayout(self.finder)
        finder.setContentsMargins(0, 0, 0, 0)
        finder.setSpacing(14)
        row = QHBoxLayout()
        row.setSpacing(4)
        self.quality = QButtonGroup(self)
        for label, value in qualities:
            button = QPushButton(label)
            button.setObjectName("chip")
            button.setProperty("quality", value)
            button.setCheckable(True)
            button.setMinimumHeight(48)
            self.quality.addButton(button)
            row.addWidget(button)
        row.addStretch(1)
        finder.addLayout(row)
        row = QHBoxLayout()
        row.setSpacing(8)
        self.grab = QPushButton("Download")
        self.grab.setObjectName("accentBtn")
        self.grab.setIcon(icon("download"))
        self.list_btn = QPushButton("List as a playlist")
        self.options_btn = QPushButton("More options")
        self.drop_btn = QPushButton("Not this one")
        for button in (self.grab, self.list_btn, self.options_btn, self.drop_btn):
            row.addWidget(button)
        row.addStretch(1)
        finder.addLayout(row)
        body.addWidget(self.finder)
        outer.addWidget(self.panel, 1)

        self.film_row = QWidget()
        self.film_row.setObjectName("film")
        self.film_row.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.film_layout = strip = QHBoxLayout(self.film_row)
        strip.setContentsMargins(theme.MARGIN, 14, theme.MARGIN, 10)
        strip.setSpacing(16)
        self.paste = QFrame()
        self.paste.setObjectName("pasteBox")
        self.paste.setFixedWidth(290)
        box = QGridLayout(self.paste)
        box.setContentsMargins(14, 8, 10, 8)
        box.setSpacing(4)
        self.caption = QLabel("Add a video")
        self.link = QLineEdit()
        self.link.setPlaceholderText("Paste a link")
        self.link.setAccessibleName("Link")
        self.add = QPushButton("Add")
        self.add.setObjectName("accentBtn")
        box.addWidget(self.caption, 0, 0, 1, 2)
        box.addWidget(self.link, 1, 0)
        box.addWidget(self.add, 1, 1)
        self.film = Film()
        self.scroll = _FilmScroll(self.film)
        self.side = QWidget()
        self.side_layout = QVBoxLayout(self.side)
        self.side_layout.setContentsMargins(0, 0, 0, 0)
        self.side_layout.setSpacing(8)
        strip.addWidget(self.paste)
        strip.addWidget(self.scroll, 1)
        strip.addStretch(0)  # takes the room while the strip is empty and hidden
        strip.addWidget(self.side)
        outer.addWidget(self.film_row)

        for button in self.findChildren(QPushButton):
            button.setAutoDefault(False)
        self.main.clicked.connect(self._main)
        self.more.clicked.connect(self._more)
        self.first_btn.clicked.connect(self._first)
        self.folder_btn.clicked.connect(self._folder)
        self.film.chosen.connect(self.chosen)
        self.film.menu.connect(self.menu)
        self.link.textChanged.connect(self.typed)
        self.link.returnPressed.connect(self.submitted)
        self.add.clicked.connect(self.submitted)
        self.grab.clicked.connect(self.submitted)
        self.list_btn.clicked.connect(self.playlist)
        self.options_btn.clicked.connect(self.options)
        self.drop_btn.clicked.connect(self.dropped)
        self.quality.buttonClicked.connect(self._picked)
        self._narrow = False
        self.show_job(None)

    # --- signals carry the job on show

    def _main(self) -> None:
        if self.current:
            self.toggle.emit(self.current.id)

    def _more(self) -> None:
        if self.current:
            corner = self.more.mapToGlobal(QPoint(0, self.more.height() + 4))
            self.menu.emit(self.current.id, corner)

    def _first(self) -> None:
        if self.current:
            self.first.emit(self.current.id)

    def _folder(self) -> None:
        if self.current:
            self.folder.emit(self.current.id)

    def _picked(self, button) -> None:
        self.picked.emit(button.property("quality"))

    # --- what is on

    def show_job(self, show: Show | None) -> None:
        self.current = show
        self.finder.hide()
        self.deck.setVisible(show is not None)
        if show is None:
            self._say("", "Nothing on yet", "Paste a link below and it plays out up here.")
            return
        self._say(show.source, show.title, show.state, bad=show.status == "failed")
        text, name = self.MAIN[show.status]
        self.main.setText(text)
        self.main.setIcon(icon(name))
        self.first_btn.setVisible(show.status == "queued")
        self.folder_btn.setVisible(show.status == "done")
        self.facts.setText(show.facts)
        self.facts.setVisible(not self._narrow)
        self.percent.setVisible(show.share is not None)
        if show.share is not None:
            self._size_percent()
        self.map.setVisible(show.status != "done")
        self.map.show_parts(show.filled, show.marks)

    def _size_percent(self) -> None:
        """The big number, as large as the window's height leaves room for."""
        show = self.current
        if show is not None and show.share is not None:
            low = self.window().height() < LOW
            size = 38 if low else 58 if self._narrow else max(56, min(128, self.height() // 6))
            self.percent.setText(
                f"<span style=\"font-family:'{theme.DISPLAY}'; font-weight:700; "
                f'font-size:{size}px">{int(show.share * 100)}</span>'
                f"<span style=\"font-family:'{theme.DISPLAY}'; font-weight:700; "
                f'font-size:{size // 3}px">%</span>'
            )

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if event.size().height() != event.oldSize().height():
            self.title.arrange()
            self._size_percent()

    def show_links(self, count: int, source: str, title: str, quality: int, why: str) -> None:
        """The field holds `count` links: what is about to be added, and in which quality."""
        self.current = None
        self.deck.hide()
        self._say(source, title, why)
        self.finder.setVisible(count > 0)
        self.grab.setText(f"Download all {count}" if count > 1 else "Download")
        self.list_btn.setVisible(count == 1)
        for button in self.quality.buttons():
            button.setChecked(button.property("quality") == quality)

    def _say(self, source: str, title: str, state: str, *, bad: bool = False) -> None:
        self.source.setText(source)
        self.source.setVisible(bool(source))
        self.title.set_text(title)
        self.state.setText(state)
        self.state.setVisible(bool(state))
        self.state.setStyleSheet(
            f"font-size: 17px; color: {theme.DANGER}; font-weight: 700;"
            if bad
            else "font-size: 17px;"
        )

    def set_shows(self, shows: list[Show], current: int) -> None:
        moved = current != self.film.current
        self.film.set_shows(shows, current)
        self.scroll.setVisible(bool(shows))
        if moved:
            for index, show in enumerate(shows):
                if show.id == current:
                    cell = self.film.cell(index)
                    self.scroll.ensureVisible(cell.center().x(), 0, cell.width(), 0)

    def set_narrow(self, narrow: bool) -> None:
        """A small window: the strip keeps the link field and the pictures."""
        self._narrow = narrow
        self.side.setVisible(not narrow)
        self.paste.setFixedWidth(210 if narrow else 290)
        margin = 16 if narrow else theme.MARGIN
        self.film_layout.setContentsMargins(margin, 14, margin, 10)
        self.panel.layout().setContentsMargins(margin, 0, margin, 18)
        self.facts.setVisible(not narrow)
