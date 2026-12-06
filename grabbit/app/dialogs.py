"""The "Add URL" and settings dialogs."""

import sqlite3

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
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
from grabbit.core.api import MAX_SEGMENTS, link_kind
from grabbit.core.streams.ytdlp import BROWSERS

from .joblist import extract_links
from .service import AppService

# Best is -1 in the combo box: Qt cannot look an item up by None.
QUALITIES = (
    ("Best", -1),
    ("2160p", 2160),
    ("1080p", 1080),
    ("720p", 720),
    ("480p", 480),
    ("360p", 360),
    ("Audio only", 0),
)


def quality_box(height: int | None) -> QComboBox:
    box = QComboBox()
    for label, value in QUALITIES:
        box.addItem(label, value)
    box.setCurrentIndex(max(0, box.findData(-1 if height is None else height)))
    return box


def chosen_height(box: QComboBox) -> int | None:
    return None if box.currentData() < 0 else box.currentData()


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
        self.url = QPlainTextEdit()
        self.url.setPlaceholderText("https://… (paste one link or many)")
        self.url.setTabChangesFocus(True)
        self.url.setFixedHeight(64)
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
        self.quality = quality_box(service.settings.quality)
        self.error = QLabel()
        self.error.setTextFormat(Qt.TextFormat.PlainText)
        self.error.setWordWrap(True)
        self.form.addRow("&Quality", self.quality)
        self.form.addRow("File &name", self.filename)
        self.form.addRow("&Connections", self.segments)
        self.form.addRow(self.error)
        self.form.addRow(self.buttons)
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Add download")
        self.url.textChanged.connect(self._count)

    def _links(self) -> list[str]:
        text = self.url.toPlainText().strip()
        return extract_links(text) or [text]  # nothing found: let the engine say what is wrong

    def _count(self) -> None:
        many = len(self._links()) > 1
        self.filename.setEnabled(not many)  # one name cannot serve several files
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setText(
            f"Add {len(self._links())} downloads" if many else "Add download"
        )

    def accept(self) -> None:
        self._submit(check_duplicates=True)

    def _submit(self, check_duplicates: bool = False, skip: tuple[str, ...] = ()) -> None:
        headers = {}
        for line in self.headers.toPlainText().splitlines():
            if not line.strip():
                continue
            name, colon, value = line.partition(":")
            if not colon:
                self.error.setText("Write each header as 'Name: value'.")
                return
            headers[name.strip()] = value.strip()
        links = [url for url in self._links() if url not in skip]
        if check_duplicates:
            same = {url: jobs[0] for url in links if (jobs := self._same(url))}
            if same:
                self._ask_duplicate(links, same)
                return
        filename = self.filename.text().strip() if self.filename.isEnabled() else ""
        failed = {}
        for url in links:
            try:
                self.service.add_download(
                    url,
                    headers,
                    filename,
                    folder=self.folder.text().strip(),
                    segments=self.segments.value(),
                    kind=link_kind(url),
                    max_height=chosen_height(self.quality),
                )
            except (ValueError, OSError, RuntimeError, sqlite3.Error) as error:
                failed[url] = error
        if failed:
            if len(links) > 1:
                self.url.setPlainText("\n".join(failed))  # the others are in the list now
            self.error.setText(f"Could not add the download: {next(iter(failed.values()))}")
            return
        super().accept()

    def _same(self, url: str) -> list:
        return self.service.manager.find_duplicates(url)

    def _ask_duplicate(self, links: list[str], same: dict) -> None:
        Button = QMessageBox.StandardButton
        one = len(links) == 1
        job = next(iter(same.values()))
        text = (
            f"This URL is already in the list ({job.status})."
            if one
            else f"{len(same)} of these {len(links)} links are already in the list."
        )
        box = QMessageBox(
            QMessageBox.Icon.Question,
            "Grabbit",
            text,
            Button.Open | Button.Apply | Button.Cancel,
            self,
        )
        box.button(Button.Open).setText("Open existing" if one else "Skip those")
        box.button(Button.Apply).setText("Download anyway")
        box.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        box.button(Button.Open).clicked.connect(self._open_existing if one else self._skip_known)
        box.button(Button.Apply).clicked.connect(self._download_anyway)
        self._duplicate, self._known = job.id, tuple(same)
        self.duplicate_box = box
        box.open()

    def _open_existing(self) -> None:
        if hasattr(self.parent(), "select_job"):
            self.parent().select_job(self._duplicate)
        self.reject()

    def _skip_known(self) -> None:
        self._submit(skip=self._known)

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
        self.quality = quality_box(service.settings.quality)
        self.form.addRow("Default &quality", self.quality)
        self.pause_metered = QCheckBox("Wait while the connection is &metered")
        self.pause_metered.setToolTip("For example a phone's hotspot, if the system marks it so.")
        self.pause_metered.setChecked(service.settings.pause_metered)
        self.form.addRow("Network", self.pause_metered)
        self.sign_in = QComboBox()
        self.sign_in.addItem("Off", "")
        for name in BROWSERS:
            self.sign_in.addItem(name.capitalize(), name)
        self.sign_in.setCurrentIndex(
            max(0, self.sign_in.findData(service.manager.cookies_from_browser))
        )
        self.sign_in.setToolTip(
            "For sites that ask you to sign in or prove you are not a robot, such as YouTube."
            " yt-dlp reads that browser's cookies on this computer and sends them only to the"
            " site they belong to. In Firefox, use a normal tab to sign in, not a container or"
            " private one. YouTube can restrict accounts used for downloading."
        )
        self.form.addRow("Use &browser's sign-in", self.sign_in)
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
        self.service.settings.quality = chosen_height(self.quality)
        self.service.settings.pause_metered = self.pause_metered.isChecked()
        self.service.settings.store.sync()
        self.service.manager.max_jobs = self.max_jobs.value()
        self.service.manager.cookies_from_browser = self.sign_in.currentData()
        super().accept()
