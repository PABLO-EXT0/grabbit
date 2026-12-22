"""The desktop app's look: Big screen (dark mode only).

The video being downloaded fills the window; everything else is quiet, square and dark, with one
hot pink for progress and the main action. `stylesheet(palette)` styles every widget. Module-level
colour constants mirror `DARK` for callers that do not hold a palette reference.
"""

from dataclasses import dataclass
from pathlib import Path

FONTS = Path(__file__).with_name("fonts")
SANS = "Grabbit Sans"  # text: weights 400 and 700
DISPLAY = "Grabbit Display"  # titles and big numbers: one wide, heavy weight (ask for 700)


@dataclass(frozen=True)
class Palette:
    name: str
    bg: str
    surface: str
    elevated: str
    border: str
    text: str
    muted: str
    accent: str
    accent_hover: str
    accent_soft: str
    on_accent: str
    accent_ink: str
    success: str
    danger: str
    warning: str
    paper: str  # the white of the chosen option, the link field and the menus
    on_paper: str
    veil: str  # a button lying on a picture
    veil_hover: str


DARK = Palette(
    "dark",
    bg="#0B090E",
    surface="#1A171F",
    elevated="#2A2631",
    border="#4A4454",
    text="#FFFFFF",
    muted="#B9B3C2",
    accent="#FF4A8D",
    accent_hover="#FF6CA3",
    accent_soft="#4A1830",
    on_accent="#23000F",
    accent_ink="#FF7FB0",
    success="#7BE0AE",
    danger="#FF8A70",
    warning="#FFD58A",
    paper="#FFFFFF",
    on_paper="#0B090E",
    veil="rgba(255, 255, 255, 36)",
    veil_hover="rgba(255, 255, 255, 62)",
)
LIGHT = DARK
THEMES = ("dark",)
SPACING = {"s1": 4, "s2": 8, "s3": 12, "s4": 16, "s5": 24, "s6": 32}
RADIUS = {"r1": 3, "r2": 4, "r3": 6}
ROW_HEIGHT = 40
PROGRESS_HEIGHT = 6
MARGIN = 32  # the side margin of every page

# Backward-compatible module-level aliases for the dark palette.
BG = DARK.bg
SURFACE = DARK.surface
HOVER = DARK.elevated
BORDER = DARK.border
TEXT = DARK.text
MUTED = DARK.muted
ACCENT = DARK.accent
ACCENT_TEXT = DARK.on_accent
SUCCESS = DARK.success
DANGER = DARK.danger
WARNING = DARK.warning

STATUS_COLORS = {
    "done": SUCCESS,
    "failed": DANGER,
    "paused": WARNING,
    "running": ACCENT,
    "cancelled": MUTED,
}

_current = DARK


def load_fonts() -> None:
    """Make the bundled typefaces available to the stylesheet. Needs a running QApplication."""
    from PySide6.QtGui import QFontDatabase

    if SANS not in QFontDatabase.families():
        for file in sorted(FONTS.glob("*.ttf")):
            QFontDatabase.addApplicationFont(str(file))


def current() -> Palette:
    """The active palette (always Big screen dark mode)."""
    return DARK


def use(_palette: Palette) -> None:
    """Keep the app locked to the Big screen dark palette."""
    global _current
    _current = DARK


def status_color(status: str, palette: Palette | None = None) -> str:
    p = palette or DARK
    return {
        "done": p.success,
        "failed": p.danger,
        "paused": p.warning,
        "running": p.accent_ink,
        "queued": p.muted,
        "cancelled": p.muted,
    }.get(status, p.muted)


def system_is_dark() -> bool:
    """Dark mode is the only supported desktop theme."""
    return True


def resolve(_mode: str = "dark") -> Palette:
    """Always return the Big screen dark palette."""
    return DARK


def apply(app, mode: str = "dark") -> Palette:
    """Apply the Big screen dark stylesheet to a QApplication."""
    palette = resolve(mode)
    use(palette)
    sheet = stylesheet(palette)
    if app.styleSheet() != sheet:
        app.setStyleSheet(sheet)
    return palette


