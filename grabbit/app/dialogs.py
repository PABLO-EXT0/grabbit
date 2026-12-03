"""The "Add URL" and settings dialogs."""

import sqlite3

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
)

from grabbit import __version__
from grabbit.core.api import MAX_SEGMENTS

from .service import AppService


def _spin(value: int, maximum: int) -> QSpinBox:
    spin = QSpinBox()
    spin.setRange(1, maximum)
    spin.setValue(value)
    return spin


class _Form(QDialog):
    def __init__(self, title: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setMinimumWidth(480)
        self.form = QFormLayout(self)
        Button = QDialogButtonBox.StandardButton
        self.buttons = QDialogButtonBox(Button.Ok | Button.Cancel)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)

    def folder_row(self, label: str, folder: str) -> QLineEdit:
        edit = QLineEdit(folder)
        browse = QPushButton("Browse…")
        browse.setAutoDefault(False)
        self._folder = edit  # one folder row per dialog
        browse.clicked.connect(self._browse)  # no lambda: see MainWindow
        row = QHBoxLayout()
        row.addWidget(edit)
        row.addWidget(browse)
        caption = QLabel(label)
        caption.setBuddy(edit)
        self.form.addRow(caption, row)
        return edit

    def _browse(self) -> None:
        # open(), not exec(): a nested event loop does not mix with asyncio.
        chooser = QFileDialog(self, "Choose a folder", self._folder.text())
        chooser.setFileMode(QFileDialog.FileMode.Directory)
        chooser.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        chooser.fileSelected.connect(self._folder.setText)
        chooser.open()


class AddDialog(_Form):
    def __init__(self, service: AppService, parent=None):
        super().__init__("Add download", parent)
        self.service = service
        self.url = QLineEdit()
        self.url.setPlaceholderText("https://…")
        self.headers = QPlainTextEdit()
        self.headers.setPlaceholderText("Optional, one per line: Name: value")
        self.headers.setTabChangesFocus(True)
        self.headers.setFixedHeight(80)
        self.form.addRow("&URL", self.url)
        self.form.addRow("&Headers", self.headers)
        self.folder = self.folder_row("&Save to", str(service.settings.folder))
        self.filename = QLineEdit()
        self.filename.setPlaceholderText("Optional; taken from the server if empty")
        self.segments = _spin(service.settings.segments, MAX_SEGMENTS)
        self.error = QLabel()
        self.error.setTextFormat(Qt.TextFormat.PlainText)
        self.error.setWordWrap(True)
        self.form.addRow("File &name", self.filename)
        self.form.addRow("&Connections", self.segments)
        self.form.addRow(self.error)
        self.form.addRow(self.buttons)
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Add download")

    def accept(self) -> None:
        self._submit(check_duplicates=True)

    def _submit(self, check_duplicates: bool = False) -> None:
        headers = {}
        for line in self.headers.toPlainText().splitlines():
            if not line.strip():
                continue
            name, colon, value = line.partition(":")
            if not colon:
                self.error.setText("Write each header as 'Name: value'.")
                return
            headers[name.strip()] = value.strip()
        url = self.url.text().strip()
        if check_duplicates and (same := self.service.manager.find_duplicates(url)):
            self._ask_duplicate(same[0])
            return
        try:
            self.service.add_download(
                self.url.text().strip(),
                headers,
                self.filename.text().strip(),
                folder=self.folder.text().strip(),
                segments=self.segments.value(),
            )
        except (ValueError, OSError, RuntimeError, sqlite3.Error) as error:
            self.error.setText(f"Could not add the download: {error}")
            return
        super().accept()

    def _ask_duplicate(self, job) -> None:
        Button = QMessageBox.StandardButton
        box = QMessageBox(
            QMessageBox.Icon.Question,
            "Grabbit",
            f"This URL is already in the list ({job.status}).",
            Button.Open | Button.Apply | Button.Cancel,
            self,
        )
        box.button(Button.Open).setText("Open existing")
        box.button(Button.Apply).setText("Download anyway")
        box.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        box.button(Button.Open).clicked.connect(self._open_existing)
        box.button(Button.Apply).clicked.connect(self._download_anyway)
        self._duplicate = job.id
        self.duplicate_box = box
        box.open()

    def _open_existing(self) -> None:
        if hasattr(self.parent(), "select_job"):
            self.parent().select_job(self._duplicate)
        self.reject()

    def _download_anyway(self) -> None:
        self._submit()


class SettingsDialog(_Form):
    def __init__(self, service: AppService, parent=None):
        super().__init__("Settings", parent)
        self.service = service
        self.folder = self.folder_row("Default &folder", str(service.settings.folder))
        self.segments = _spin(service.settings.segments, MAX_SEGMENTS)
        self.max_jobs = _spin(service.manager.max_jobs, 99)
        self.form.addRow("&Connections per file", self.segments)
        self.form.addRow("&Downloads at once", self.max_jobs)
        self.categorize = QCheckBox("&Sort into Video, Audio, Archives, Documents and Other")
        self.categorize.setChecked(service.settings.categorize)
        self.form.addRow("Subfolders", self.categorize)
        self.auto_update = QCheckBox("Check for &updates at startup and once a day")
        self.auto_update.setChecked(service.settings.auto_update)
        self.form.addRow("Updates", self.auto_update)
        self.version = QLabel(f"Grabbit {__version__}")
        self.form.addRow("Version", self.version)
        self.form.addRow(self.buttons)

    def accept(self) -> None:
        if folder := self.folder.text().strip():
            self.service.settings.folder = folder
        self.service.settings.segments = self.segments.value()
        self.service.settings.categorize = self.categorize.isChecked()
        self.service.settings.auto_update = self.auto_update.isChecked()
        self.service.settings.store.sync()
        self.service.manager.max_jobs = self.max_jobs.value()
        super().accept()
