"""Reusable custom widgets for the Smoked Obsidian Gold dashboard."""

from collections import deque

from PySide6.QtCore import QPointF, QRect, QSize, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
)
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLayout,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from . import theme

SAMPLES = 60  # one sample per second: the last minute


def _format_rate(value: float) -> str:
    units = ("B/s", "KB/s", "MB/s", "GB/s")
    rate = max(0.0, float(value))
    idx = 0
    while rate >= 1024.0 and idx < len(units) - 1:
        rate /= 1024.0
        idx += 1
    return f"{rate:.1f} {units[idx]}" if idx > 0 else f"{int(rate)} {units[idx]}"


class SpeedGraph(QWidget):
    """A smooth gold-to-cyan gradient area graph of live download speed."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.samples: deque[float] = deque([0.0] * SAMPLES, maxlen=SAMPLES)
        self.setMinimumSize(160, 48)
        self.setAccessibleName("Speed graph")

    def push(self, speed: float) -> None:
        self.samples.append(max(0.0, float(speed)))
        self.update()

    def paintEvent(self, event) -> None:
        p = theme.current()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        w = float(self.width())
        h = float(self.height())
        if w <= 2 or h <= 2:
            return

        top_pad = 16.0
        bottom_pad = 4.0
        plot_h = max(4.0, h - top_pad - bottom_pad)
        peak = max(self.samples)
        scale = peak if peak > 0 else 1.0
        latest = self.samples[-1]

        # Subtle horizontal gridlines
        grid_pen = QPen(QColor(255, 255, 255, 18), 1.0)
        painter.setPen(grid_pen)
        for frac in (0.25, 0.5, 0.75):
            gy = top_pad + plot_h * frac
            painter.drawLine(QPointF(0, gy), QPointF(w, gy))

        step = w / max(1, SAMPLES - 1)
        points = [
            QPointF(i * step, top_pad + plot_h * (1.0 - s / scale))
            for i, s in enumerate(self.samples)
        ]

        # Smooth cubic curve through sample points
        line = QPainterPath(points[0])
        for prev, curr in zip(points, points[1:], strict=False):
            mid_x = (prev.x() + curr.x()) * 0.5
            line.cubicTo(mid_x, prev.y(), mid_x, curr.y(), curr.x(), curr.y())

        area = QPainterPath(line)
        area.lineTo(w, h)
        area.lineTo(0.0, h)
        area.closeSubpath()

        fill_grad = QLinearGradient(0.0, top_pad, w, h)
        start_fill = QColor(p.accent)
        start_fill.setAlpha(72)
        end_fill = QColor(p.accent2)
        end_fill.setAlpha(18)
        fill_grad.setColorAt(0.0, start_fill)
        fill_grad.setColorAt(1.0, end_fill)
        painter.fillPath(area, fill_grad)

        stroke_grad = QLinearGradient(0.0, 0.0, w, 0.0)
        stroke_grad.setColorAt(0.0, QColor(p.accent))
        stroke_grad.setColorAt(1.0, QColor(p.accent2))
        painter.setPen(QPen(stroke_grad, 1.8))
        painter.drawPath(line)

        if latest > 0:
            head = points[-1]
            halo = QColor(p.accent2)
            halo.setAlpha(90)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(halo)
            painter.drawEllipse(head, 6.0, 6.0)
            painter.setBrush(QColor(p.accent2))
            painter.drawEllipse(head, 2.5, 2.5)

        # Live peak and current readout
        font = QFont(self.font())
        font.setPointSize(9)
        font.setWeight(QFont.Weight.DemiBold)
        painter.setFont(font)
        painter.setPen(QColor(p.muted))
        painter.drawText(
            QRect(4, 1, int(w * 0.5), 14),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            f"Peak {_format_rate(peak)}",
        )
        painter.setPen(QColor(p.accent_ink))
        painter.drawText(
            QRect(int(w * 0.5), 1, int(w * 0.5) - 4, 14),
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
            _format_rate(latest),
        )


class FlowLayout(QLayout):
    """A wrapping Qt layout for filter chips and priority pills."""

    def __init__(self, parent=None, margin: int = 0, spacing: int = 8):
        super().__init__(parent)
        self._items = []
        self.setContentsMargins(margin, margin, margin, margin)
        self.setSpacing(spacing)

    def addItem(self, item) -> None:
        self._items.append(item)

    def count(self) -> int:
        return len(self._items)

    def itemAt(self, index: int):
        if 0 <= index < len(self._items):
            return self._items[index]
        return None

    def takeAt(self, index: int):
        if 0 <= index < len(self._items):
            return self._items.pop(index)
        return None

    def expandingDirections(self) -> Qt.Orientation:
        return Qt.Orientation(0)

    def hasHeightForWidth(self) -> bool:
        return True

    def heightForWidth(self, width: int) -> int:
        return self._arrange(QRect(0, 0, width, 0), test_only=True)

    def sizeHint(self) -> QSize:
        return self.minimumSize()

    def minimumSize(self) -> QSize:
        size = QSize()
        for item in self._items:
            size = size.expandedTo(item.minimumSize())
        margins = self.contentsMargins()
        extra = QSize(
            margins.left() + margins.right(),
            margins.top() + margins.bottom(),
        )
        return size + extra

    def setGeometry(self, rect: QRect) -> None:
        super().setGeometry(rect)
        self._arrange(rect, test_only=False)

    def _arrange(self, rect: QRect, test_only: bool) -> int:
        margins = self.contentsMargins()
        area = rect.adjusted(
            margins.left(),
            margins.top(),
            -margins.right(),
            -margins.bottom(),
        )
        x = area.x()
        y = area.y()
        line_h = 0
        space = max(0, self.spacing())

        for item in self._items:
            hint = item.sizeHint()
            next_x = x + hint.width() + space
            if next_x - space > area.right() + 1 and line_h > 0:
                x = area.x()
                y += line_h + space
                next_x = x + hint.width() + space
                line_h = 0
            if not test_only:
                item.setGeometry(QRect(x, y, hint.width(), hint.height()))
            x = next_x
            line_h = max(line_h, hint.height())

        return y + line_h - rect.y() + margins.bottom()


class JobInspectorDrawer(QFrame):
    """Side drawer showing live details, segments, and controls for a job."""

    closed = Signal()
    retry_requested = Signal(int)
    toggle_requested = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("inspector")
        self.setFixedWidth(280)
        self.job_id = 0
        self._full_url = ""

        self.title = QLabel("Job details")
        self.title.setObjectName("title")
        self.title.setWordWrap(True)

        self.site_pill = QLabel("—")
        self.site_pill.setObjectName("pill")

        self.close_btn = QPushButton("×")
        self.close_btn.setObjectName("ghostBtn")
        self.close_btn.setFixedWidth(28)
        self.close_btn.setToolTip("Close inspector")
        self.close_btn.clicked.connect(self.closed)

        self.status = QLabel("Idle")
        self.status.setObjectName("meta")

        self.speed = QLabel("—")
        self.speed.setObjectName("pct")

        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setValue(0)

        self.segments_label = QLabel("Segments")
        self.segments_label.setObjectName("micro")
        self.segments_container = QWidget()
        self.segments_layout = QVBoxLayout(self.segments_container)
        self.segments_layout.setContentsMargins(0, 0, 0, 0)
        self.segments_layout.setSpacing(4)
        self._segment_bars: list[QProgressBar] = []

        url_label = QLabel("URL")
        url_label.setObjectName("micro")
        self.url = QLabel("")
        self.url.setObjectName("meta")
        self.url.setWordWrap(True)
        self.url.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)

        self.pacing = QLabel("")
        self.pacing.setObjectName("pill")
        self.pacing.hide()

        self.error = QLabel("")
        self.error.setWordWrap(True)
        self.error.setStyleSheet(f"color: {theme.DANGER};")
        self.error.hide()

        self.retry = QPushButton("Retry")
        self.retry.setObjectName("dangerBtn")
        self.retry.clicked.connect(self._emit_retry)

        self.toggle = QPushButton("Pause")
        self.toggle.setObjectName("accentBtn")
        self.toggle.clicked.connect(self._emit_toggle)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(10)

        top = QHBoxLayout()
        top.setSpacing(6)
        top.addWidget(self.title, 1)
        top.addWidget(self.close_btn, 0, Qt.AlignmentFlag.AlignTop)
        layout.addLayout(top)

        meta_row = QHBoxLayout()
        meta_row.setSpacing(8)
        meta_row.addWidget(self.site_pill)
        meta_row.addStretch(1)
        meta_row.addWidget(self.pacing)
        layout.addLayout(meta_row)

        state_row = QHBoxLayout()
        state_row.addWidget(self.status)
        state_row.addStretch(1)
        state_row.addWidget(self.speed)
        layout.addLayout(state_row)

        layout.addWidget(self.progress)
        layout.addWidget(self.segments_label)
        layout.addWidget(self.segments_container)
        layout.addWidget(url_label)
        layout.addWidget(self.url)
        layout.addWidget(self.error)
        layout.addStretch(1)

        actions = QHBoxLayout()
        actions.setSpacing(8)
        actions.addWidget(self.toggle, 1)
        actions.addWidget(self.retry, 1)
        layout.addLayout(actions)

        self.segments_label.hide()
        self.segments_container.hide()

    def _emit_retry(self) -> None:
        self.retry_requested.emit(self.job_id)

    def _emit_toggle(self) -> None:
        self.toggle_requested.emit(self.job_id)

    def _set_segments(self, segments: list) -> None:
        while self.segments_layout.count():
            item = self.segments_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.hide()
                widget.setParent(None)
                widget.deleteLater()
        self._segment_bars.clear()

        if not segments:
            self.segments_label.hide()
            self.segments_container.hide()
            return

        self.segments_label.setText(f"Segments ({len(segments)})")
        self.segments_label.show()
        self.segments_container.show()

        for entry in segments[:8]:
            if isinstance(entry, dict):
                value = int(entry.get("progress", 0))
            else:
                value = int(entry)
            bar = QProgressBar()
            bar.setRange(0, 100)
            bar.setValue(max(0, min(100, value)))
            bar.setFixedHeight(4)
            self.segments_layout.addWidget(bar)
            self._segment_bars.append(bar)

    def _elide_url(self, text: str) -> str:
        metrics = self.url.fontMetrics()
        max_w = max(120, self.width() - 32)
        return metrics.elidedText(text, Qt.TextElideMode.ElideMiddle, max_w)

    def set_job(self, info: dict | None) -> None:
        info = info or {}
        self.job_id = int(info.get("id", 0))
        self.title.setText(str(info.get("title", "Job details")))

        site = str(info.get("site", "") or "").strip()
        self.site_pill.setText(site or "Direct")

        status = str(info.get("status", "idle") or "idle")
        self.status.setText(status.capitalize())
        self.status.setStyleSheet(f"color: {theme.status_color(status)};")

        self.speed.setText(str(info.get("speed", "") or "—"))
        self.progress.setValue(max(0, min(100, int(info.get("progress", 0)))))

        raw_url = str(info.get("url", "") or "")
        self._full_url = raw_url
        self.url.setText(self._elide_url(raw_url) if raw_url else "—")
        self.url.setToolTip(raw_url)

        pacing = str(info.get("pacing", "") or "").strip()
        if pacing:
            self.pacing.setText(pacing)
            self.pacing.show()
        else:
            self.pacing.hide()

        err = str(info.get("error", "") or "").strip()
        if err:
            self.error.setText(err)
            self.error.show()
            self.retry.show()
        else:
            self.error.clear()
            self.error.hide()
            self.retry.setVisible(status == "failed")

        self.toggle.setText("Resume" if status == "paused" else "Pause")
        self._set_segments(list(info.get("segments") or []))


class CompactHudOverlay(QFrame):
    """In-app floating HUD overlay (never a top-level window; Hyprland safe)."""

    closed = Signal()
    pause_all_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("hudOverlay")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)

        self.label = QLabel("In-App Overlay · Hyprland safe")
        self.label.setObjectName("micro")

        self.speed = QLabel("0 B/s")
        self.speed.setObjectName("kpi")

        self.active = QLabel("0 active · 0 queued")
        self.active.setObjectName("meta")

        self.pause = QPushButton("Pause All")
        self.pause.setObjectName("accentBtn")
        self.pause.clicked.connect(self.pause_all_requested)

        self.close_btn = QPushButton("×")
        self.close_btn.setObjectName("ghostBtn")
        self.close_btn.setFixedWidth(28)
        self.close_btn.setToolTip("Close overlay")
        self.close_btn.clicked.connect(self.closed)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(16, 10, 12, 10)
        layout.setSpacing(14)

        info_col = QVBoxLayout()
        info_col.setContentsMargins(0, 0, 0, 0)
        info_col.setSpacing(2)
        info_col.addWidget(self.label)
        info_col.addWidget(self.active)

        layout.addLayout(info_col)
        layout.addWidget(self.speed)
        layout.addWidget(self.pause)
        layout.addWidget(self.close_btn)

    def update_stats(self, speed_text: str, active: int, queued: int) -> None:
        self.speed.setText(speed_text)
        self.active.setText(f"{active} active · {queued} queued")
        self.pause.setText("Resume All" if active == 0 and queued > 0 else "Pause All")
