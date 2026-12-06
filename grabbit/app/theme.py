# ruff: noqa: E501
"""The desktop app's look: the same tokens as the extension popup (extension/popup.css), dark only."""

BG, SURFACE, HOVER, BORDER = (
    "#0e0d0b",
    "#131210",
    "#1c1b18",
    "#252320",
)  # BORDER: cream at 10% on BG
TEXT, MUTED = "#f1ebdf", "#aaa398"
ACCENT, ACCENT_TEXT = "#cda866", "#1c1506"
SUCCESS, DANGER, WARNING = (
    "#86b885",
    "#e0675b",
    "#8fa8c4",
)  # warning: paused, missing; not gold, which is the accent

STATUS_COLORS = {
    "done": SUCCESS,
    "failed": DANGER,
    "paused": WARNING,
    "running": ACCENT,
    "cancelled": MUTED,
}

STYLESHEET = f"""
QWidget {{ background: {BG}; color: {TEXT}; }}
QToolBar {{ background: {BG}; border: 0; border-bottom: 1px solid {BORDER}; spacing: 4px; padding: 6px 12px; }}
QToolButton {{ background: transparent; border: 1px solid transparent; border-radius: 6px; padding: 5px 10px; }}
QToolButton:hover {{ background: {HOVER}; }}
QToolButton:pressed {{ background: {SURFACE}; }}
QToolButton:focus, QPushButton:focus, QLineEdit:focus, QComboBox:focus, QSpinBox:focus {{ border: 1px solid {ACCENT}; }}
QTableWidget {{ background: {BG}; alternate-background-color: {BG}; border: 0; outline: 0; selection-background-color: {HOVER}; selection-color: {TEXT}; }}
QTableWidget::item {{ padding: 0 8px; border-bottom: 1px solid {BORDER}; }}
QTableWidget::item:hover {{ background: {SURFACE}; }}
QHeaderView::section {{ background: {BG}; color: {MUTED}; border: 0; border-bottom: 1px solid {BORDER}; padding: 8px; font-weight: 600; }}
QProgressBar {{ background: {SURFACE}; border: 0; border-radius: 3px; color: transparent; text-align: center; max-height: 14px; margin: 0 8px; }}
QProgressBar::chunk {{ background: {ACCENT}; border-radius: 3px; }}
QLineEdit, QComboBox, QSpinBox, QPlainTextEdit, QTextEdit {{ background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 6px; padding: 5px 8px; selection-background-color: {ACCENT}; selection-color: {ACCENT_TEXT}; }}
QPushButton {{ background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 6px; padding: 6px 14px; }}
QPushButton:hover {{ background: {HOVER}; }}
QPushButton:default {{ background: {ACCENT}; border-color: {ACCENT}; color: {ACCENT_TEXT}; font-weight: 600; }}
QPushButton:disabled {{ color: {MUTED}; }}
QPushButton#chip {{ border-radius: 13px; padding: 4px 14px; }}
QPushButton#chip:checked {{ background: {ACCENT}; border-color: {ACCENT}; color: {ACCENT_TEXT}; font-weight: 600; }}
QPushButton#chip:focus {{ border: 1px solid {TEXT}; }}
QToolButton::menu-indicator {{ image: none; }}
QMenu {{ background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 6px; padding: 4px; }}
QMenu::item {{ padding: 6px 16px; border-radius: 4px; }}
QMenu::item:selected {{ background: {HOVER}; }}
QMenu::separator {{ height: 1px; background: {BORDER}; margin: 4px 8px; }}
QDialog, QMessageBox {{ background: {BG}; }}
QToolTip {{ background: {SURFACE}; color: {TEXT}; border: 1px solid {BORDER}; padding: 4px 6px; }}
QScrollBar:vertical {{ background: {BG}; width: 10px; }}
QScrollBar::handle:vertical {{ background: {BORDER}; border-radius: 5px; min-height: 24px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; width: 0; }}
"""