def stylesheet(p: Palette) -> str:
    return f"""
* {{
    font-family: "{SANS}";
    font-size: 15px;
}}
QWidget {{
    background: transparent;
    color: {p.text};
}}
QMainWindow, QDialog, QMessageBox, QWidget#page {{
    background: {p.bg};
}}
QWidget#dialogBody, QScrollArea, QScrollArea > QWidget > QWidget {{
    background: transparent;
    border: 0;
}}

QLabel#wordmark {{
    font-family: "{DISPLAY}";
    font-weight: 700;
    font-size: 19px;
}}
QLabel#title {{
    font-family: "{DISPLAY}";
    font-weight: 700;
    font-size: 46px;
}}
QLabel#section {{
    font-family: "{DISPLAY}";
    font-weight: 700;
    font-size: 21px;
}}
QLabel#kpi {{
    font-family: "{DISPLAY}";
    font-weight: 700;
    font-size: 26px;
}}
QLabel#strong {{
    font-weight: 700;
}}
QLabel#meta, QLabel#micro {{
    font-size: 14px;
    color: {p.muted};
}}
QLabel#pill {{
    font-size: 14px;
    font-weight: 700;
    color: {p.text};
}}
QLabel#pct {{
    font-size: 14px;
    color: {p.muted};
}}
QLabel#error {{
    color: {p.danger};
}}

QPushButton, QToolButton {{
    background: {p.veil};
    color: {p.text};
    border: 2px solid transparent;
    border-radius: 4px;
    padding: 0 16px;
    min-height: 38px;
    font-weight: 700;
}}
QToolButton::menu-indicator, QPushButton::menu-indicator {{
    image: none;
    width: 0;
}}
QPushButton:hover, QToolButton:hover {{
    background: {p.veil_hover};
}}
QPushButton:pressed, QToolButton:pressed {{
    background: {p.elevated};
}}
QPushButton:default, QPushButton#accentBtn {{
    background: {p.accent};
    color: {p.on_accent};
}}
QPushButton:default:hover, QPushButton#accentBtn:hover {{
    background: {p.accent_hover};
}}
QPushButton#dangerBtn {{
    color: {p.danger};
}}
QPushButton#ghostBtn {{
    background: transparent;
    padding: 0 8px;
}}
QPushButton#ghostBtn:hover {{
    background: {p.veil};
}}
QPushButton#square, QToolButton#square {{
    padding: 0;
    min-width: 40px;
    max-width: 40px;
}}
QPushButton:disabled, QToolButton:disabled {{
    background: rgba(255, 255, 255, 18);
    color: #8A8393;
}}
QPushButton#chip {{
    background: transparent;
    border-radius: 3px;
    padding: 0 12px;
    min-height: 34px;
    font-weight: 700;
}}
QPushButton#chip:hover {{
    background: {p.veil};
}}
QPushButton#chip:checked {{
    background: {p.paper};
    color: {p.on_paper};
}}
QFrame#segmented {{
    background: rgba(255, 255, 255, 26);
    border-radius: 4px;
}}
QPushButton#nav {{
    background: transparent;
    border: 0;
    border-bottom: 3px solid transparent;
    border-radius: 0;
    padding: 0 12px;
    min-height: 40px;
    font-weight: 400;
    color: rgba(255, 255, 255, 205);
}}
QPushButton#nav:hover {{
    color: {p.text};
}}
QPushButton#nav:checked {{
    border-bottom: 3px solid {p.accent};
    color: {p.text};
    font-weight: 700;
}}
QPushButton:focus, QToolButton:focus, QCheckBox:focus {{
    border: 2px solid {p.text};
}}
QPushButton#nav:focus {{
    border: 0;
    border-bottom: 3px solid {p.text};
}}
QPushButton#chip:checked:focus {{
    border: 2px solid {p.accent};
}}

QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QPlainTextEdit, QTextEdit {{
    background: {p.surface};
    color: {p.text};
    border: 1px solid {p.border};
    border-radius: 4px;
    padding: 0 12px;
    min-height: 40px;
    selection-background-color: {p.accent};
    selection-color: {p.on_accent};
}}
QPlainTextEdit, QTextEdit {{
    padding: 8px 12px;
}}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus,
QPlainTextEdit:focus, QTextEdit:focus {{
    border: 2px solid {p.text};
}}
QTableWidget QLineEdit, QTableWidget QComboBox, QTableWidget QSpinBox,
QTableWidget QDoubleSpinBox {{
    min-height: 32px;
}}
QComboBox::drop-down {{
    border: 0;
    width: 26px;
}}
QComboBox::down-arrow {{
    image: url("{(FONTS.parent / "icons" / "down.png").as_posix()}");
    width: 12px;
    height: 12px;
}}
QSpinBox::up-button, QDoubleSpinBox::up-button, QSpinBox::down-button,
QDoubleSpinBox::down-button {{
    border: 0;
    background: transparent;
    width: 24px;
}}
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow {{
    image: url("{(FONTS.parent / "icons" / "up.png").as_posix()}");
    width: 11px;
    height: 11px;
}}
QSpinBox::down-arrow, QDoubleSpinBox::down-arrow {{
    image: url("{(FONTS.parent / "icons" / "down.png").as_posix()}");
    width: 11px;
    height: 11px;
}}
QComboBox QAbstractItemView {{
    background: {p.paper};
    color: {p.on_paper};
    border: 0;
    outline: 0;
    padding: 5px;
    selection-background-color: #ECE8F0;
    selection-color: {p.on_paper};
}}
QCheckBox {{
    spacing: 10px;
    border: 2px solid transparent;
    min-height: 32px;
}}
QCheckBox::indicator, QTableWidget::indicator, QListWidget::indicator {{
    width: 18px;
    height: 18px;
    border: 1px solid #8A8393;
    border-radius: 3px;
    background: {p.surface};
}}
QCheckBox::indicator:checked, QTableWidget::indicator:checked, QListWidget::indicator:checked {{
    background: {p.accent};
    border-color: {p.accent};
    image: url("{(FONTS.parent / "icons" / "check.png").as_posix()}");
}}

QTableWidget, QListWidget, QListView, QTreeWidget {{
    background: transparent;
    border: 0;
    outline: 0;
    alternate-background-color: transparent;
    selection-background-color: {p.elevated};
    selection-color: {p.text};
}}
QTableWidget::item {{
    padding: 0 8px;
    border: 0;
}}
QTableWidget::item:hover {{
    background: {p.surface};
}}
QTableWidget::item:selected {{
    background: {p.elevated};
    color: {p.text};
}}
QListWidget::item {{
    padding: 8px 10px;
    border-radius: 3px;
}}
QListWidget::item:hover {{
    background: {p.surface};
}}
QListWidget::item:selected {{
    background: {p.elevated};
}}
QHeaderView, QTableCornerButton::section {{
    background: transparent;
    border: 0;
}}
QHeaderView::section {{
    background: transparent;
    color: {p.muted};
    border: 0;
    padding: 8px;
    font-size: 14px;
}}
QProgressBar {{
    background: rgba(255, 255, 255, 38);
    border: 0;
    border-radius: 0;
    color: transparent;
    min-height: {PROGRESS_HEIGHT}px;
    max-height: {PROGRESS_HEIGHT}px;
}}
QProgressBar::chunk {{
    background: {p.accent};
}}

QFrame#inspector {{
    background: {p.surface};
}}
QWidget#film {{
    background: {p.bg};
}}
QFrame#pasteBox {{
    background: {p.paper};
    border-radius: 4px;
}}
QFrame#pasteBox QLabel {{
    color: {p.on_paper};
    font-weight: 700;
}}
QFrame#pasteBox QLineEdit {{
    background: transparent;
    color: {p.on_paper};
    border: 0;
    padding: 0;
    font-size: 17px;
}}
QFrame#tray {{
    background: {p.paper};
}}
QFrame#tray QLabel, QFrame#tray QCheckBox {{
    color: {p.on_paper};
}}
QDialog#palette {{
    background: {p.surface};
}}
QDialog QLabel, QMessageBox QLabel {{
    font-size: 15px;
}}
QDialog QLabel#section {{
    font-size: 23px;
}}
QMessageBox QLabel {{
    font-size: 16px;
}}
QMessageBox QPushButton, QDialogButtonBox QPushButton {{
    min-width: 92px;
}}
QDialog#palette QListWidget::item:selected {{
    background: {p.paper};
    color: {p.on_paper};
}}
QPushButton#accentBtn:disabled {{
    background: {p.accent_soft};
    color: #B9879C;
}}
QPushButton#chip[tight="true"] {{
    padding: 0 6px;
    min-width: 28px;
}}
QFrame#tray QPushButton {{
    background: #ECE8F0;
    color: {p.on_paper};
}}
QFrame#tray QPushButton:hover {{
    background: #DCD6E2;
}}
QFrame#tray QPushButton#accentBtn, QFrame#tray QPushButton:default {{
    background: {p.accent};
    color: {p.on_accent};
}}
QFrame#tray QPushButton:disabled {{
    background: #ECE8F0;
    color: #8A8393;
}}
QFrame#tray QComboBox {{
    background: {p.paper};
    color: {p.on_paper};
    border: 1px solid #8A8393;
}}
QFrame#tray QLabel#total {{
    font-size: 19px;
    font-weight: 700;
}}

QMenu {{
    background: {p.paper};
    color: {p.on_paper};
    border: 0;
    border-radius: 4px;
    padding: 6px;
}}
QMenu::item {{
    padding: 9px 16px;
    border-radius: 3px;
}}
QMenu::item:selected {{
    background: #ECE8F0;
}}
QMenu::item:disabled {{
    color: #8A8393;
}}
QMenu::separator {{
    height: 1px;
    background: #D9D4DF;
    margin: 5px 0;
}}
QPushButton#nav[tight="true"] {{
    padding: 0 7px;
}}
QLabel#toast {{
    background: {p.paper};
    color: {p.on_paper};
    border-radius: 4px;
    padding: 12px 18px;
    font-weight: 700;
}}
QToolTip {{
    background: {p.paper};
    color: {p.on_paper};
    border: 0;
    padding: 6px 9px;
}}
QTabWidget::pane {{
    border: 0;
}}
QTabBar {{
    qproperty-drawBase: 0;
}}
QTabBar::tab {{
    background: transparent;
    color: {p.muted};
    padding: 10px 2px;
    margin-right: 26px;
    border: 0;
    border-bottom: 3px solid transparent;
    font-weight: 700;
}}
QTabBar::tab:hover {{
    color: {p.text};
}}
QTabBar::tab:selected {{
    color: {p.text};
    border-bottom: 3px solid {p.accent};
}}
QScrollBar:vertical {{
    background: transparent;
    width: 10px;
}}
QScrollBar:horizontal {{
    background: transparent;
    height: 10px;
}}
QScrollBar::handle {{
    background: {p.border};
    border-radius: 3px;
    margin: 2px;
    min-height: 30px;
    min-width: 30px;
}}
QScrollBar::handle:hover {{
    background: #8A8393;
}}
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{
    background: transparent;
    width: 0;
    height: 0;
}}
"""


STYLESHEET = stylesheet(DARK)
