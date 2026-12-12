"""Small custom widgets of the dashboard: the live speed graph."""

from collections import deque

from PySide6.QtCore import QPointF
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget

from . import theme

SAMPLES = 60  # one a second: the last minute


class SpeedGraph(QWidget):
    """A sparkline of the total download speed."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.samples: deque[float] = deque([0.0] * SAMPLES, maxlen=SAMPLES)
        self.setMinimumSize(160, 40)
        self.setAccessibleName("Speed graph")

    def push(self, speed: float) -> None:
        self.samples.append(max(0.0, float(speed)))
        self.update()

    def paintEvent(self, event) -> None:
        p = theme.current()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        top = max(self.samples) or 1.0
        step = w / (SAMPLES - 1)
        points = [QPointF(i * step, h - 3 - (h - 6) * s / top) for i, s in enumerate(self.samples)]
        line = QPainterPath(points[0])
        for point in points[1:]:
            line.lineTo(point)
        area = QPainterPath(line)
        area.lineTo(w, h)
        area.lineTo(0, h)
        area.closeSubpath()
        fill = QColor(p.accent_ink)
        fill.setAlpha(50)
        painter.fillPath(area, fill)
        painter.setPen(QPen(QColor(p.accent_ink), 1.6))
        painter.drawPath(line)
