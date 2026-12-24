"""Schedule: the week as lit hours, one row for each time, and what happens at the end."""

from __future__ import annotations

import re
from dataclasses import replace

from PySide6.QtCore import QRect, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter
from PySide6.QtWidgets import QComboBox, QFrame, QHBoxLayout, QLineEdit, QVBoxLayout, QWidget

from grabbit.core.__main__ import printable
from grabbit.core.schedule import ON_FINISH, ScheduleRule

from . import theme
from .pageui import Page, Switch, button, label, margin_for, no_wheel
from .service import AppService
from .widgets import FlowLayout

DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
FINISH_LABELS = {
    "none": "Do nothing",
    "notify": "Show a notification",
    "open_folder": "Open the download folder",
    "shutdown": "Shut down the computer (asks first)",
}
_TIME = re.compile(r"([01]\d|2[0-3]):([0-5]\d)")


def _hours(rule: ScheduleRule) -> list[tuple[int, float, float]]:
    """(day, from, until) in hours for every lit stretch; nothing for a time that is not one."""
    start = _TIME.fullmatch(rule.start)
    end = _TIME.fullmatch(rule.end) if rule.end else None
    if not start or (rule.end and not end):
        return []
    a = int(start[1]) + int(start[2]) / 60
    b = int(end[1]) + int(end[2]) / 60 if end else 24.0
    found = []
    for day in rule.days:
        if a < b:
            found.append((day, a, b))
        else:  # overnight: into the next day
            found += [(day, a, 24.0), ((day + 1) % 7, 0.0, b)]
    return found


class _Week(QWidget):
    """Seven rows of 24 hours; downloads run where it is inked."""

    ROW, GAP, LEFT = 28, 4, 56

    def __init__(self):
        super().__init__()
        self.rules: list[ScheduleRule] = []
        self.setFixedHeight(7 * (self.ROW + self.GAP) + 24)
        self.setAccessibleName("The week: the lit hours are when downloads run")

    def show_rules(self, rules: list[ScheduleRule]) -> None:
        if rules != self.rules:
            self.rules = rules
            self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        def stretch(left: float, top: int, width: float, color: QColor) -> None:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(color)
            round_ = min(self.ROW, width) / 2
            painter.drawRoundedRect(QRectF(left, top, width, self.ROW), round_, round_)

        font = QFont(theme.SANS)
        font.setPixelSize(14)
        font.setBold(True)
        painter.setFont(font)
        wide = self.width() - self.LEFT
        on = [rule for rule in self.rules if rule.enabled]
        for day, name in enumerate(DAYS):
            top = day * (self.ROW + self.GAP)
            painter.setPen(QColor(theme.TEXT))
            painter.drawText(
                QRect(0, top, self.LEFT, self.ROW), Qt.AlignmentFlag.AlignVCenter, name
            )
            stretch(self.LEFT, top, wide, QColor(theme.SURFACE))
        # Switched-off times stay faintly visible, so they can be told apart from nothing.
        for rules, color in (
            ([r for r in self.rules if not r.enabled], QColor(theme.current().border)),
            (on, QColor(theme.ACCENT)),
        ):
            for rule in rules:
                for day, a, b in _hours(rule):
                    top = day * (self.ROW + self.GAP)
                    stretch(self.LEFT + a / 24 * wide, top, max(4, (b - a) / 24 * wide), color)
        font.setBold(False)
        font.setPixelSize(13)
        painter.setFont(font)
        painter.setPen(QColor(theme.MUTED))
        foot = 7 * (self.ROW + self.GAP) + 16
        metrics = painter.fontMetrics()
        for hour in (0, 6, 12, 18, 24):
            text = f"{hour}:00"
            x = self.LEFT + round(hour / 24 * wide)
            x -= metrics.horizontalAdvance(text) * hour // 24
            painter.drawText(x, foot, text)


