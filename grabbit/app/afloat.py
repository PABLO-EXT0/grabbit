"""The library's river: finished pictures afloat in rows, each row on its own rope of water.

Everything is painted by hand and only what is in view costs anything. The water is drawn once per
set of inks, as strips that repeat, and then only slides; the pictures and their words are kept
ready too. Nothing moves while the page is hidden, the window is in the background, the system
asks for less motion, or nobody has touched the page for a while.
"""

from __future__ import annotations

import math
import time
from collections import OrderedDict
from functools import lru_cache

from PySide6.QtCore import QElapsedTimer, QPoint, QPointF, QRect, QRectF, Qt, QTimer
from PySide6.QtGui import (
    QColor,
    QFontMetrics,
    QGuiApplication,
    QImage,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)

from . import art, joblist, theme
from .pageui import NARROW, PictureGrid, Tile, _font, badge, margin_for
from .pictures import Pictures

ROPE_W, ROPE_H = 1440, 104  # one strip of water; it repeats
FRAME_MS, SLOW_MS = 16, 33  # a big window on a slow machine gets every other frame
COSTLY = 0.006  # seconds a frame may take before that happens
AWAKE = 25.0  # seconds the water keeps moving after the last touch
KEEP = 160  # prepared pictures and captions held in memory
EDGE = 2  # empty pixels around a prepared picture, so its turned edges stay smooth


@lru_cache(maxsize=24)
def rope(inks: tuple[int, ...], layer: int, scale: float) -> QPixmap:
    """Four strands of water in these inks; `layer` 0 lies behind, 1 in front."""
    image = QImage(
        round(ROPE_W * scale), round(ROPE_H * scale), QImage.Format.Format_ARGB32_Premultiplied
    )
    image.setDevicePixelRatio(scale)
    image.fill(0)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    turn = math.tau / ROPE_W
    middle = ROPE_H * 0.44
    for strand in range(4):
        number = layer * 4 + strand
        tones = theme.TONES[inks[number % len(inks)]]
        tone = tones[(3, 1, 2, 2, 0, 2, 3, 1)[number]]
        slow, quick = 1 + strand % 2, 2 + (number * 5) % 3  # whole waves: the strip repeats
        a, b = number * 1.7 + 0.4, number * 2.9
        points = []
        for step in range(0, ROPE_W + 13, 12):
            at = step * turn
            y = middle + 19 * math.sin(slow * at + a) + 10 * math.sin(quick * at + b)
            body = 6.6 + 3 * math.sin((1 + strand % 3) * at + b * 1.3)
            points.append((step, y, body))
        path = QPainterPath(QPointF(points[0][0], points[0][1] - points[0][2]))
        for x, y, body in points[1:]:
            path.lineTo(x, y - body)
        for x, y, body in reversed(points):
            path.lineTo(x, y + body)
        path.closeSubpath()
        painter.fillPath(path, QColor(tone))
        # The current inside the strand: hair lines, and here and there a glint.
        line = QColor(tones[0] if number % 8 else "#FFFFFF")
        line.setAlpha(150)
        painter.setPen(QPen(line, 1))
        for share in (-0.45, 0.3):
            hair = QPainterPath(QPointF(points[0][0], points[0][1] + points[0][2] * share))
            for x, y, body in points[1:]:
                hair.lineTo(x, y + body * share)
            painter.drawPath(hair)
        glint = QPen(QColor(255, 255, 255, 230), 2.4)
        glint.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(glint)
        for spot in range(1 + strand % 2):
            at = (number * 23 + spot * 61) % (len(points) - 4)
            (x0, y0, _), (x1, y1, _) = points[at], points[at + 2]
            painter.drawLine(QPointF(x0, y0), QPointF(x1, y1))
    painter.end()
    return QPixmap.fromImage(image)


class _Float:
    """One picture on the water: how far it is lifted and pushed aside, each on a spring."""

    __slots__ = ("lift", "speed", "aside", "drift")

    def __init__(self) -> None:
        self.lift = self.speed = self.aside = self.drift = 0.0

    def step(self, dt: float, to: float) -> bool:
        """Move on; returns whether it is still moving."""
        self.speed += ((to - self.lift) * 240 - self.speed * 15) * dt
        self.lift += self.speed * dt
        self.drift += (-self.aside * 160 - self.drift * 13) * dt
        self.aside += self.drift * dt
        if abs(self.speed) + abs(to - self.lift) + abs(self.aside) + abs(self.drift) > 0.02:
            return True
        self.lift, self.speed, self.aside, self.drift = to, 0.0, 0.0, 0.0
        return False


