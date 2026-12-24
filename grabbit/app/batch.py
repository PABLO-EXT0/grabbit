"""The batch paste dialog: many links at once, found in whatever text was pasted."""

import sqlite3

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QDialogButtonBox, QLabel, QPlainTextEdit, QPushButton

from grabbit.core.api import link_kind
from grabbit.core.clipboard import extract_urls

from .dialogs import _Form, chosen_height, quality_box
from .service import AppService


class BatchDialog(_Form):
    def __init__(self, service: AppService, parent=None, text: str = ""):
        super().__init__("Add many links", parent)
        self.service = service
        self.text = QPlainTextEdit()
        self.text.setPlaceholderText("Paste links, or any text that contains them")
        self.text.setTabChangesFocus(True)
        self.text.setMinimumHeight(220)
        self.paste = QPushButton("Paste from clipboard")
        self.paste.setAutoDefault(False)
        self.paste.clicked.connect(self._paste)
        self.count = QLabel()
        self.count.setObjectName("meta")
        self.error = QLabel()
        self.error.setObjectName("error")
        self.error.setWordWrap(True)
        self.error.setTextFormat(Qt.TextFormat.PlainText)
        self.form.addRow("&Links", self.text)
        self.form.addRow(self.paste, self.count)
        self.folder = self.folder_row("&Save to", str(service.settings.folder))
        self.quality = quality_box(service.settings.quality)
        self.form.addRow("&Quality", self.quality)
        self.form.addRow(self.error)
        self.form.addRow(self.buttons)
        self.ok = self.buttons.button(QDialogButtonBox.StandardButton.Ok)
        self.text.textChanged.connect(self._changed)
        self.text.setPlainText(text)
        self._changed()

    def links(self) -> list[str]:
        return extract_urls(self.text.toPlainText())

    def _paste(self) -> None:
        self.text.setPlainText(QApplication.clipboard().text())

    def _changed(self) -> None:
        n = len(self.links())
        self.count.setText(f"{n} link{'' if n == 1 else 's'} found")
        self.ok.setText(f"Add {n} download{'' if n == 1 else 's'}")
        self.ok.setEnabled(n > 0)

    def accept(self) -> None:
        failed = {}
        for url in self.links():
            try:
                self.service.add_download(
                    url,
                    folder=self.folder.text().strip(),
                    kind=link_kind(url),
                    max_height=chosen_height(self.quality),
                )
            except (ValueError, OSError, RuntimeError, sqlite3.Error) as error:
                failed[url] = error
        if failed:
            self.text.setPlainText("\n".join(failed))  # the others are in the list now
            self.error.setText(f"Could not add {len(failed)}: {next(iter(failed.values()))}")
            return
        super().accept()
