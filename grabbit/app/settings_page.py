"""Settings: one centred column of groups, then speed profiles and site rules."""

from __future__ import annotations

from dataclasses import replace
from functools import partial

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDoubleSpinBox,
    QHBoxLayout,
    QHeaderView,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from grabbit.core.__main__ import printable
from grabbit.core.categories import EXTENSIONS
from grabbit.core.ratelimit import SpeedProfile
from grabbit.core.rules import SiteRule

from . import theme
from .dialogs import GeneralForm
from .pageui import Page, button, label, margin_for, no_wheel
from .service import AppService
from .widgets import FlowLayout

MIB = 1024 * 1024
COLUMN = 940


class _Editor(QWidget):
    """Base of the editors: a table that grows with its rows, Add/Remove/Save, and errors."""

    ADD = "Add"

    def __init__(self, service: AppService, headings: tuple[str, ...], parent=None):
        super().__init__(parent)
        self.service = service
        self.table = QTableWidget(0, len(headings))
        self.table.setHorizontalHeaderLabels(headings)
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(theme.ROW_HEIGHT + 6)
        self.table.setShowGrid(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.add_button = button(self.ADD)
        self.remove_button = button("Remove", "ghostBtn")
        self.save_button = button("Save")
        self.message = label("", "meta", wrap=True)
        buttons = QWidget()
        row = FlowLayout(buttons, spacing=8)
        for made in (self.add_button, self.remove_button, self.save_button):
            row.addWidget(made)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        layout.addWidget(self.table)
        layout.addWidget(buttons)
        layout.addWidget(self.message)
        self.add_button.clicked.connect(self.add_row)
        self.remove_button.clicked.connect(self.remove_rows)
        self.save_button.clicked.connect(self.save)
        self.table.model().rowsInserted.connect(self._fit)
        self.table.model().rowsRemoved.connect(self._fit)
        self._fit()

    def _fit(self, *_) -> None:
        """As high as the rows: the page scrolls, not the table."""
        rows = self.table.rowCount() * self.table.verticalHeader().defaultSectionSize()
        self.table.setFixedHeight(rows + self.table.horizontalHeader().sizeHint().height() + 14)

    def add_row(self) -> None:
        raise NotImplementedError

    def remove_rows(self) -> None:
        for row in sorted({i.row() for i in self.table.selectedIndexes()}, reverse=True):
            self.table.removeRow(row)

    def save(self) -> bool:
        manager = self.service.manager
        try:
            manager.save_settings(self.collect(manager.settings))
        except ValueError as error:
            self.message.setText(printable(str(error)))
            theme.set_tone(self.message, "danger")
            return False
        theme.set_tone(self.message)
        self.message.setText("Saved.")
        return True

    def collect(self, settings):
        raise NotImplementedError

    def load(self) -> None:
        raise NotImplementedError


class _ProfileEditor(_Editor):
    ADD = "Add a speed profile"

    def __init__(self, service: AppService, parent=None):
        super().__init__(service, ("Name", "Limit in MiB/s, 0 for none"), parent)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.table.setColumnWidth(1, 240)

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
        no_wheel(self.table)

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
    ADD = "Add a site rule"

    def __init__(self, service: AppService, parent=None):
        super().__init__(
            service,
            ("Site, like *.example.com", "Type", "Folder", "Speed", "Connections", "At once"),
            parent,
        )
        for column, width in enumerate((220, 130, 160, 140, 110, 100)):
            self.table.setColumnWidth(column, width)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.table.horizontalHeader().setStretchLastSection(False)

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
        max_concurrent = QSpinBox()
        max_concurrent.setRange(0, 10)
        max_concurrent.setSpecialValueText("Auto")
        max_concurrent.setValue(getattr(rule, "max_concurrent", None) or 0)
        self.table.setCellWidget(row, 5, max_concurrent)
        no_wheel(self.table)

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
                    max_concurrent=self.table.cellWidget(row, 5).value() or None,
                )
            )
        return replace(settings, site_rules=rules)


class SettingsPage(Page):
    def __init__(self, service: AppService, parent=None):
        super().__init__("Settings", parent)
        self.service = service
        self.general = GeneralForm(service)
        self.general.layout().setContentsMargins(0, 0, 0, 0)
        self.default_site_jobs = self.general.default_site_jobs
        self.profiles = _ProfileEditor(service)
        self.rules = _RuleEditor(service)

        column = QWidget()
        column.setMaximumWidth(COLUMN)
        box = QVBoxLayout(column)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(10)
        box.addWidget(self.general)
        for title, hint, editor in (
            ("Speed profiles", "Named speed limits to switch between.", self.profiles),
            (
                "Site rules",
                "The first rule that matches a new download decides its folder, speed,"
                " connections and how many run at once.",
                self.rules,
            ),
        ):
            heading = label(title, "section")
            heading.setAlignment(Qt.AlignmentFlag.AlignCenter)
            heading.setContentsMargins(0, 28, 0, 0)
            note = label(hint, "meta", wrap=True)
            note.setAlignment(Qt.AlignmentFlag.AlignCenter)
            box.addWidget(heading)
            box.addWidget(note)
            box.addWidget(editor)
        self.centre = QHBoxLayout()
        self.centre.setContentsMargins(theme.MARGIN, 0, theme.MARGIN, 24)
        self.centre.addStretch(1)
        self.centre.addWidget(column, 1000)
        self.centre.addStretch(1)
        self.body.addLayout(self.centre)
        self.body.addStretch(1)

        # The save button stays in view while the column scrolls.
        foot = QWidget()
        row = QHBoxLayout(foot)
        row.setContentsMargins(theme.MARGIN, 8, theme.MARGIN, 14)
        row.setSpacing(16)
        self.message = label("", "meta")
        self.check_updates = button("Check for updates")
        self.check_updates.hide()  # shown once there is an updater to ask
        self.save_general = button("Save settings", "accentBtn")
        self.save_general.setDefault(True)
        row.addStretch(1)
        row.addWidget(self.message)
        row.addWidget(self.check_updates)
        row.addWidget(self.save_general)
        row.addStretch(1)
        self.layout().addWidget(foot)

        self.save_general.clicked.connect(self._save_general)
        self.profiles.save_button.clicked.connect(self.rules.load)  # profile names feed its menus
        no_wheel(self)

    def add_update_action(self, action: QAction) -> None:
        self.check_updates.clicked.connect(action.trigger)
        self.check_updates.show()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        side = margin_for(event.size().width())
        self.centre.setContentsMargins(side, 0, side, 24)

    def _save_general(self) -> None:
        self.general.apply()
        self.message.setText("Saved.")

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self.message.clear()
        if not event.spontaneous():
            self.general.load_theme()
        self.default_site_jobs.setValue(int(self.service.default_site_jobs or 0))
        self.profiles.load()
        self.rules.load()
