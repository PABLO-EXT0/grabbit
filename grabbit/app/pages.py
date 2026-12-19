"""The sidebar pages besides the download list: Scheduler, History and Settings."""

import asyncio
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

from grabbit.core.__main__ import human, printable, size_text
from grabbit.core.categories import EXTENSIONS, category
from grabbit.core.ratelimit import SpeedProfile
from grabbit.core.rules import SiteRule
from grabbit.core.schedule import ON_FINISH, ScheduleRule

from . import joblist, theme
from .dialogs import COMPRESS_LABELS, GeneralForm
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


class CompressPage(QWidget):
    """Compress finished videos later, one at a time, at low priority."""

    def __init__(self, service: AppService, parent=None):
        super().__init__(parent)
        self.service = service
        self.status: dict[int, str] = {}  # live text per job id, from the compress events
        self.jobs: list = []
        self._listener: asyncio.Task | None = None
        page, layout = _page(
            "Compress",
            "Shrink finished videos to H.265. Originals are kept unless the result is smaller.",
        )
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(page)
        self.hide_done = QCheckBox("Hide already compressed")
        self.hide_done.setChecked(True)
        self.select_all = QPushButton("Select all")
        self.select_none = QPushButton("Select none")
        self.preset = QComboBox()
        self.preset.setAccessibleName("Compression preset")
        for value, label in COMPRESS_LABELS.items():
            if value != "off":
                self.preset.addItem(label, value)
        default = service.manager.settings.compress
        self.preset.setCurrentIndex(
            max(0, self.preset.findData(default if default != "off" else "balanced"))
        )
        self.start = QPushButton("Compress selected")
        self.start.setDefault(True)
        self.stop = QPushButton("Stop")
        for button in (self.select_all, self.select_none, self.start, self.stop):
            button.setAutoDefault(False)
        row = QHBoxLayout()
        row.addWidget(self.hide_done)
        row.addWidget(self.select_all)
        row.addWidget(self.select_none)
        row.addStretch()
        row.addWidget(self.preset)
        row.addWidget(self.start)
        row.addWidget(self.stop)
        layout.addLayout(row)
        self.table = _table(("", "Name", "Size", "Status"))
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setColumnWidth(0, 32)
        self.table.setColumnWidth(1, 360)
        self.table.setColumnWidth(2, 100)
        layout.addWidget(self.table, 1)
        note = QLabel("Runs at low priority so you can keep using your PC.")
        note.setObjectName("meta")
        layout.addWidget(note)
        self.hide_done.toggled.connect(self.reload)
        self.select_all.clicked.connect(partial(self._check_all, True))
        self.select_none.clicked.connect(partial(self._check_all, False))
        self.start.clicked.connect(self.compress_selected)
        self.stop.clicked.connect(self.stop_all)

    def _candidates(self) -> list:
        found = []
        for job in (j for j in self.service.manager.list() if j.status == "done"):
            if not job.path or category(job.path.name) != "Video" or not job.path.is_file():
                continue
            if self.hide_done.isChecked() and job.compressed_from and job.id not in self.status:
                continue
            found.append(job)
        return found

    def _status_text(self, job) -> str:
        if job.id in self.status:
            return self.status[job.id]
        if job.compressed_from:
            now = job.path.stat().st_size if job.path and job.path.is_file() else job.size
            return f"Compressed {human(job.compressed_from)} -> {human(now)}"
        return "Not compressed"

    def reload(self, *_) -> None:
        checked = set(self.checked_ids())
        self.jobs = self._candidates()
        self.table.setRowCount(len(self.jobs))
        for row, job in enumerate(self.jobs):
            box = QTableWidgetItem()
            box.setFlags(Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled)
            box.setCheckState(
                Qt.CheckState.Checked if job.id in checked else Qt.CheckState.Unchecked
            )
            self.table.setItem(row, 0, box)
            size = job.path.stat().st_size if job.path and job.path.is_file() else job.size
            for column, text in (
                (1, joblist.name(job)),
                (2, human(size)),
                (3, self._status_text(job)),
            ):
                self.table.setItem(row, column, QTableWidgetItem(printable(text)))

    def checked_ids(self) -> list[int]:
        return [
            self.jobs[row].id
            for row in range(min(self.table.rowCount(), len(self.jobs)))
            if (item := self.table.item(row, 0)) and item.checkState() == Qt.CheckState.Checked
        ]

    def _check_all(self, on: bool) -> None:
        state = Qt.CheckState.Checked if on else Qt.CheckState.Unchecked
        for row in range(self.table.rowCount()):
            self.table.item(row, 0).setCheckState(state)

    def compress_selected(self) -> None:
        ids = self.checked_ids()
        if not ids:
            return
        queue = self.service.manager.subscribe_compress()
        accepted = self.service.manager.compress_later(ids, self.preset.currentData())
        if not accepted:
            self.service.manager.unsubscribe_compress(queue)
            return
        for job_id in accepted:
            self.status[job_id] = "Queued"
        self.reload()
        if self._listener is None or self._listener.done():
            self._listener = asyncio.ensure_future(self._listen(queue))
        else:
            self.service.manager.unsubscribe_compress(queue)

    def stop_all(self) -> None:
        asyncio.ensure_future(self.service.manager.cancel_compress())

    async def _listen(self, queue) -> None:
        manager = self.service.manager
        try:
            while True:
                self.apply(await queue.get())
                if queue.empty() and not manager.compressing:
                    break
        finally:
            manager.unsubscribe_compress(queue)

    def apply(self, event) -> None:
        text = {
            "queued": "Queued",
            "compressing": f"Compressing {event.pct}%",
            "compressed": f"Compressed {human(event.before)} -> {human(event.after)}",
            "skipped": f"Skipped: {event.reason}",
            "failed": f"Failed: {event.reason}",
            "cancelled": "Stopped",
        }[event.state]
        if event.state in ("compressed", "cancelled"):
            self.status.pop(event.job_id, None)  # the table now reads it from the database
            self.reload()
            return
        self.status[event.job_id] = text
        for row, job in enumerate(self.jobs):
            if job.id == event.job_id and (item := self.table.item(row, 3)):
                item.setText(printable(self.status.get(job.id, "Not compressed")))

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self.reload()

    def closeEvent(self, event) -> None:
        if self._listener:
            self._listener.cancel()
        super().closeEvent(event)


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
