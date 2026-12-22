"""What the pages share: the page frame, the segmented choice, the switch and the picture grid."""

from __future__ import annotations

from dataclasses import dataclass, field

from PySide6.QtCore import QEvent, QPoint, QPointF, QRect, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QLinearGradient, QPainter
from PySide6.QtWidgets import (
    QAbstractSpinBox,
    QApplication,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QToolTip,
    QVBoxLayout,
    QWidget,
)

from grabbit.core.api import Job

from . import art, theme
from .pictures import Pictures
from .stage import icon

NARROW = 900  # below this a page uses small margins and stacks its halves


def margin_for(width: int) -> int:
    return 16 if width < NARROW else theme.MARGIN


def label(text: str = "", name: str = "", *, wrap: bool = False) -> QLabel:
    made = QLabel(text)
    made.setTextFormat(Qt.TextFormat.PlainText)
    if name:
        made.setObjectName(name)
    made.setWordWrap(wrap)
    return made


def button(text: str = "", name: str = "") -> QPushButton:
    made = QPushButton(text)
    if name:
        made.setObjectName(name)
    made.setAutoDefault(False)
    made.setCursor(Qt.CursorShape.PointingHandCursor)
    return made


def clear_layout(layout) -> None:
    while layout.count():
        item = layout.takeAt(0)
        if widget := item.widget():
            widget.hide()
            widget.setParent(None)
            widget.deleteLater()


class _WheelGuard(QWidget):
    """Keeps the wheel from changing a number or a choice while it scrolls the page."""

    def eventFilter(self, obj, event) -> bool:
        if event.type() == QEvent.Type.Wheel and not obj.hasFocus():
            event.ignore()
            return True
        return False


_guard: _WheelGuard | None = None


def no_wheel(root: QWidget) -> None:
    global _guard
    if _guard is None:
        _guard = _WheelGuard()
    for box in (*root.findChildren(QAbstractSpinBox), *root.findChildren(QComboBox)):
        box.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        box.installEventFilter(_guard)


class Page(QWidget):
    """A scrolling page: a big title with one line about it, then whatever the page adds.

    `head` keeps the side margins; anything added to `body` runs edge to edge."""

    def __init__(self, title: str, parent=None):
        super().__init__(parent)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        self.area = QScrollArea()
        self.area.setWidgetResizable(True)
        self.area.setFrameShape(QFrame.Shape.NoFrame)
        self.area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        content = QWidget()
        self.body = QVBoxLayout(content)
        self.body.setContentsMargins(0, 0, 0, 0)
        self.body.setSpacing(0)
        self.head = QVBoxLayout()
        self.head.setSpacing(14)
        self.head.setContentsMargins(theme.MARGIN, 14, theme.MARGIN, 18)
        row = QHBoxLayout()
        row.setSpacing(22)
        self.title = label(title, "title")
        self.summary = label("", "meta", wrap=True)
        self.summary.setContentsMargins(0, 14, 0, 0)
        row.addWidget(self.title, 0, Qt.AlignmentFlag.AlignVCenter)
        row.addWidget(self.summary, 1, Qt.AlignmentFlag.AlignVCenter)
        self.head.addLayout(row)
        self.body.addLayout(self.head)
        self.area.setWidget(content)
        outer.addWidget(self.area, 1)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        side = margin_for(event.size().width())
        margins = self.head.contentsMargins()
        self.head.setContentsMargins(side, margins.top(), side, margins.bottom())


