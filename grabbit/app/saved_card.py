"""A small window that says where a download taken over from the browser was saved."""

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QDialog, QHBoxLayout, QVBoxLayout

from grabbit.core.__main__ import printable

from .pageui import button, label

WIDTH = 440


def short(folder: Path) -> str:
    """The folder as people write it: the home folder is ~."""
    home = Path.home()
    if folder == home or home in folder.parents:
        return str(Path("~") / folder.relative_to(home))
    return str(folder)


class SavedCard(QDialog):
    """Shows the newest taken-over download. It never takes the keyboard from the browser."""

    show_folder = Signal(int)
    open_file = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Saved by Grabbit")
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.job_id = 0
        self.title = label("", "title", wrap=True)
        self.where = label("", wrap=True)
        self.where.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.folder_button = button("Show in folder", "accentBtn")
        self.open_button = button("Open")
        close = button("Close", "ghostBtn")
        row = QHBoxLayout()
        row.addWidget(self.folder_button)
        row.addWidget(self.open_button)
        row.addStretch()
        row.addWidget(close)
        body = QVBoxLayout(self)
        body.addWidget(self.title)
        body.addWidget(self.where)
        body.addLayout(row)
        self.folder_button.clicked.connect(lambda: self._chose(self.show_folder))
        self.open_button.clicked.connect(lambda: self._chose(self.open_file))
        close.clicked.connect(self.close)
        self.setFixedWidth(WIDTH)

    def tell(self, job_id: int, name: str, path: Path) -> None:
        self.job_id = job_id
        self.title.setText(printable(f"{name} is downloaded"))
        self.where.setText(printable(f"Saved in {short(path.parent)}"))
        self.adjustSize()
        self.show()
        self.raise_()

    def _chose(self, signal: Signal) -> None:
        self.close()
        signal.emit(self.job_id)
