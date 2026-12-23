"""Drawing for River: printed covers, soft picture shapes, icons in the colour of the text, and
the tiles of a picture that sharpen as their bytes arrive.

Nothing here knows about downloads beyond "which share of the file is on the disk"; the pictures
themselves come from `pictures.py`.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Sequence
from functools import lru_cache

from PySide6.QtCore import QRect, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetricsF,
    QIcon,
    QImage,
    QPainter,
    QPainterPath,
    QPixmap,
)
from PySide6.QtWidgets import QApplication

from . import theme

Run = tuple[float, float]  # a filled part of the file, from and to, each 0 to 1
WHOLE: tuple[Run, ...] = ((0.0, 1.0),)
LOW_W, LOW_H = 32, 18  # the blocky version of a picture that is still arriving

CORNER, BELLY = 4, 20  # a picture's shape: crisp above, round below, like a vessel


# --- icons


@lru_cache(maxsize=128)
def _tinted(name: str, color: str) -> QIcon:
    icon = QIcon()
    for suffix, scale in (("", 1), ("@2x", 2)):
        image = QImage(str(theme.ICONS / f"{name}{suffix}.png"))
        if image.isNull():
            continue
        image = image.convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)
        painter = QPainter(image)
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
        painter.fillRect(QRect(0, 0, image.width(), image.height()), QColor(color))
        painter.end()
        pixmap = QPixmap.fromImage(image)
        pixmap.setDevicePixelRatio(scale)
        icon.addPixmap(pixmap)
    return icon


def icon(name: str, role: str = "text") -> QIcon:
    """An icon in a colour of the active palette: "text", "on_main", "muted", "danger", ..."""
    return _tinted(name, getattr(theme.current(), role))


def put_icon(button, name: str, role: str = "text") -> None:
    """Give a button an icon that changes with the theme (see `repaint_icons`)."""
    button.setProperty("inkIcon", name)
    button.setProperty("inkRole", role)
    button.setIcon(icon(name, role))


def repaint_icons() -> None:
    """After the palette changed: every icon given with `put_icon`, in the new colours."""
    for widget in QApplication.allWidgets():
        if name := widget.property("inkIcon"):
            widget.setIcon(icon(name, widget.property("inkRole") or "text"))


# --- shapes


def vessel(rect: QRectF, belly: float = BELLY, corner: float = CORNER) -> QPainterPath:
    """The outline of a picture: small corners above, large ones below."""
    x, y, w, h = rect.x(), rect.y(), rect.width(), rect.height()
    r, b = min(corner, w / 2, h / 2), min(belly, w / 2, h / 2)
    path = QPainterPath()
    path.moveTo(x + r, y)
    path.lineTo(x + w - r, y)
    path.arcTo(x + w - 2 * r, y, 2 * r, 2 * r, 90, -90)
    path.lineTo(x + w, y + h - b)
    path.arcTo(x + w - 2 * b, y + h - 2 * b, 2 * b, 2 * b, 0, -90)
    path.lineTo(x + b, y + h)
    path.arcTo(x, y + h - 2 * b, 2 * b, 2 * b, 270, -90)
    path.lineTo(x, y + r)
    path.arcTo(x, y, 2 * r, 2 * r, 180, -90)
    path.closeSubpath()
    return path


def pool(rect: QRectF, wobble: float = 0.0) -> QPainterPath:
    """A puddle that fills `rect`: a soft shape, never quite the same on two sides."""
    x, y, w, h = rect.x(), rect.y(), rect.width(), rect.height()
    r = min(64.0, w / 3, h / 3)
    d = 7 + 2 * math.sin(wobble)
    path = QPainterPath()
    path.moveTo(x + r, y + d * 0.6)
    path.cubicTo(x + w * 0.35, y - d * 0.4, x + w * 0.7, y, x + w - r, y + d * 0.3)
    path.cubicTo(
        x + w - r * 0.3, y + d * 0.5, x + w - d * 0.7, y + r * 0.35, x + w - d * 0.3, y + r
    )
    path.cubicTo(x + w + d * 0.1, y + h * 0.4, x + w, y + h * 0.65, x + w - d * 0.8, y + h - r)
    path.cubicTo(
        x + w - d * 1.4,
        y + h - r * 0.3,
        x + w - r * 0.35,
        y + h - d * 0.4,
        x + w - r,
        y + h - d * 0.2,
    )
    path.cubicTo(x + w * 0.65, y + h, x + w * 0.3, y + h - d * 0.2, x + r, y + h - d * 0.6)
    path.cubicTo(x + r * 0.3, y + h - d * 0.9, x + d, y + h - r * 0.35, x + d * 0.5, y + h - r)
    path.cubicTo(x, y + h * 0.6, x + d * 0.1, y + h * 0.35, x + d * 0.6, y + r)
    path.cubicTo(x + d, y + r * 0.3, x + r * 0.35, y + d, x + r, y + d * 0.6)
    path.closeSubpath()
    return path


# --- tiles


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
                QColor(255, 255, 255, int(200 * left)),
            )


@lru_cache(maxsize=64)
def leader(site: str, label: str) -> QImage:
    """The stand-in for a download without a picture: a cover printed in the site's ink, with
    `label` (a short word such as MP3) as large as it goes."""
    width, height = 1280, 720
    _, light, full, deep = theme.tones_for(site)
    image = QImage(width, height, QImage.Format.Format_RGB32)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.fillRect(image.rect(), QColor(full))
    painter.setPen(Qt.PenStyle.NoPen)
    turn = len(label)
    for color, level, swing, pace, phase, edge in (
        (deep, 469, 69, 0.0054, 0, height),
        (light, 165, 80, 0.0041, 2, 0),
    ):
        wave = QPainterPath()
        wave.moveTo(0, edge)
        for x in range(0, width + 20, 20):
            wave.lineTo(x, level + swing * math.sin(x * pace + phase + turn))
        wave.lineTo(width, edge)
        wave.closeSubpath()
        shade = QColor(color)
        shade.setAlphaF(1 if edge else 0.5)
        painter.setBrush(shade)
        painter.drawPath(wave)
    font = QFont(theme.DISPLAY)
    font.setBold(True)
    font.setPixelSize(500)
    font.setLetterSpacing(QFont.SpacingType.PercentageSpacing, 95)
    room = QFontMetricsF(font).horizontalAdvance(label)
    if room > width * 0.86:
        font.setPixelSize(max(40, int(500 * width * 0.86 / room)))
    painter.setFont(font)
    painter.setPen(QColor(theme.on_ink(full)))
    painter.drawText(QRectF(0, 0, width, height), Qt.AlignmentFlag.AlignCenter, label)
    painter.end()
    return image


def pale(image: QImage, site: str) -> QImage:
    """A picture as a pale print in its site's ink: how a file looks that is not there."""
    box = QRect(0, 0, image.width(), image.height())
    out = image.convertToFormat(QImage.Format.Format_Grayscale8).convertToFormat(
        QImage.Format.Format_ARGB32_Premultiplied
    )
    night = theme.current().name == "night"
    Mode = QPainter.CompositionMode
    painter = QPainter(out)
    painter.setCompositionMode(
        Mode.CompositionMode_Multiply if night else Mode.CompositionMode_Screen
    )
    painter.fillRect(box, QColor(theme.tones_for(site)[1]))
    painter.setCompositionMode(Mode.CompositionMode_SourceOver)
    veil = QColor(theme.BG)
    veil.setAlphaF(0.55 if night else 0.45)
    painter.fillRect(box, veil)
    painter.end()
    return out
