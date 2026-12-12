"""The sidebar pages besides the download list: Scheduler, History and Settings."""

import os
from dataclasses import replace
from functools import partial

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from grabbit.core.__main__ import printable, size_text
from grabbit.core.categories import EXTENSIONS
from grabbit.core.ratelimit import SpeedProfile
from grabbit.core.rules import SiteRule
from grabbit.core.schedule import ON_FINISH, ScheduleRule

from . import joblist, theme
from .dialogs import GeneralForm
from .service import AppService

DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
FINISH_LABELS = {
    "none": "Do nothing",
    "notify": "Show a notification",
    "open_folder": "Open the download folder",
    "shutdown": "Shut down the computer (asks first)",
}
MIB = 1024 * 1024
PAGE = 50


def _table(headings: tuple[str, ...]) -> QTableWidget:
    table = QTableWidget(0, len(headings))
    table.setHorizontalHeaderLabels(headings)
    table.verticalHeader().hide()
    table.verticalHeader().setDefaultSectionSize(theme.ROW_HEIGHT + 4)
    table.setShowGrid(False)
    table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    table.horizontalHeader().setStretchLastSection(True)
    return table


def _page(title: str, subtitle: str = "") -> tuple[QWidget, QVBoxLayout]:
    page = QWidget()
    layout = QVBoxLayout(page)
    layout.setContentsMargins(24, 16, 24, 16)
    heading = QLabel(title)
    heading.setObjectName("title")
    layout.addWidget(heading)
    if subtitle:
        sub = QLabel(subtitle)
        sub.setObjectName("meta")
        sub.setWordWrap(True)
        layout.addWidget(sub)
    return page, layout


class _Editor(QWidget):
    """Base of the editors: a table, Add/Remove/Save buttons and a line for what went wrong."""

    def __init__(self, service: AppService, headings: tuple[str, ...], parent=None):
        super().__init__(parent)
        self.service = service
        self.table = _table(headings)
        self.add_button = QPushButton("Add")
        self.remove_button = QPushButton("Remove")
        self.save_button = QPushButton("Save")
        self.save_button.setDefault(True)
        for button in (self.add_button, self.remove_button, self.save_button):
            button.setAutoDefault(False)
        self.message = QLabel()
        self.message.setObjectName("meta")
        self.message.setTextFormat(Qt.TextFormat.PlainText)
        self.message.setWordWrap(True)
        row = QHBoxLayout()
        row.addWidget(self.add_button)
        row.addWidget(self.remove_button)
        row.addStretch()
        row.addWidget(self.save_button)
        self.layout_ = QVBoxLayout(self)
        self.layout_.setContentsMargins(0, 0, 0, 0)
        self.layout_.addWidget(self.table)
        self.layout_.addWidget(self.message)
        self.layout_.addLayout(row)
        self.add_button.clicked.connect(self.add_row)
        self.remove_button.clicked.connect(self.remove_rows)
        self.save_button.clicked.connect(self.save)

    def add_row(self) -> None:
        raise NotImplementedError

    def remove_rows(self) -> None:
        for row in sorted({i.row() for i in self.table.selectedIndexes()}, reverse=True):
            self.table.removeRow(row)

    def save(self) -> bool:
        manager = self.service.manager
        settings = manager.settings
        try:
            manager.save_settings(self.collect(settings))
        except ValueError as error:
            self.message.setText(printable(str(error)))
            return False
        self.message.setText("Saved.")
        return True

    def collect(self, settings):
        raise NotImplementedError

    def load(self) -> None:
        raise NotImplementedError


class SchedulerPage(QWidget):
    """Time windows when downloads may run, and what happens when the queue empties."""

    def __init__(self, service: AppService, parent=None):
        super().__init__(parent)
        self.service = service
        page, layout = _page(
            "Scheduler",
            "Downloads run only inside these windows. With no enabled rule they always run.",
        )
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(page)
        self.editor = _ScheduleEditor(service)
        layout.addWidget(self.editor, 1)
        self.finish = QComboBox()
        self.finish.setAccessibleName("When the queue finishes")
        for action in ON_FINISH:
            self.finish.addItem(FINISH_LABELS[action], action)
        form = QFormLayout()
        form.addRow("When the queue &finishes", self.finish)
        layout.addLayout(form)
        self.editor.save_button.clicked.disconnect()
        self.editor.save_button.clicked.connect(self.save)
        self.table = self.editor.table
        self.load()

    def load(self) -> None:
        self.editor.load()
        settings = self.service.manager.settings
        self.finish.setCurrentIndex(max(0, self.finish.findData(settings.on_queue_finish)))

    def save(self) -> bool:
        manager = self.service.manager
        settings = self.editor.collect(manager.settings)
        settings.on_queue_finish = self.finish.currentData()
        try:
            manager.save_settings(settings)
        except ValueError as error:
            self.editor.message.setText(printable(str(error)))
            return False
        self.editor.message.setText("Saved.")
        return True


