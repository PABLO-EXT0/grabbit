"""Reusable custom widgets: the wrapping layout and the details drawer."""

from PySide6.QtCore import QRect, QSize, Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLayout,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
)

from . import theme
from .stage import FileMap


class FlowLayout(QLayout):
    """A wrapping Qt layout for rows of controls."""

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
        space = max(0, self.spacing())
        lines: list[list] = []
        x = area.x()
        for item in self._items:
            width = item.sizeHint().width()
            if not lines or (x + width > area.right() + 1 and x > area.x()):
                lines.append([])
                x = area.x()
            lines[-1].append(item)
            x += width + space

        y, line_h = area.y(), 0
        for number, line in enumerate(lines):
            if number:
                y += line_h + space
            line_h = max(item.sizeHint().height() for item in line)
            x = area.x()
            for item in line:
                hint = item.sizeHint()
                if not test_only:
                    top = y + (line_h - hint.height()) // 2
                    item.setGeometry(QRect(x, top, hint.width(), hint.height()))
                x += hint.width() + space

        return y + line_h - rect.y() + margins.bottom()


class JobInspectorDrawer(QFrame):
    """Side drawer showing live details, connections, and controls for a job."""

    closed = Signal()
    retry_requested = Signal(int)
    toggle_requested = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("inspector")
        self.setFixedWidth(320)
        self.job_id = 0
        self._full_url = ""

        self.title = QLabel("Details")
        self.title.setObjectName("section")
        self.title.setTextFormat(Qt.TextFormat.PlainText)
        self.title.setWordWrap(True)

        self.site_pill = QLabel("")
        self.site_pill.setObjectName("meta")

        self.close_btn = QPushButton("×")
        self.close_btn.setObjectName("square")
        self.close_btn.setAccessibleName("Close details")
        self.close_btn.setToolTip("Close (Ctrl+I)")
        self.close_btn.clicked.connect(self.closed)

        self.status = QLabel("Idle")
        self.status.setObjectName("strong")
        self.speed = QLabel("")
        self.speed.setObjectName("strong")

        self.percent = QLabel("0%")
        self.percent.setObjectName("title")
        self.progress = QProgressBar()
        self.progress.setRange(0, 100)

        self.segments_label = QLabel("")
        self.segments_label.setObjectName("meta")
        self.parts = FileMap()

        url_label = QLabel("Address")
        url_label.setObjectName("meta")
        self.url = QLabel("")
        self.url.setTextFormat(Qt.TextFormat.PlainText)
        self.url.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)

        self.pacing = QLabel("")
        self.pacing.setWordWrap(True)
        self.pacing.setStyleSheet(f"color: {theme.WARNING};")
        self.pacing.hide()

        self.error = QLabel("")
        self.error.setObjectName("error")
        self.error.setTextFormat(Qt.TextFormat.PlainText)
        self.error.setWordWrap(True)
        self.error.hide()

        self.retry = QPushButton("Try again")
        self.retry.clicked.connect(self._emit_retry)

        self.toggle = QPushButton("Pause")
        self.toggle.setObjectName("accentBtn")
        self.toggle.clicked.connect(self._emit_toggle)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(8)

        top = QHBoxLayout()
        top.setSpacing(8)
        top.addWidget(self.title, 1)
        top.addWidget(self.close_btn, 0, Qt.AlignmentFlag.AlignTop)
        layout.addLayout(top)
        layout.addWidget(self.site_pill)
        layout.addSpacing(8)
        layout.addWidget(self.percent)
        layout.addWidget(self.progress)

        state_row = QHBoxLayout()
        state_row.addWidget(self.status)
        state_row.addStretch(1)
        state_row.addWidget(self.speed)
        layout.addLayout(state_row)
        layout.addWidget(self.pacing)
        layout.addSpacing(10)
        layout.addWidget(self.segments_label)
        layout.addWidget(self.parts)
        layout.addSpacing(10)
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
        self.parts.hide()

    def _emit_retry(self) -> None:
        self.retry_requested.emit(self.job_id)

    def _emit_toggle(self) -> None:
        self.toggle_requested.emit(self.job_id)

    def _elide_url(self, text: str) -> str:
        metrics = self.url.fontMetrics()
        return metrics.elidedText(text, Qt.TextElideMode.ElideMiddle, self.width() - 40)

    def set_job(self, info: dict | None) -> None:
        info = info or {}
        self.job_id = int(info.get("id", 0))
        self.title.setText(str(info.get("title", "Nothing picked")))

        site = str(info.get("site", "") or "").strip()
        self.site_pill.setText(site)

        status = str(info.get("status", "idle") or "idle")
        self.status.setText(status.capitalize())
        self.status.setStyleSheet(f"color: {theme.status_color(status)};")

        self.speed.setText(str(info.get("speed", "") or ""))
        value = max(0, min(100, int(info.get("progress", 0))))
        self.progress.setValue(value)
        self.percent.setText(f"{value}%")

        raw_url = str(info.get("url", "") or "")
        self._full_url = raw_url
        self.url.setText(self._elide_url(raw_url) if raw_url else "")
        self.url.setToolTip(raw_url)

        pacing = str(info.get("pacing", "") or "").strip()
        self.pacing.setText(pacing)
        self.pacing.setVisible(bool(pacing))

        err = str(info.get("error", "") or "").strip()
        self.error.setText(err)
        self.error.setVisible(bool(err))
        self.retry.setVisible(bool(err) or status == "failed")

        self.toggle.setText("Resume" if status == "paused" else "Pause")
        self.toggle.setVisible(status in ("running", "queued", "paused"))

        marks = tuple(info.get("marks") or ())
        filled = tuple(info.get("filled") or ())
        self.parts.show_parts(filled, marks)
        self.segments_label.setText(f"{len(marks) + 1} connections" if marks else "")
        self.segments_label.setVisible(bool(marks))
        self.parts.setVisible(bool(marks))
