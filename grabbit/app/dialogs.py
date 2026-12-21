"""The "Add URL" and settings dialogs."""

import asyncio
import logging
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
    QWidget,
)

from grabbit import __version__
from grabbit.core import playlist
from grabbit.core.api import MAX_SEGMENTS, link_kind
from grabbit.core.settings import THEMES
from grabbit.core.streams.ytdlp import BROWSERS

from .joblist import extract_links
from .service import AppService

log = logging.getLogger(__name__)

COMPRESS_LABELS = {
    "off": "Off",
    "light": "Light (best quality)",
    "balanced": "Balanced",
    "small": "Small (smallest file)",
}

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


class QualityDialog(QDialog):
    """Choose video quality without starting a nested Qt event loop."""

    def __init__(self, height: int | None, *, redownload: bool, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Download again" if redownload else "Change quality")
        layout = QFormLayout(self)
        self.quality = quality_box(height)
        # Audio-only is not a video quality and is deliberately not offered here.
        audio = self.quality.findData(0)
        if audio >= 0:
            self.quality.removeItem(audio)
        layout.addRow("Video quality", self.quality)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addRow(buttons)


class DownloadSettingsDialog(QDialog):
    """Connections (and optionally video quality) for the selected queued or paused downloads."""

    def __init__(
        self, segments: int, height: int | None, *, quality: bool, count: int, parent=None
    ):
        super().__init__(parent)
        self.setWindowTitle(f"Edit download settings ({count})")
        layout = QFormLayout(self)
        self.segments = _spin(segments, MAX_SEGMENTS)
        layout.addRow("&Connections per file", self.segments)
        self.change_quality = QCheckBox("Change &video quality")
        self.quality = quality_box(height)
        audio = self.quality.findData(0)
        if audio >= 0:
            self.quality.removeItem(audio)
        self.change_quality.setVisible(quality)
        self.quality.setEnabled(False)
        self.quality.setVisible(quality)
        self.change_quality.toggled.connect(self.quality.setEnabled)
        layout.addRow(self.change_quality)
        layout.addRow("Video quality", self.quality)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addRow(buttons)


def _spin(value: int, maximum: int) -> QSpinBox:
    spin = QSpinBox()
    spin.setRange(1, maximum)
    spin.setValue(value)
    return spin


class _Folders:
    """A folder row with a Browse button, for anything that has a `form` layout."""

    form: QFormLayout

    def folder_row(self, label: str, folder: str) -> QLineEdit:
        edit = QLineEdit(folder)
        browse = QPushButton("Browse…")
        browse.setAutoDefault(False)
        self._folder = edit  # one folder row per form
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


class _Form(_Folders, QDialog):
    def __init__(self, title: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setMinimumWidth(480)
        self.form = QFormLayout(self)
        Button = QDialogButtonBox.StandardButton
        self.buttons = QDialogButtonBox(Button.Ok | Button.Cancel)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)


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
        self.preview = QPushButton("Check formats")
        self.preview.setAutoDefault(False)
        self.preview.setToolTip("Ask the page which video qualities it offers")
        self.preview.clicked.connect(self._check_formats)
        self.info = QLabel()
        self.info.setObjectName("meta")
        self.info.setWordWrap(True)
        self.info.setTextFormat(Qt.TextFormat.PlainText)
        self.task: asyncio.Task | None = None
        quality_row = QHBoxLayout()
        quality_row.addWidget(self.quality, 1)
        quality_row.addWidget(self.preview)
        self.form.addRow("&Quality", quality_row)
        self.form.addRow(self.info)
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

    def done(self, result: int) -> None:
        if self.task:
            self.task.cancel()
        super().done(result)

    def _check_formats(self) -> None:
        """List what the page offers (title, length, qualities) and show only those heights."""
        links = self._links()
        if len(links) != 1 or not links[0].startswith(("http://", "https://")):
            self.info.setText("Paste one link to check its formats.")
            return
        if self.task:
            self.task.cancel()
        self.info.setText("Checking…")
        self.preview.setEnabled(False)
        self.task = asyncio.ensure_future(self._list(links[0]))

    async def _list(self, url: str) -> None:
        try:
            found = await playlist.list_playlist(
                url,
                1,
                browser=self.service.manager.cookies_from_browser,
                cookies_file=self.service.manager.cookies_file,
            )
        except asyncio.CancelledError:
            raise
        except Exception as error:  # whatever went wrong, the user has to hear about it
            if not isinstance(error, playlist.PlaylistError):
                log.exception("checking formats failed")
            self.info.setText(str(error))
        else:
            self.show_formats(found)
        finally:
            self.preview.setEnabled(True)

    def show_formats(self, found: "playlist.Playlist") -> None:
        """Fill in the details of the first video; the quality list keeps heights on offer."""
        if not found.entries:
            self.info.setText("No video found on that page.")
            return
        entry = found.entries[0]
        heights = sorted({v[0] for v in entry.variants if v[0]}, reverse=True)
        parts = [entry.title]
        if entry.duration:
            minutes, seconds = divmod(int(entry.duration), 60)
            parts.append(f"{minutes}:{seconds:02}")
        if heights:
            parts.append("offers " + ", ".join(f"{h}p" for h in heights))
            keep = {-1, 0, *heights}
            for index in reversed(range(self.quality.count())):
                if self.quality.itemData(index) not in keep:
                    self.quality.removeItem(index)
            for height in heights:
                if self.quality.findData(height) < 0:
                    self.quality.addItem(f"{height}p", height)
        self.info.setText(" · ".join(parts))  # no thumbnail: the core does not return one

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


class GeneralForm(_Folders, QWidget):
    """The general settings; shown in the Settings page and in the Ctrl+, dialog."""

    def __init__(self, service: AppService, parent=None):
        super().__init__(parent)
        self.service = service
        self.form = QFormLayout(self)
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
        self.theme = QComboBox()
        for mode in THEMES:
            self.theme.addItem(mode.capitalize(), mode)
        self.theme.setCurrentIndex(max(0, self.theme.findData(service.manager.settings.theme)))
        self.theme.setAccessibleName("Theme")
        self.form.addRow("&Theme", self.theme)
        self.compress = QComboBox()
        for value, label in COMPRESS_LABELS.items():
            self.compress.addItem(label, value)
        self.compress.setCurrentIndex(
            max(0, self.compress.findData(service.manager.settings.compress))
        )
        self.compress.setAccessibleName("Auto-compress preset")
        self.compress.setToolTip(
            "Used for auto-compress after download only. Re-encodes to H.265; the original"
            " is kept if the result isn't smaller. Runs at low priority. Needs ffmpeg."
        )
        self.form.addRow("Auto-compress &preset", self.compress)
        self.form.addRow("", QLabel("Used for auto-compress after download"))
        self.compress_tab = QComboBox()
        self.compress_tab.addItem("Same as auto-compress preset", "")
        for value, label in COMPRESS_LABELS.items():
            if value != "off":
                self.compress_tab.addItem(label, value)
        self.compress_tab.setCurrentIndex(
            max(0, self.compress_tab.findData(service.manager.settings.compress_tab))
        )
        self.compress_tab.setAccessibleName("Compress tab preset")
        self.compress_tab.setToolTip("The preset the Compress tab starts with.")
        self.form.addRow("Compress &tab preset", self.compress_tab)
        self.form.addRow("", QLabel("Used for the Compress tab"))
        self.compress_after = QCheckBox("Compress right after &download")
        self.compress_after.setToolTip(
            "Off by default: compress later from the Compress tab instead, when you choose."
        )
        self.compress_after.setChecked(service.manager.settings.compress_after_download)
        self.form.addRow("Compression", self.compress_after)
        self.clipboard = QCheckBox("&Offer links I copy (clipboard watch)")
        self.clipboard.setChecked(service.settings.clipboard_watch)
        self.form.addRow("Clipboard", self.clipboard)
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
        self.cookies_file = QLineEdit(service.manager.cookies_file)
        self.cookies_file.setPlaceholderText("Off")
        self.cookies_file.setToolTip(
            "A cookies.txt exported from your browser (Netscape format) while you are signed in."
            " Its cookies are sent only to the site they belong to, and are never shown or"
            " logged. Cookies a browser extension sends with a download win over it."
        )
        pick = QPushButton("Browse…")
        pick.setAutoDefault(False)
        pick.clicked.connect(self._browse_cookies)  # no lambda: see MainWindow
        cookie_row = QHBoxLayout()
        cookie_row.addWidget(self.cookies_file)
        cookie_row.addWidget(pick)
        self.form.addRow("Sign-in &cookies.txt", cookie_row)
        self.auto_update = QCheckBox("Check for &updates at startup and once a day")
        self.auto_update.setChecked(service.settings.auto_update)
        self.form.addRow("Updates", self.auto_update)
        self.version = QLabel(f"Grabbit {__version__}")
        self.form.addRow("Version", self.version)

    def _browse_cookies(self) -> None:
        chooser = QFileDialog(self, "Choose a cookies.txt", self.cookies_file.text())
        chooser.setFileMode(QFileDialog.FileMode.ExistingFile)
        chooser.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        chooser.fileSelected.connect(self.cookies_file.setText)
        chooser.open()

    def apply(self) -> None:
        settings = self.service.settings
        if folder := self.folder.text().strip():
            settings.folder = folder
        settings.segments = self.segments.value()
        settings.categorize = self.categorize.isChecked()
        settings.auto_update = self.auto_update.isChecked()
        settings.quality = chosen_height(self.quality)
        settings.pause_metered = self.pause_metered.isChecked()
        settings.clipboard_watch = self.clipboard.isChecked()
        settings.store.sync()
        manager = self.service.manager
        manager.max_jobs = self.max_jobs.value()
        manager.cookies_from_browser = self.sign_in.currentData()
        try:
            manager.cookies_file = self.cookies_file.text()
        except ValueError:  # not a file: keep the one set before
            self.cookies_file.setText(manager.cookies_file)
        core = manager.settings
        wanted = (
            self.theme.currentData(),
            self.compress.currentData(),
            self.compress_tab.currentData(),
            self.compress_after.isChecked(),
        )
        current = (core.theme, core.compress, core.compress_tab, core.compress_after_download)
        if current != wanted:
            core.theme, core.compress, core.compress_tab, core.compress_after_download = wanted
            manager.save_settings(core)


class SettingsDialog(_Form):
    def __init__(self, service: AppService, parent=None):
        super().__init__("Settings", parent)
        self.service = service
        self.general = GeneralForm(service)
        self.form.addRow(self.general)
        for name in (
            "folder segments max_jobs categorize quality theme compress clipboard pause_metered"
            " sign_in auto_update version"
        ).split():
            setattr(self, name, getattr(self.general, name))
        self.form.addRow(self.buttons)

    def accept(self) -> None:
        self.general.apply()
        super().accept()