class _ScheduleEditor(_Editor):
    START, END, FIRST_DAY = 1, 2, 3

    def __init__(self, service: AppService, parent=None):
        super().__init__(service, ("On", "From", "Until", *DAYS), parent)
        self.table.horizontalHeader().setStretchLastSection(False)

    def load(self) -> None:
        self.table.setRowCount(0)
        for rule in self.service.manager.settings.schedule:
            self.add_row(rule)
        self.message.clear()

    def add_row(self, rule: ScheduleRule | bool = False) -> None:  # clicked(bool) passes False
        rule = rule if isinstance(rule, ScheduleRule) else ScheduleRule("22:00", "07:00")
        row = self.table.rowCount()
        self.table.insertRow(row)
        on = QCheckBox()
        on.setChecked(rule.enabled)
        on.setAccessibleName("Enabled")
        self.table.setCellWidget(row, 0, on)
        for column, value, hint in ((1, rule.start, "HH:MM"), (2, rule.end or "", "midnight")):
            edit = QLineEdit(value)
            edit.setPlaceholderText(hint)
            edit.setMaximumWidth(80)
            edit.setAccessibleName("From" if column == 1 else "Until")
            self.table.setCellWidget(row, column, edit)
        for day in range(7):
            box = QCheckBox()
            box.setChecked(day in rule.days)
            box.setAccessibleName(DAYS[day])
            self.table.setCellWidget(row, self.FIRST_DAY + day, box)

    def rules(self) -> list[ScheduleRule]:
        found = []
        for row in range(self.table.rowCount()):
            cell = self.table.cellWidget
            days = tuple(d for d in range(7) if cell(row, self.FIRST_DAY + d).isChecked())
            found.append(
                ScheduleRule(
                    cell(row, 1).text().strip(),
                    cell(row, 2).text().strip() or None,
                    days,
                    cell(row, 0).isChecked(),
                )
            )
        return found

    def collect(self, settings):
        return replace(settings, schedule=self.rules())


class HistoryPage(QWidget):
    """Finished and failed downloads, searchable."""

    def __init__(self, service: AppService, parent=None):
        super().__init__(parent)
        self.service = service
        self.offset = 0
        self.total = 0
        page, layout = _page("History")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(page)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search address, file or title")
        self.search.setClearButtonEnabled(True)
        self.search.setAccessibleName("Search history")
        self.category = QComboBox()
        self.category.setAccessibleName("Category")
        self.category.addItem("All types", "")
        for name in EXTENSIONS:
            self.category.addItem(name, name)
        self.category.addItem("Other", "Other")
        self.status = QComboBox()
        self.status.setAccessibleName("Result")
        for label, value in (("Done and failed", ""), ("Done", "done"), ("Failed", "failed")):
            self.status.addItem(label, value)
        row = QHBoxLayout()
        for widget in (self.search, self.category, self.status):
            row.addWidget(widget)
        layout.addLayout(row)
        self.table = _table(("Name", "Site", "Size", "Result", "Added"))
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setColumnWidth(0, 300)
        self.table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        layout.addWidget(self.table, 1)
        self.prev = QPushButton("Previous")
        self.next = QPushButton("Next")
        self.count = QLabel()
        self.count.setObjectName("meta")
        pager = QHBoxLayout()
        pager.addWidget(self.count)
        pager.addStretch()
        pager.addWidget(self.prev)
        pager.addWidget(self.next)
        layout.addLayout(pager)
        self.jobs: list = []
        self.search.textChanged.connect(self._filtered)
        self.category.currentIndexChanged.connect(self._filtered)
        self.status.currentIndexChanged.connect(self._filtered)
        self.prev.clicked.connect(self._previous)
        self.next.clicked.connect(self._next)
        self.table.cellDoubleClicked.connect(self._open)

    def _filtered(self, *_) -> None:
        self.offset = 0
        self.reload()

    def _previous(self) -> None:
        self.offset = max(0, self.offset - PAGE)
        self.reload()

    def _next(self) -> None:
        self.offset += PAGE
        self.reload()

    def reload(self) -> None:
        page = self.service.manager.search_history(
            self.search.text().strip(),
            category=self.category.currentData(),
            status=self.status.currentData(),
            limit=PAGE,
            offset=self.offset,
        )
        self.jobs, self.total = page.items, page.total
        self.table.setRowCount(len(page.items))
        for row, job in enumerate(page.items):
            cells = (
                joblist.name(job),
                joblist.site_of(job),
                size_text(job),
                job.status if not job.error else f"{job.status}: {job.error}",
                joblist.added_text(job.created_at),
            )
            for column, text in enumerate(cells):
                item = QTableWidgetItem(printable(text))
                if column == 3:
                    from PySide6.QtGui import QColor

                    item.setForeground(QColor(theme.status_color(job.status)))
                self.table.setItem(row, column, item)
        end = self.offset + len(page.items)
        self.count.setText(f"{self.offset + 1 if page.items else 0}-{end} of {self.total}")
        self.prev.setEnabled(self.offset > 0)
        self.next.setEnabled(end < self.total)

    def _open(self, row: int, _column: int) -> None:
        job = self.jobs[row]
        if job.status == "done" and job.path and os.path.isfile(job.path):
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(job.path)))

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self.reload()