class Segmented(QFrame):
    """A row of choices, one of them white. It answers like a combo box."""

    currentIndexChanged = Signal(int)
    activated = Signal(int)  # only when the person picks

    def __init__(self, choices=(), name: str = "", parent=None):
        super().__init__(parent)
        self.setObjectName("segmented")
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.setAccessibleName(name)
        self._row = QHBoxLayout(self)
        self._row.setContentsMargins(3, 3, 3, 3)
        self._row.setSpacing(2)
        self._group = QButtonGroup(self)
        self._data: list = []
        self._index = -1
        for text, data in choices:
            self.addItem(text, data)
        self._group.idClicked.connect(self._clicked)

    def addItem(self, text: str, data=None) -> None:
        made = button(text, "chip")
        made.setCheckable(True)
        made.setAccessibleName(f"{self.accessibleName()}: {text}")
        self._group.addButton(made, len(self._data))
        self._row.addWidget(made)
        self._data.append(data)
        if self._index < 0:
            self.setCurrentIndex(0)

    def count(self) -> int:
        return len(self._data)

    def itemData(self, index: int):
        return self._data[index]

    def buttonAt(self, index: int) -> QPushButton:
        return self._group.button(index)

    def findData(self, data) -> int:
        return self._data.index(data) if data in self._data else -1

    def currentIndex(self) -> int:
        return self._index

    def currentData(self):
        return self._data[self._index] if self._index >= 0 else None

    def currentText(self) -> str:
        return self._group.button(self._index).text() if self._index >= 0 else ""

    def setCurrentIndex(self, index: int) -> None:
        if not 0 <= index < len(self._data):
            return
        self._group.button(index).setChecked(True)
        if index != self._index:
            self._index = index
            self.currentIndexChanged.emit(index)

    def _clicked(self, index: int) -> None:
        self.setCurrentIndex(index)
        self.activated.emit(index)


class Switch(QCheckBox):
    """An on/off switch: a check box drawn as a track with a square knob."""

    def __init__(self, name: str = "", parent=None):
        super().__init__(parent)
        self.setAccessibleName(name)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(62, 36)

    def sizeHint(self) -> QSize:
        return QSize(62, 36)

    def hitButton(self, pos: QPoint) -> bool:
        return self.rect().contains(pos)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        if self.hasFocus():
            painter.setBrush(QColor(theme.TEXT))
            painter.drawRoundedRect(QRectF(0, 0, 62, 36), 5, 5)
            painter.setBrush(QColor(theme.BG))
            painter.drawRoundedRect(QRectF(1.5, 1.5, 59, 33), 4, 4)
        on = self.isChecked()
        painter.setBrush(QColor(theme.ACCENT) if on else QColor(255, 255, 255, 52))
        painter.drawRoundedRect(QRectF(3, 3, 56, 30), 4, 4)
        painter.setBrush(QColor(theme.ACCENT_TEXT if on else theme.TEXT))
        painter.drawRoundedRect(QRectF(33 if on else 7, 7, 22, 22), 2, 2)


@dataclass(eq=False)
class Tile:
    """One picture in a grid."""

    id: int
    job: Job
    title: str
    sub: str = ""
    tag: str = ""  # a word on the picture, such as Failed
    bad: bool = False
    chip: str = ""  # a choice on the picture, opened by clicking it
    state: str = ""  # kept for the page; not drawn
    tip: str = field(default="")

    def look(self) -> tuple:
        return (self.id, self.title, self.sub, self.tag, self.bad, self.chip, self.tip)