class Afloat(PictureGrid):
    """The library's pictures. A click or Enter chooses one, a double click opens its file."""

    TOP = 22

    def __init__(self, pictures: Pictures, name: str, parent=None):
        super().__init__(pictures, "river", name, parent)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
        self._floats: dict[int, _Float] = {}
        self._ready: OrderedDict[tuple, QPixmap] = OrderedDict()
        self._clock = 0.0  # the river's own time: it stands still while nobody looks
        self._pace = 0.0  # 0 stands still, 1 flows
        self._touched = time.monotonic()
        self._held = 0  # the picture under a pressed button
        self._cost = 0.0  # what a frame takes, smoothed
        self._last = QElapsedTimer()
        self._timer = QTimer(self)
        self._timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._timer.setInterval(FRAME_MS)
        self._timer.timeout.connect(self._tick)
        QGuiApplication.instance().applicationStateChanged.connect(self._app_state)

    # --- layout: columns of pictures with room for their words and the water below

    def _measure(self) -> tuple[int, int, int, int, int, int]:
        """Columns, side margin, gap, picture width and height, and the height of a row."""
        width = max(1, self.width())
        side = margin_for(width)
        narrow = width < NARROW
        gap, least = (16, 150) if narrow else (24, 200)
        cols = max(2, (width - 2 * side + gap) // (least + gap))
        wide = max(60, (width - 2 * side - gap * (cols - 1)) // cols)
        high = round(wide * 9 / 16)
        return cols, side, gap, wide, high, high + 98

    def columns(self, width: int | None = None) -> int:
        return self._measure()[0]

    def cell(self, index: int) -> QRect:
        cols, side, gap, wide, high, row_high = self._measure()
        row, col = divmod(index, cols)
        return QRect(side + col * (wide + gap), self.TOP + row * row_high, wide, high + 68)

    def _image_rect(self, rect: QRect) -> QRect:
        return QRect(rect.left(), rect.top(), rect.width(), rect.height() - 68)

    def visible_range(self, area: QRect) -> range:
        count = len(self.tiles)
        cols, _, _, _, _, row_high = self._measure()
        first = max(0, (area.top() - self.TOP - 12) // row_high)
        last = (area.bottom() - self.TOP + 24) // row_high
        return range(min(count, first * cols), max(0, min(count, (last + 1) * cols)))

    def _below(self, index: int, step: int) -> int:
        to = index + step * self.columns()
        return to if to >= 0 else index

    # --- the clock

    def awake(self) -> bool:
        """Whether somebody may be looking."""
        window = self.window()
        return (
            self.isVisible()
            and not window.isMinimized()
            and QGuiApplication.applicationState() == Qt.ApplicationState.ApplicationActive
            and time.monotonic() - self._touched < AWAKE
            and not theme.still()
        )

    def touch(self) -> None:
        """Somebody is here: let the water run."""
        self._touched = time.monotonic()
        if not self._timer.isActive() and self.isVisible():
            self._last.start()
            self._timer.start()

    def _app_state(self, state) -> None:
        if state == Qt.ApplicationState.ApplicationActive:
            self.touch()

    def _tick(self) -> None:
        dt = min(0.05, self._last.restart() / 1000)
        flows = self.awake()
        self._pace += ((1.0 if flows else 0.0) - self._pace) * (1 - math.exp(-dt / 0.5))
        if theme.still():
            self._pace = 0.0
        self._clock += dt * self._pace
        moving = False
        over = self.tiles[self._hover].id if 0 <= self._hover < len(self.tiles) else 0
        for job_id in {over, self._held} - {0}:
            self._floats.setdefault(job_id, _Float())
        for job_id, each in list(self._floats.items()):
            to = -0.7 if job_id == self._held else 1.0 if job_id == over else 0.0
            for _ in range(2):  # two half steps keep a stiff spring steady
                busy = each.step(dt / 2, to)
            moving |= busy
            if not busy and not to:
                del self._floats[job_id]
        if not self.isVisible() or (not flows and not moving and self._pace < 0.01):
            self._timer.stop()
            self._pace = 0.0
        self.update()

    # --- painting

    def _picture_of(self, tile: Tile, wide: int, high: int, scale: float) -> QPixmap:
        """The picture in its soft shape, with its badge, ready to lie on the water."""
        picture = self.pictures.small(tile.job)
        p = theme.current()
        key = ("picture", picture.cacheKey(), wide, high, scale, tile.tag, tile.bad, p.name)
        if (known := self._ready.get(key)) is not None:
            self._ready.move_to_end(key)
            return known
        image = QImage(
            round((wide + 2 * EDGE) * scale),
            round((high + 2 * EDGE) * scale),
            QImage.Format.Format_ARGB32_Premultiplied,
        )
        image.setDevicePixelRatio(scale)
        image.fill(0)
        painter = QPainter(image)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.translate(EDGE, EDGE)
        whole = QRectF(0, 0, wide, high)
        if not picture.isNull():
            fitted = QImage(
                round(wide * scale), round(high * scale), QImage.Format.Format_ARGB32_Premultiplied
            )
            fitted.fill(0)
            inner = QPainter(fitted)
            inner.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            inner.drawImage(QRectF(fitted.rect()), picture, art.cover(picture, wide, high))
            inner.end()
            if tile.bad:
                fitted = art.pale(fitted, joblist.site_of(tile.job))
            # A brush, not a clip: only a brush gives the shape smooth edges.
            painter.setPen(Qt.PenStyle.NoPen)
            brush = QPixmap.fromImage(fitted)
            brush.setDevicePixelRatio(scale)
            painter.setBrush(brush)
            painter.drawPath(art.vessel(whole))
        if tile.tag:
            badge(painter, QPoint(9, high - 34), tile.tag, bad=tile.bad)
        painter.end()
        return self._keep(key, QPixmap.fromImage(image))

    def _words_of(self, tile: Tile, wide: int, scale: float) -> QPixmap:
        p = theme.current()
        key = ("words", tile.title, tile.sub, tile.bad, wide, scale, p.name)
        if (known := self._ready.get(key)) is not None:
            self._ready.move_to_end(key)
            return known
        pixmap = QPixmap(round(wide * scale), round(42 * scale))
        pixmap.setDevicePixelRatio(scale)
        pixmap.fill(QColor(p.bg))
        painter = QPainter(pixmap)
        cut = Qt.TextElideMode.ElideRight
        font = _font(16, bold=True)
        metrics = QFontMetrics(font)
        painter.setFont(font)
        painter.setPen(QColor(p.text))
        painter.drawText(0, metrics.ascent(), metrics.elidedText(tile.title, cut, wide))
        top = metrics.height()
        font = _font(14)
        metrics = QFontMetrics(font)
        painter.setFont(font)
        painter.setPen(QColor(p.danger if tile.bad else p.muted))
        painter.drawText(0, top + metrics.ascent(), metrics.elidedText(tile.sub, cut, wide))
        painter.end()
        return self._keep(key, pixmap)

    def _keep(self, key: tuple, pixmap: QPixmap) -> QPixmap:
        self._ready[key] = pixmap
        while len(self._ready) > KEEP:
            self._ready.popitem(last=False)
        return pixmap

    def paintEvent(self, event) -> None:
        began = time.perf_counter()
        self._paint_river(event)
        self._cost += (time.perf_counter() - began - self._cost) * 0.1
        pace = self._timer.interval()
        if pace == FRAME_MS and self._cost > COSTLY:
            self._timer.setInterval(SLOW_MS)
        elif pace == SLOW_MS and self._cost < COSTLY / 2:
            self._timer.setInterval(FRAME_MS)

    def _paint_river(self, event) -> None:
        painter = QPainter(self)
        area = event.rect()
        painter.fillRect(area, QColor(theme.BG))
        shown = self.visible_range(area)
        if not shown:
            return
        cols, _, _, wide, high, row_high = self._measure()
        scale = self.devicePixelRatioF()
        for row in range(shown.start // cols, (shown.stop - 1) // cols + 1):
            top = self.TOP + row * row_high + high - ROPE_H // 2 - 14
            self._paint_rope(painter, row, cols, top, scale)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        lifted = []
        for index in shown:
            tile = self.tiles[index]
            each = self._floats.get(tile.id)
            if each is not None and each.lift > 0.01:
                lifted.append(index)  # last, over its neighbours
            else:
                self._paint_float(painter, index, cols, wide, high, scale)
        for index in lifted:
            self._paint_float(painter, index, cols, wide, high, scale)

    def _paint_rope(self, painter: QPainter, row: int, cols: int, top: int, scale: float) -> None:
        inks: list[int] = []
        for tile in self.tiles[row * cols : (row + 1) * cols]:
            ink = theme.ink_index(joblist.site_of(tile.job))
            if ink not in inks:
                inks.append(ink)
        for layer, speed in ((0, 17.0), (1, 34.0)):
            strip = rope(tuple(inks[:4]), layer, scale)
            left = (self._clock * speed + row * 377 + layer * 190) % ROPE_W - ROPE_W
            while left < self.width():
                painter.drawPixmap(QPointF(round(left * scale) / scale, top), strip)
                left += ROPE_W

    def _paint_float(
        self, painter: QPainter, index: int, cols: int, wide: int, high: int, scale: float
    ) -> None:
        tile, rect = self.tiles[index], self.cell(index)
        self.pictures.want(tile.job)
        row, col = divmod(index, cols)
        t, each = self._clock, self._floats.get(tile.id)
        lift = each.lift if each else 0.0
        calm = 1 - 0.6 * max(0.0, min(1.0, lift))
        sway = 3 * math.sin(t * 0.9 + col * 1.3 + row) + 5 * math.sin(tile.id * 4.7)
        tilt = 0.5 * math.sin(t * 0.7 + col * 2) + 1.1 * math.sin(tile.id * 7.3)
        painter.drawPixmap(rect.left(), rect.top() + high + 23, self._words_of(tile, wide, scale))
        painter.save()
        painter.translate(
            rect.left() + wide / 2 + (each.aside if each else 0.0),
            rect.top() + high / 2 + sway * calm - 5 * lift,
        )
        painter.rotate(tilt * calm)
        size = 1 + 0.05 * lift
        painter.scale(size, size)
        painter.drawPixmap(
            QPointF(-wide / 2 - EDGE, -high / 2 - EDGE), self._picture_of(tile, wide, high, scale)
        )
        if tile.id in self.picked:
            ring = QRectF(-wide / 2, -high / 2, wide, high).adjusted(-4, -4, 4, 4)
            painter.setPen(QPen(QColor(theme.TEXT), 4))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPath(art.vessel(ring, art.BELLY + 4, art.CORNER + 3))
            mark = QPointF(wide / 2 - 18, -high / 2 + 16)
            painter.setBrush(QColor(theme.TEXT))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawEllipse(mark, 12, 12)
            painter.setPen(QPen(QColor("#000000"), 3))
            painter.drawLine(mark + QPointF(-6, 0), mark + QPointF(-2, 5))
            painter.drawLine(mark + QPointF(-2, 5), mark + QPointF(6, -4))
        if tile.id == self.current and self.hasFocus():
            painter.setPen(QPen(QColor(theme.TEXT), 3))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            ring = QRectF(-wide / 2, -high / 2, wide, high).adjusted(-4, -4, 4, 4)
            painter.drawPath(art.vessel(ring, art.BELLY + 4, art.CORNER + 3))
        painter.restore()

    def picture_box(self, job_id: int) -> QRect | None:
        """Where a picture lies, in this widget."""
        index = self._at.get(job_id)
        return None if index is None else self._image_rect(self.cell(index))

    # --- hands

    def _push(self, index: int, strength: float) -> None:
        """The neighbours of a touched picture are nudged aside by the wave."""
        cols = self.columns()
        for near, way in ((index - 1, -1), (index + 1, 1)):
            if 0 <= near < len(self.tiles) and near // cols == index // cols:
                each = self._floats.setdefault(self.tiles[near].id, _Float())
                each.drift += way * strength

    def mouseMoveEvent(self, event) -> None:
        before = self._hover
        super().mouseMoveEvent(event)
        if self._hover != before and self._hover >= 0 and not theme.still():
            self._push(self._hover, 110)
        self.touch()

    def leaveEvent(self, event) -> None:
        super().leaveEvent(event)
        self._held = 0
        self.touch()

    def mousePressEvent(self, event) -> None:
        super().mousePressEvent(event)
        self._held = self._pressed
        if self._held and not theme.still():
            self._push(self._at[self._held], 190)
        self.touch()

    def mouseReleaseEvent(self, event) -> None:
        index = self.index_at(event.position().toPoint())
        chosen = self._pressed
        self._pressed = self._held = 0
        self.touch()
        if index is not None and chosen and self.tiles[index].id == chosen:
            self.chosen.emit(chosen)

    def keyPressEvent(self, event) -> None:
        self.touch()
        super().keyPressEvent(event)

    def moveEvent(self, event) -> None:  # the page scrolls by moving this widget
        super().moveEvent(event)
        self.touch()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._ready.clear()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self.touch()

    def hideEvent(self, event) -> None:
        super().hideEvent(event)
        self._timer.stop()
        self._pace, self._held = 0.0, 0
        self._floats.clear()
