"""Painting pictures the Big screen way: cut into tiles that sharpen as their bytes arrive.

Nothing here knows about downloads beyond "which share of the file is on the disk"; the pictures
themselves come from `pictures.py`.
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterable, Sequence
from functools import lru_cache

from PySide6.QtCore import QPointF, QRect, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QConicalGradient,
    QFont,
    QImage,
    QLinearGradient,
    QPainter,
    QPen,
    QRadialGradient,
)

from . import theme

Run = tuple[float, float]  # a filled part of the file, from and to, each 0 to 1
WHOLE: tuple[Run, ...] = ((0.0, 1.0),)
LOW_W, LOW_H = 32, 18  # the blocky version of a picture that is still arriving

# Pairs of a dark and a light tone for the drawn stand-ins; a site always gets the same pair.
TONES = (
    ("#3A0A24", "#FF4A8D"),
    ("#0D2436", "#4FB7FF"),
    ("#2B1436", "#B98BFF"),
    ("#36200A", "#FFAB40"),
    ("#0C2B22", "#4BD8A0"),
    ("#371212", "#FF7A5C"),
)


def runs(segments: Iterable, size: int | None) -> tuple[Run, ...]:
    """The filled parts of a file from its connections' offsets, in file order."""
    if not size:
        return ()
    return tuple(
        (s.start / size, min(1.0, (s.start + s.done) / size)) for s in segments if s.done > 0
    )