class _ProfileEditor(_Editor):
    def __init__(self, service: AppService, parent=None):
        super().__init__(service, ("Name", "Limit (MiB/s, 0 = unlimited)"), parent)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)

    def load(self) -> None:
        self.table.setRowCount(0)
        for profile in self.service.manager.settings.profiles:
            self.add_row(profile)
        self.message.clear()

    def add_row(self, profile: SpeedProfile | bool = False) -> None:
        profile = profile if isinstance(profile, SpeedProfile) else SpeedProfile("New profile", MIB)
        row = self.table.rowCount()
        self.table.insertRow(row)
        self.table.setItem(row, 0, QTableWidgetItem(profile.name))
        spin = QDoubleSpinBox()
        spin.setRange(0, 100000)
        spin.setDecimals(2)
        spin.setValue(profile.limit / MIB)
        self.table.setCellWidget(row, 1, spin)

    def collect(self, settings):
        profiles = [
            SpeedProfile(
                self.table.item(row, 0).text().strip(),
                int(self.table.cellWidget(row, 1).value() * MIB),
            )
            for row in range(self.table.rowCount())
        ]
        return replace(settings, profiles=profiles)


class _RuleEditor(_Editor):
    def __init__(self, service: AppService, parent=None):
        super().__init__(
            service,
            ("Site (e.g. *.example.com)", "Type", "Folder", "Speed profile", "Connections"),
            parent,
        )
        self.table.setColumnWidth(0, 200)
        self.table.setColumnWidth(2, 220)

    def load(self) -> None:
        self.table.setRowCount(0)
        for rule in self.service.manager.settings.site_rules:
            self.add_row(rule)
        self.message.clear()

    def add_row(self, rule: SiteRule | bool = False) -> None:
        rule = rule if isinstance(rule, SiteRule) else SiteRule()
        row = self.table.rowCount()
        self.table.insertRow(row)
        self.table.setItem(row, 0, QTableWidgetItem(rule.host or ""))
        kind = QComboBox()
        kind.addItem("Any", "")
        for name in (*EXTENSIONS, "Other"):
            kind.addItem(name, name)
        kind.setCurrentIndex(max(0, kind.findData(rule.category or "")))
        self.table.setCellWidget(row, 1, kind)
        self.table.setItem(row, 2, QTableWidgetItem(rule.folder or ""))
        profile = QComboBox()
        profile.addItem("Current", "")
        for p in self.service.manager.settings.profiles:
            profile.addItem(p.name, p.name)
        profile.setCurrentIndex(max(0, profile.findData(rule.profile or "")))
        self.table.setCellWidget(row, 3, profile)
        spin = QSpinBox()
        spin.setRange(0, 32)
        spin.setSpecialValueText("Default")
        spin.setValue(rule.max_segments or 0)
        self.table.setCellWidget(row, 4, spin)

    def _text(self, row: int, column: int) -> str | None:
        return self.table.item(row, column).text().strip() or None

    def collect(self, settings):
        rules = []
        for row in range(self.table.rowCount()):
            text = partial(self._text, row)
            rules.append(
                SiteRule(
                    host=text(0),
                    category=self.table.cellWidget(row, 1).currentData() or None,
                    folder=text(2),
                    profile=self.table.cellWidget(row, 3).currentData() or None,
                    max_segments=self.table.cellWidget(row, 4).value() or None,
                )
            )
        return replace(settings, site_rules=rules)


class SettingsPage(QWidget):
    def __init__(self, service: AppService, parent=None):
        super().__init__(parent)
        self.service = service
        page, layout = _page("Settings")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(page)
        self.tabs = QTabWidget()
        layout.addWidget(self.tabs, 1)
        self.general = GeneralForm(service)
        self.save_general = QPushButton("Save")
        self.save_general.setDefault(True)
        self.save_general.clicked.connect(self.general.apply)
        general = QWidget()
        box = QVBoxLayout(general)
        box.addWidget(self.general)
        box.addWidget(self.save_general, alignment=Qt.AlignmentFlag.AlignRight)
        box.addStretch()
        self.profiles = _ProfileEditor(service)
        self.rules = _RuleEditor(service)
        rules_tab = QWidget()
        rules_box = QVBoxLayout(rules_tab)
        hint = QLabel(
            "The first rule that matches a new download decides its folder, speed and connections."
        )
        hint.setObjectName("meta")
        hint.setWordWrap(True)
        rules_box.addWidget(hint)
        rules_box.addWidget(self.rules)
        self.tabs.addTab(general, "General")
        self.tabs.addTab(self.profiles, "Speed profiles")
        self.tabs.addTab(rules_tab, "Site rules")
        self.profiles.save_button.clicked.connect(self.rules.load)  # profile names feed its menus

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self.profiles.load()
        self.rules.load()