class PictureGrid(QWidget):
    """Pictures with a few words, painted by hand: only what is in view costs anything.

    `style` is "wall" (edge to edge, the first one twice as big, words on the picture), "grid"
    (words below, any number can be picked) or "reel" (one row that scrolls sideways)."""

    chosen = Signal(int)  # a click or Enter: show this one
    opened = Signal(int)  # a double click: open its file
    menu = Signal(int, QPoint)
    chipped = Signal(int, QPoint)
    picked_changed = Signal()

    def __init__(self, pictures: Pictures, style: str, name: str, parent=None):
        super().__init__(parent)
        self.pictures, self.style = pictures, style
        self.tiles: list[Tile] = []
        self.picked: set[int] = set()
        self.current = 0  # the job id under the keyboard
        self._at: dict[int, int] = {}
        self._pressed = 0
        self.setAccessibleName(name)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)
        self._hover = -1
        self._later = QTimer(self)  # a click waits, in case it is the first half of a double click
        self._later.setSingleShot(True)
        self._later.timeout.connect(self._clicked)
        self._clicked_id = 0
        pictures.changed.connect(self._picture_found)

    # --- contents

    def set_tiles(self, tiles: list[Tile]) -> None:
        same = [t.look() for t in tiles] == [t.look() for t in self.tiles]
        self.tiles = tiles
        if same:
            return
        self._at = {tile.id: index for index, tile in enumerate(tiles)}
        self.picked &= self._at.keys()
        if self.current not in self._at:
            self.current = tiles[0].id if tiles else 0
        self._size()
        self.update()

    def tile(self, job_id: int) -> Tile | None:
        index = self._at.get(job_id)
        return None if index is None else self.tiles[index]

    def refresh_tile(self, job_id: int) -> None:
        if (index := self._at.get(job_id)) is not None:
            self.update(self.cell(index).adjusted(-6, -6, 6, 6))

    def set_picked(self, ids: set[int]) -> None:
        ids = set(ids) & self._at.keys()
        if ids != self.picked:
            self.picked = ids
            self.update()
            self.picked_changed.emit()

    def toggle(self, job_id: int) -> None:
        self.set_picked(self.picked ^ {job_id})

    def _picture_found(self, job_id: int) -> None:
        self.refresh_tile(job_id)

    # --- layout

    def columns(self, width: int | None = None) -> int:
        width = self.width() if width is None else width
        if self.style == "wall":
            return max(2, width // 250)
        return max(2, (width - 2 * margin_for(width) + 8) // 214)

    def cell(self, index: int) -> QRect:
        width = self.width()
        if self.style == "reel":
            wide = 210 if self.window().width() < NARROW else 264
            side = margin_for(self.window().width())
            return QRect(side + index * (wide + 4), 0, wide, round(wide * 9 / 16) + 30)
        cols = self.columns()
        if self.style == "grid":
            side = margin_for(width)
            step = (width - 2 * side + 8) / cols
            high = round((step - 8) * 9 / 16) + 52
            row, col = divmod(index, cols)
            left = side + round(col * step)
            return QRect(
                left, 4 + row * (high + 12), round(side + (col + 1) * step - 8) - left, high
            )
        step = (width + 4) / cols
        high = round((step - 4) * 9 / 16) + 4

        def box(col: int, row: int, across: int, down: int) -> QRect:
            left = round(col * step)
            return QRect(left, row * high, round((col + across) * step) - 4 - left, down * high - 4)

        if index == 0:
            return box(0, 0, 2, 2)
        beside = 2 * (cols - 2)  # the places to the right of the big one
        if index <= beside:
            row, col = divmod(index - 1, cols - 2)
            return box(col + 2, row, 1, 1)
        row, col = divmod(index - 1 - beside, cols)
        return box(col, row + 2, 1, 1)

    def _size(self) -> None:
        count = len(self.tiles)
        if self.style == "reel":
            last = self.cell(max(0, count - 1))
            self.setFixedSize(
                last.right() + margin_for(self.window().width()) + 1, last.height() + 2
            )
            return
        if not count:
            self.setFixedHeight(0)
            return
        if self.style == "wall":
            high = max(self.cell(0).bottom(), self.cell(count - 1).bottom()) + 1
        else:
            high = self.cell(count - 1).bottom() + 16
        self.setFixedHeight(high)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if self.style != "reel" and event.size().width() != event.oldSize().width():
            self._size()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._size()

    def visible_range(self, area: QRect) -> range:
        """The tiles that can touch `area`: found by arithmetic, not by looking at them all."""
        count = len(self.tiles)
        if not count:
            return range(0)
        if self.style == "reel":
            step = self.cell(1).left() - self.cell(0).left()
            first = (area.left() - self.cell(0).left()) // step
            last = (area.right() - self.cell(0).left()) // step + 1
            return range(max(0, first), max(0, min(count, last + 1)))
        cols = self.columns()
        if self.style == "grid":
            high = self.cell(0).height() + 12
            first = (area.top() - 4) // high * cols
            last = ((area.bottom() - 4) // high + 1) * cols
        else:
            high = max(1, (self.cell(0).height() + 4) // 2)
            first = (area.top() // high - 2) * cols
            last = (area.bottom() // high + 2) * cols
        return range(max(0, first), max(0, min(count, last)))

    def index_at(self, point: QPoint) -> int | None:
        for index in self.visible_range(QRect(point, QSize(1, 1))):
            if self.cell(index).contains(point):
                return index
        if self.style == "wall" and self.tiles and self.cell(0).contains(point):
            return 0
        return None

    def _image_rect(self, rect: QRect) -> QRect:
        if self.style == "wall":
            return rect
        high = rect.height() - (30 if self.style == "reel" else 52)
        return QRect(rect.left(), rect.top(), rect.width(), high)

    def _more_rect(self, rect: QRect) -> QRect:
        return QRect(rect.right() - 43, rect.top() + 8, 36, 36)

    def _chip_rect(self, rect: QRect, text: str) -> QRect:
        metrics = QFontMetrics(_font(13, bold=True))
        image = self._image_rect(rect)
        wide = min(image.width() - 12, metrics.horizontalAdvance(text) + 34)
        return QRect(image.left() + 8, image.bottom() - 36, wide, 28)

    # --- painting

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        area = event.rect()
        shown = list(self.visible_range(area))
        if self.style == "wall" and self.tiles and 0 not in shown:
            shown.insert(0, 0)
        for index in shown:
            rect = self.cell(index)
            if rect.adjusted(-4, -4, 4, 4).intersects(area):
                self._paint(painter, index, rect, self.tiles[index])

    def _paint(self, painter: QPainter, index: int, rect: QRect, tile: Tile) -> None:
        big = self.style == "wall" and index == 0
        self.pictures.want(tile.job)
        picture = self.pictures.large(tile.job) if big else self.pictures.small(tile.job)
        image = self._image_rect(rect)
        if not picture.isNull():
            painter.drawImage(
                QRectF(image), picture, art.cover(picture, image.width(), image.height())
            )
        if tile.bad:
            painter.fillRect(image, QColor(11, 9, 14, 140))
        if tile.tag:
            painter.setFont(_font(13, bold=True))
            wide = painter.fontMetrics().horizontalAdvance(tile.tag) + 16
            box = QRect(image.left() + 8, image.top() + 8, wide, 24)
            painter.fillRect(box, QColor(theme.DANGER) if tile.bad else QColor(11, 9, 14, 220))
            painter.setPen(QColor("#2C0A02") if tile.bad else QColor(theme.TEXT))
            painter.drawText(box, Qt.AlignmentFlag.AlignCenter, tile.tag)
        if self.style == "wall":
            self._words_on(painter, rect, tile, big)
            more = self._more_rect(rect)
            painter.fillRect(more, QColor(11, 9, 14, 230 if index == self._hover else 160))
            icon("more").paint(painter, more.adjusted(8, 8, -8, -8))
        else:
            self._words_below(painter, rect, image, tile)
        if tile.chip:
            chip = self._chip_rect(rect, tile.chip)
            painter.fillRect(chip, QColor(theme.DARK.paper))
            painter.setPen(QColor(theme.DARK.on_paper))
            painter.setFont(_font(13, bold=True))
            painter.drawText(chip.adjusted(10, 0, -20, 0), Qt.AlignmentFlag.AlignVCenter, tile.chip)
            x, y = chip.right() - 12, chip.center().y()
            painter.setBrush(QColor(theme.DARK.on_paper))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawPolygon([QPointF(x - 4, y - 2), QPointF(x + 4, y - 2), QPointF(x, y + 3)])
        if tile.id in self.picked:
            _frame(painter, image, QColor(theme.ACCENT), 4)
        if tile.id == self.current and self.hasFocus():
            _frame(
                painter,
                image.adjusted(4, 4, -4, -4)
                if self.style == "wall"
                else image.adjusted(-3, -3, 3, 3),
                QColor(theme.TEXT),
                3,
            )

    def _words_on(self, painter: QPainter, rect: QRect, tile: Tile, big: bool) -> None:
        pad = 16 if big else 12
        width = rect.width() - 2 * pad
        title = _font(30 if big else 15, bold=True, family=theme.DISPLAY if big else theme.SANS)
        metrics = QFontMetrics(title)
        lines = _wrap(tile.title, metrics, width, 2 if big or rect.height() > 120 else 1)
        step = metrics.height() - (4 if big else 1)
        total = len(lines) * step + 22 + pad
        shade_top = rect.bottom() - min(rect.height(), total + 44)
        shade = QLinearGradient(0, shade_top, 0, rect.bottom())
        for at, alpha in ((0, 0), (0.45, 170), (1, 238)):
            shade.setColorAt(at, QColor(11, 9, 14, alpha))
        painter.fillRect(
            QRect(rect.left(), shade_top, rect.width(), rect.bottom() - shade_top + 1), shade
        )
        y = rect.bottom() - total + 2
        painter.setFont(title)
        painter.setPen(QColor(theme.TEXT))
        for line in lines:
            painter.drawText(QPoint(rect.left() + pad, y + metrics.ascent()), line)
            y += step
        painter.setFont(_font(13))
        painter.setPen(QColor("#DDD7E4"))
        small = painter.fontMetrics()
        painter.drawText(
            QPoint(rect.left() + pad, y + small.ascent() + 3),
            small.elidedText(tile.sub, Qt.TextElideMode.ElideRight, width),
        )

    def _words_below(self, painter: QPainter, rect: QRect, image: QRect, tile: Tile) -> None:
        painter.setFont(_font(15, bold=self.style == "grid"))
        painter.setPen(QColor(theme.TEXT))
        metrics = painter.fontMetrics()
        painter.drawText(
            QPoint(rect.left(), image.bottom() + 8 + metrics.ascent()),
            metrics.elidedText(tile.title, Qt.TextElideMode.ElideRight, rect.width()),
        )
        if self.style == "grid":
            painter.setFont(_font(13))
            painter.setPen(QColor(theme.DANGER if tile.bad else theme.MUTED))
            small = painter.fontMetrics()
            painter.drawText(
                QPoint(rect.left(), image.bottom() + 30 + small.ascent()),
                small.elidedText(tile.sub, Qt.TextElideMode.ElideRight, rect.width()),
            )

    # --- mouse and keys

    def event(self, event) -> bool:
        if event.type() == QEvent.Type.ToolTip:
            index = self.index_at(event.pos())
            if index is None:
                QToolTip.hideText()
            else:
                tile = self.tiles[index]
                QToolTip.showText(event.globalPos(), tile.tip or tile.title, self)
            return True
        return super().event(event)

    def mouseMoveEvent(self, event) -> None:
        index = self.index_at(event.position().toPoint())
        self.setCursor(
            Qt.CursorShape.ArrowCursor if index is None else Qt.CursorShape.PointingHandCursor
        )
        hover = -1 if index is None else index
        if hover != self._hover:
            for old in (self._hover, hover):
                if 0 <= old < len(self.tiles):
                    self.update(self.cell(old))
            self._hover = hover

    def leaveEvent(self, event) -> None:
        old, self._hover = self._hover, -1
        if 0 <= old < len(self.tiles):
            self.update(self.cell(old))

    def mousePressEvent(self, event) -> None:
        point = event.position().toPoint()
        index = self.index_at(point)
        self._pressed = 0
        if index is None:
            return
        tile, rect = self.tiles[index], self.cell(index)
        self.current = tile.id
        self.update()
        if event.button() == Qt.MouseButton.RightButton:
            self.menu.emit(tile.id, event.globalPosition().toPoint())
        elif event.button() != Qt.MouseButton.LeftButton:
            return
        elif tile.chip and self._chip_rect(rect, tile.chip).contains(point):
            self.chipped.emit(tile.id, event.globalPosition().toPoint())
        elif self.style == "wall" and self._more_rect(rect).contains(point):
            self.menu.emit(tile.id, self.mapToGlobal(self._more_rect(rect).bottomLeft()))
        elif self.style == "grid":
            self.toggle(tile.id)
        else:
            self._pressed = tile.id

    def mouseReleaseEvent(self, event) -> None:
        index = self.index_at(event.position().toPoint())
        if index is not None and self._pressed and self.tiles[index].id == self._pressed:
            self._clicked_id = self._pressed
            self._later.start(QApplication.doubleClickInterval())
        self._pressed = 0

    def mouseDoubleClickEvent(self, event) -> None:
        index = self.index_at(event.position().toPoint())
        if index is None or event.button() != Qt.MouseButton.LeftButton:
            return
        if self.style == "grid":
            self.mousePressEvent(event)  # two clicks: picked and let go again
            return
        self._later.stop()
        self.opened.emit(self.tiles[index].id)

    def _clicked(self) -> None:
        if self._clicked_id in self._at and self.isVisible():
            self.chosen.emit(self._clicked_id)

    def keyPressEvent(self, event) -> None:
        key = event.key()
        index = self._at.get(self.current)
        if index is None:
            super().keyPressEvent(event)
            return
        steps = {Qt.Key.Key_Left: -1, Qt.Key.Key_Right: 1}
        target = None
        if key in steps:
            target = index + steps[key]
        elif key in (Qt.Key.Key_Up, Qt.Key.Key_Down) and self.style != "reel":
            target = self._below(index, 1 if key == Qt.Key.Key_Down else -1)
        elif key == Qt.Key.Key_Home:
            target = 0
        elif key == Qt.Key.Key_End:
            target = len(self.tiles) - 1
        elif key == Qt.Key.Key_Space and self.style == "grid":
            self.toggle(self.current)
        elif key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if self.style == "grid":
                self.toggle(self.current)
            else:
                self.chosen.emit(self.current)
        elif key == Qt.Key.Key_Menu or (
            key == Qt.Key.Key_F10 and event.modifiers() & Qt.KeyboardModifier.ShiftModifier
        ):
            where = self.mapToGlobal(self.cell(index).center())
            if self.tiles[index].chip:
                self.chipped.emit(self.current, where)
            else:
                self.menu.emit(self.current, where)
        else:
            super().keyPressEvent(event)
            return
        if target is not None:
            self.go(max(0, min(len(self.tiles) - 1, target)))

    def _below(self, index: int, step: int) -> int:
        """The tile above or below, by where it is on the screen."""
        here = self.cell(index)
        y = here.bottom() + 24 if step > 0 else here.top() - 24
        found = self.index_at(QPoint(here.left() + min(here.width() // 2, 110), y))
        if found is not None:
            return found
        return len(self.tiles) - 1 if step > 0 else index

    def go(self, index: int) -> None:
        self.current = self.tiles[index].id
        self.update()
        parent = self.parentWidget()
        while parent is not None and not isinstance(parent, QScrollArea):
            parent = parent.parentWidget()
        if parent is not None:
            center = self.cell(index).center()
            rect = self.cell(index)
            point = self.mapTo(parent.widget(), center) if parent.widget() else center
            parent.ensureVisible(
                point.x(), point.y(), rect.width() // 2 + 8, rect.height() // 2 + 8
            )

    def focusInEvent(self, event) -> None:
        super().focusInEvent(event)
        self.update()

    def focusOutEvent(self, event) -> None:
        super().focusOutEvent(event)
        self.update()


def _font(size: int, *, bold: bool = False, family: str = theme.SANS) -> QFont:
    font = QFont(family)
    font.setPixelSize(size)
    font.setBold(bold)
    return font


def _frame(painter: QPainter, rect: QRect, color: QColor, width: int) -> None:
    for edge in (
        QRect(rect.left(), rect.top(), rect.width(), width),
        QRect(rect.left(), rect.bottom() - width + 1, rect.width(), width),
        QRect(rect.left(), rect.top(), width, rect.height()),
        QRect(rect.right() - width + 1, rect.top(), width, rect.height()),
    ):
        painter.fillRect(edge, color)


def _wrap(text: str, metrics: QFontMetrics, width: int, most: int) -> list[str]:
    """Up to `most` lines of words that fit `width`, the last one cut with an ellipsis."""
    lines: list[str] = []
    words = text.split()
    for number, word in enumerate(words):
        joined = f"{lines[-1]} {word}" if lines else word
        if lines and metrics.horizontalAdvance(joined) <= width:
            lines[-1] = joined
        elif len(lines) < most:
            lines.append(word)
        else:
            lines[-1] = f"{lines[-1]} {' '.join(words[number:])}"
            break
    return [metrics.elidedText(line, Qt.TextElideMode.ElideRight, width) for line in lines]