def lit(filled: Sequence[Run], count: int) -> list[bool]:
    """Which of `count` tiles, each an equal share of the file, have fully arrived."""
    on = [False] * count
    for start, stop in filled:
        # A hair of tolerance: 0.3 * 10 must count as 3 whole tiles.
        first, last = int(-(-(start * count - 1e-6) // 1)), int(stop * count + 1e-6)
        for index in range(max(0, first), min(count, last)):
            on[index] = True
    return on


def cover(image: QImage, width: int, height: int) -> QRectF:
    """The part of `image` that fills a width x height area without distortion."""
    iw, ih = image.width(), image.height()
    scale = max(width / iw, height / ih) if iw and ih else 1
    w, h = width / scale, height / scale
    return QRectF((iw - w) / 2, (ih - h) / 2, w, h)


def low(image: QImage) -> QImage:
    """The blocky version of a picture."""
    return image.scaled(
        LOW_W,
        LOW_H,
        Qt.AspectRatioMode.IgnoreAspectRatio,
        Qt.TransformationMode.SmoothTransformation,
    )


def tile_rect(index: int, cols: int, rows: int, width: int, height: int) -> QRect:
    col, row = index % cols, index // cols
    left, top = round(col * width / cols), round(row * height / rows)
    return QRect(
        left,
        top,
        round((col + 1) * width / cols) - left,
        round((row + 1) * height / rows) - top,
    )


class Mosaic:
    """One picture at one size, composed so that a step costs only the tiles that changed."""

    def __init__(self, cols: int, rows: int, dim: float = 0.5):
        self.cols, self.rows, self.dim = cols, rows, dim
        self.image: QImage | None = None  # what to draw
        self.hot: dict[int, float] = {}  # tiles that arrived just now, and how far their flash is
        self._sharp: QImage | None = None
        self._key: tuple = ()
        self._on: list[bool] = []

    def update(self, picture: QImage, filled: Sequence[Run], width: int, height: int) -> bool:
        """Compose `picture`; returns whether anything changed."""
        if width < 1 or height < 1 or picture.isNull():
            return False
        on = lit(filled, self.cols * self.rows)
        key = (picture.cacheKey(), width, height)
        lost = any(was and not now for was, now in zip(self._on, on, strict=False))
        if key != self._key or lost:
            self._compose(picture, width, height)
            self._key, self.hot = key, {}
            fresh = [i for i, now in enumerate(on) if now]
        else:
            fresh = [
                i for i, (was, now) in enumerate(zip(self._on, on, strict=True)) if now and not was
            ]
            self.hot.update(dict.fromkeys(fresh, 1.0))
        self._on = on
        if fresh:
            painter = QPainter(self.image)
            for index in fresh:
                rect = tile_rect(index, self.cols, self.rows, width, height)
                painter.drawImage(rect, self._sharp, rect)
            painter.end()
        return bool(fresh) or lost or not self._on

    def _compose(self, picture: QImage, width: int, height: int) -> None:
        source, target = cover(picture, width, height), QRectF(0, 0, width, height)
        self._sharp = QImage(width, height, QImage.Format.Format_RGB32)
        painter = QPainter(self._sharp)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.drawImage(target, picture, source)
        painter.end()
        self.image = QImage(width, height, QImage.Format.Format_RGB32)
        painter = QPainter(self.image)
        painter.drawImage(target, low(self._sharp), QRectF(0, 0, LOW_W, LOW_H))
        veil = QColor(theme.BG)
        veil.setAlphaF(self.dim)
        painter.fillRect(self.image.rect(), veil)
        painter.end()

    def cool(self, step: float) -> None:
        """Let the flashes fade."""
        self.hot = {i: left - step for i, left in self.hot.items() if left > step}

    def paint(self, painter: QPainter, target: QRectF) -> None:
        if self.image is None:
            return
        painter.drawImage(target, self.image)
        if not self.hot:
            return
        width, height = self.image.width(), self.image.height()
        sx, sy = target.width() / width, target.height() / height
        for index, left in self.hot.items():
            r = tile_rect(index, self.cols, self.rows, width, height)
            painter.fillRect(
                QRectF(
                    target.x() + r.x() * sx,
                    target.y() + r.y() * sy,
                    r.width() * sx,
                    r.height() * sy,
                ),
                QColor(255, 225, 238, int(200 * left)),
            )


def tones(site: str) -> tuple[QColor, QColor]:
    pick = hashlib.sha1((site or "direct").encode()).digest()[0] % len(TONES)
    return QColor(TONES[pick][0]), QColor(TONES[pick][1])


@lru_cache(maxsize=64)
def leader(site: str, label: str) -> QImage:
    """The stand-in for a download without a picture: a frame of film leader, in the site's
    colours, with `label` (a short word such as MP3) where the countdown number would be."""
    width, height = 1280, 720
    dark, light = tones(site)
    image = QImage(width, height, QImage.Format.Format_RGB32)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    centre = QPointF(width * 0.5, height * 0.46)
    glow = QRadialGradient(centre, width * 0.62)
    glow.setColorAt(0, _mix(dark, light, 0.42))
    glow.setColorAt(0.55, _mix(dark, light, 0.12))
    glow.setColorAt(1, dark.darker(170))
    painter.fillRect(image.rect(), glow)

    sweep = QConicalGradient(centre, 90)  # the hand of the countdown, part of the way round
    edge = _mix(dark, light, 0.6)
    for at, alpha in ((0.0, 0), (0.34, 0), (0.3401, 40), (1.0, 150)):
        edge.setAlpha(alpha)
        sweep.setColorAt(at, edge)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(sweep)
    painter.drawRect(image.rect())

    line = QColor(255, 255, 255, 80)
    painter.setPen(QPen(line, 3))
    painter.drawLine(QPointF(0, centre.y()), QPointF(width, centre.y()))
    painter.drawLine(QPointF(centre.x(), 0), QPointF(centre.x(), height))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    for radius, weight in ((250, 9), (212, 4)):
        painter.setPen(QPen(QColor(255, 255, 255, 190), weight))
        painter.drawEllipse(centre, radius, radius)
    disc = _mix(dark, light, 0.2)
    disc.setAlpha(225)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(disc)
    painter.drawEllipse(centre, 206, 206)

    font = QFont(theme.DISPLAY)
    font.setBold(True)
    font.setPixelSize({1: 230, 2: 170, 3: 120, 4: 92}.get(len(label), 74))
    painter.setFont(font)
    painter.setPen(QColor("#FFFFFF"))
    painter.drawText(
        QRectF(centre.x() - 206, centre.y() - 206, 412, 412), Qt.AlignmentFlag.AlignCenter, label
    )
    foot = QLinearGradient(0, height * 0.7, 0, height)
    foot.setColorAt(0, QColor(11, 9, 14, 0))
    foot.setColorAt(1, QColor(11, 9, 14, 150))
    painter.fillRect(image.rect(), foot)
    painter.end()
    return image


def _mix(a: QColor, b: QColor, share: float) -> QColor:
    return QColor(
        *(round(x + (y - x) * share) for x, y in zip(a.getRgb()[:3], b.getRgb()[:3], strict=True))
    )