class RuleRow(QFrame):
    """One time window: on or off, its days, from and until."""

    changed = Signal()

    def __init__(self, rule: ScheduleRule):
        super().__init__()
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 4, 0, 4)
        body = QWidget()
        flow = FlowLayout(body, spacing=14)
        layout.addWidget(body)
        self.on = Switch("Use this time")
        self.on.setChecked(rule.enabled)
        flow.addWidget(self.on)
        days = QFrame()
        days.setObjectName("segmented")
        row = QHBoxLayout(days)
        row.setContentsMargins(3, 3, 3, 3)
        row.setSpacing(2)
        self.days = []
        for day, name in enumerate(DAYS):
            chip = button(name, "chip")
            chip.setProperty("tight", True)
            chip.setCheckable(True)
            chip.setChecked(day in rule.days)
            chip.toggled.connect(self.changed)
            row.addWidget(chip)
            self.days.append(chip)
        flow.addWidget(days)
        times = QWidget()
        span = QHBoxLayout(times)
        span.setContentsMargins(0, 2, 0, 2)
        span.setSpacing(8)
        self.start = QLineEdit(rule.start)
        self.end = QLineEdit(rule.end or "")
        for edit, name, hint in ((self.start, "From", "HH:MM"), (self.end, "Until", "midnight")):
            edit.setPlaceholderText(hint)
            edit.setAccessibleName(name)
            edit.setFixedWidth(96)
            edit.textChanged.connect(self.changed)
        span.addWidget(self.start)
        span.addWidget(label("to", "meta"))
        span.addWidget(self.end)
        flow.addWidget(times)
        self.remove = button("Remove", "ghostBtn")
        flow.addWidget(self.remove)
        self.on.toggled.connect(self.changed)

    def rule(self) -> ScheduleRule:
        return ScheduleRule(
            self.start.text().strip(),
            self.end.text().strip() or None,
            tuple(day for day, chip in enumerate(self.days) if chip.isChecked()),
            self.on.isChecked(),
        )


class SchedulerPage(Page):
    """Time windows when downloads may run, and what happens when the queue empties."""

    def __init__(self, service: AppService, parent=None):
        super().__init__("Schedule", parent)
        self.service = service
        self.rows: list[RuleRow] = []

        self.week = _Week()
        self.head.addWidget(self.week)
        self.list = QVBoxLayout()
        self.list.setSpacing(4)
        self.head.addLayout(self.list)
        self.add_button = button("Add a time")
        self.head.addWidget(self.add_button, 0, Qt.AlignmentFlag.AlignLeft)

        finish = QHBoxLayout()
        finish.setSpacing(20)
        caption = label("When everything is done", "strong")
        self.finish = QComboBox()
        self.finish.setAccessibleName("When the queue finishes")
        for action in ON_FINISH:
            self.finish.addItem(FINISH_LABELS[action], action)
        self.finish.setMinimumWidth(300)
        finish.addWidget(caption)
        finish.addWidget(self.finish)
        finish.addStretch(1)
        finish.setContentsMargins(0, 22, 0, 8)
        self.head.addLayout(finish)

        save = QHBoxLayout()
        self.message = label("", "meta", wrap=True)
        self.save_button = button("Save schedule", "accentBtn")
        self.save_button.setDefault(True)
        save.setSpacing(16)
        save.addWidget(self.save_button)
        save.addWidget(self.message, 1)
        self.head.addLayout(save)
        self.body.addStretch(1)

        self.add_button.clicked.connect(self.add_row)
        self.save_button.clicked.connect(self.save)
        no_wheel(self)
        self.load()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        side = margin_for(event.size().width())
        self.head.setContentsMargins(side, 14, side, 24)

    def load(self) -> None:
        for row in list(self.rows):
            self.remove_row(row)
        settings = self.service.manager.settings
        for rule in settings.schedule:
            self.add_row(rule)
        self.finish.setCurrentIndex(max(0, self.finish.findData(settings.on_queue_finish)))
        self.message.clear()
        self._changed()

    def add_row(self, rule: ScheduleRule | bool = False) -> RuleRow:  # clicked(bool) passes False
        rule = rule if isinstance(rule, ScheduleRule) else ScheduleRule("22:00", "07:00")
        row = RuleRow(rule)
        row.changed.connect(self._changed)
        row.remove.clicked.connect(lambda: self.remove_row(row))
        self.rows.append(row)
        self.list.addWidget(row)
        self._changed()
        return row

    def remove_row(self, row: RuleRow) -> None:
        self.rows.remove(row)
        row.hide()
        row.setParent(None)
        row.deleteLater()
        self._changed()

    def rules(self) -> list[ScheduleRule]:
        return [row.rule() for row in self.rows]

    def _changed(self, *_) -> None:
        rules = self.rules()
        self.week.show_rules(rules)
        self.summary.setText(
            "Downloads only run in the lit hours"
            if any(rule.enabled for rule in rules)
            else "Nothing is switched on, so downloads run at any time"
        )
        self.message.setText("")

    def save(self) -> bool:
        manager = self.service.manager
        settings = replace(manager.settings, schedule=self.rules())
        settings.on_queue_finish = self.finish.currentData()
        try:
            manager.save_settings(settings)
        except ValueError as error:
            self.message.setText(printable(str(error)))
            theme.set_tone(self.message, "danger")
            return False
        theme.set_tone(self.message)
        self.message.setText("Saved.")
        return True
