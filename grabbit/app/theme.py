# ruff: noqa: E501
"""The desktop app's look: direction C (black/gold Pro Dashboard), from design/tokens.json.

`resolve(mode)` turns the setting (auto, dark or light) into a palette; `stylesheet(palette)`
styles every widget from it. The module-level colour names are the dark palette, kept for
code that has no reason to follow a theme change.
"""

from dataclasses import dataclass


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
    accent_ink: str  # gold as text or bar colour: darker on light backgrounds
    success: str
    danger: str
    warning: str  # paused, missing; not gold, which is the accent
    glass: str  # translucent fill of the panels (sidebar, header)
    edge: str  # the light rim of a glass panel
    glow: str  # the soft gold light behind the window


DARK = Palette(
    "dark",
    bg="#111214",
    surface="#1B1D21",
    elevated="#25282E",
    border="#2F333A",
    text="#F0F2F5",
    muted="#9AA3AE",
    accent="#FFC847",
    accent_hover="#FFD36B",
    accent_soft="#3A2F14",
    on_accent="#111214",
    accent_ink="#FFC847",
    success="#86B885",
    danger="#E87A6E",
    warning="#8FA8C4",
    glass="rgba(27, 29, 33, 184)",
    edge="rgba(255, 255, 255, 26)",
    glow="rgba(255, 200, 71, 46)",
)
LIGHT = Palette(
    "light",
    bg="#FAF8F3",
    surface="#FFFFFF",
    elevated="#F0EDE4",
    border="#D6D1C4",
    text="#1A1B1E",
    muted="#586069",
    accent="#FFC847",
    accent_hover="#FFD36B",
    accent_soft="#FFF0C6",
    on_accent="#1A1405",
    accent_ink="#8A5F00",
    success="#2F6B3A",
    danger="#B03A2E",
    warning="#2F5578",
    glass="rgba(255, 255, 255, 200)",
    edge="rgba(26, 27, 30, 26)",
    glow="rgba(255, 200, 71, 56)",
)
THEMES = ("auto", "dark", "light")
SPACING = {"s1": 4, "s2": 8, "s3": 12, "s4": 16, "s5": 24, "s6": 32}
RADIUS = {"r1": 4, "r2": 6, "r3": 10}
ROW_HEIGHT, SIDEBAR_WIDTH, PROGRESS_HEIGHT = 32, 200, 6

# The dark palette under the old names.
BG, SURFACE, HOVER, BORDER = DARK.bg, DARK.surface, DARK.elevated, DARK.border
TEXT, MUTED = DARK.text, DARK.muted
ACCENT, ACCENT_TEXT = DARK.accent, DARK.on_accent
SUCCESS, DANGER, WARNING = DARK.success, DARK.danger, DARK.warning

STATUS_COLORS = {
    "done": SUCCESS,
    "failed": DANGER,
    "paused": WARNING,
    "running": ACCENT,
    "cancelled": MUTED,
}

_current = DARK


def current() -> Palette:
    """The palette in use, for widgets that paint themselves."""
    return _current


def use(palette: Palette) -> None:
    global _current
    _current = palette


def status_color(status: str, palette: Palette | None = None) -> str:
    p = palette or _current
    return {
        "done": p.success,
        "failed": p.danger,
        "paused": p.warning,
        "running": p.accent_ink,
        "cancelled": p.muted,
    }.get(status, p.muted)


def system_is_dark() -> bool:
    """Whether the desktop asks for a dark look; dark when it will not say."""
    try:
        from PySide6.QtCore import Qt
        from PySide6.QtGui import QGuiApplication

        scheme = QGuiApplication.styleHints().colorScheme()
        return scheme != Qt.ColorScheme.Light
    except (ImportError, AttributeError, RuntimeError):
        return True


def resolve(mode: str) -> Palette:
    """The palette for a theme setting: "auto" follows the desktop."""
    if mode == "light":
        return LIGHT
    if mode == "dark":
        return DARK
    return DARK if system_is_dark() else LIGHT


def stylesheet(p: Palette) -> str:
    return f"""
QWidget {{ background: {p.bg}; color: {p.text}; font-size: 13px; }}
QWidget#root {{ background: qradialgradient(cx:0.12, cy:0, radius:0.9, fx:0.12, fy:0, stop:0 {p.glow}, stop:1 {p.bg}); }}
QToolBar {{ background: {p.bg}; border: 0; border-bottom: 1px solid {p.border}; spacing: 4px; padding: 6px 12px; }}
QToolButton {{ background: transparent; border: 1px solid transparent; border-radius: 6px; padding: 5px 10px; }}
QToolButton:hover {{ background: {p.elevated}; }}
QToolButton:pressed {{ background: {p.surface}; }}
QToolButton:disabled {{ color: {p.muted}; }}
QToolButton:focus, QPushButton:focus, QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus {{ border: 1px solid {p.accent_ink}; }}
QTableWidget, QListWidget, QTreeWidget {{ background: {p.bg}; alternate-background-color: {p.bg}; border: 0; outline: 0; selection-background-color: {p.accent_soft}; selection-color: {p.text}; }}
QTableWidget::item {{ padding: 0 8px; border-bottom: 1px solid {p.border}; }}
QTableWidget::item:hover {{ background: {p.surface}; }}
QTableWidget::item:selected {{ background: {p.accent_soft}; color: {p.text}; }}
QListWidget::item {{ padding: 6px 10px; border-radius: 4px; }}
QListWidget::item:selected {{ background: {p.accent_soft}; color: {p.accent_ink}; }}
QHeaderView::section {{ background: {p.bg}; color: {p.muted}; border: 0; border-bottom: 1px solid {p.border}; padding: 6px 8px; font-size: 11px; font-weight: 600; }}
QProgressBar {{ background: {p.elevated}; border: 0; border-radius: 3px; color: transparent; text-align: center; min-height: {PROGRESS_HEIGHT}px; max-height: {PROGRESS_HEIGHT}px; margin: 0; }}
QProgressBar::chunk {{ background: {p.accent}; border-radius: 3px; }}
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QPlainTextEdit, QTextEdit {{ background: {p.surface}; border: 1px solid {p.border}; border-radius: 6px; padding: 5px 8px; selection-background-color: {p.accent}; selection-color: {p.on_accent}; }}
QComboBox QAbstractItemView {{ background: {p.surface}; border: 1px solid {p.border}; selection-background-color: {p.accent_soft}; selection-color: {p.text}; }}
QPushButton {{ background: {p.surface}; border: 1px solid {p.border}; border-radius: 6px; padding: 6px 14px; }}
QPushButton:hover {{ background: {p.elevated}; }}
QPushButton:default {{ background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {p.accent_hover}, stop:1 {p.accent}); border-color: {p.accent}; color: {p.on_accent}; font-weight: 600; }}
QPushButton:default:hover {{ border-color: {p.accent_hover}; background: {p.accent_hover}; }}
QPushButton:disabled {{ color: {p.muted}; }}
QPushButton#chip {{ border-radius: 13px; padding: 4px 14px; }}
QPushButton#chip:checked {{ background: {p.accent_soft}; border-color: {p.accent_ink}; color: {p.accent_ink}; font-weight: 600; }}
QPushButton#chip:focus {{ border: 1px solid {p.text}; }}
QPushButton#nav {{ background: transparent; border: 0; border-left: 3px solid transparent; border-radius: 0; text-align: left; padding: 8px 16px; color: {p.muted}; }}
QPushButton#nav:hover {{ background: {p.elevated}; color: {p.text}; }}
QPushButton#nav:checked {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {p.accent_soft}, stop:1 transparent); border-left: 3px solid {p.accent}; color: {p.accent_ink}; font-weight: 600; }}
QWidget#sidebar {{ background: {p.glass}; border-right: 1px solid {p.edge}; }}
QWidget#sidebar QLabel, QWidget#sidebar QCheckBox {{ background: transparent; }}
QWidget#header {{ background: {p.glass}; border: 1px solid {p.edge}; border-radius: 10px; margin: 8px 8px 0 8px; }}
QWidget#header QLabel {{ background: transparent; }}
QLabel#kpi {{ font-size: 28px; font-weight: 700; color: {p.accent_ink}; }}
QLabel#meta {{ font-size: 12px; color: {p.muted}; }}
QLabel#micro {{ font-size: 10px; color: {p.muted}; font-weight: 600; }}
QLabel#title {{ font-size: 18px; font-weight: 600; }}
QLabel#pct {{ font-size: 12px; color: {p.muted}; }}
QCheckBox::indicator {{ width: 14px; height: 14px; border: 1px solid {p.muted}; border-radius: 3px; background: {p.surface}; }}
QCheckBox::indicator:checked {{ background: {p.accent}; border-color: {p.accent}; }}
QToolButton::menu-indicator {{ image: none; }}
QMenu {{ background: {p.surface}; border: 1px solid {p.border}; border-radius: 6px; padding: 4px; }}
QMenu::item {{ padding: 6px 16px; border-radius: 4px; }}
QMenu::item:selected {{ background: {p.elevated}; }}
QMenu::separator {{ height: 1px; background: {p.border}; margin: 4px 8px; }}
QDialog, QMessageBox {{ background: {p.bg}; }}
QTabWidget::pane {{ border: 0; border-top: 1px solid {p.border}; }}
QTabBar::tab {{ background: transparent; color: {p.muted}; padding: 8px 16px; border-bottom: 2px solid transparent; }}
QTabBar::tab:selected {{ color: {p.accent_ink}; border-bottom: 2px solid {p.accent}; }}
QToolTip {{ background: {p.surface}; color: {p.text}; border: 1px solid {p.border}; padding: 4px 6px; }}
QStatusBar {{ background: {p.bg}; border-top: 1px solid {p.border}; color: {p.muted}; }}
QStatusBar QLabel {{ color: {p.muted}; }}
QScrollBar:vertical {{ background: {p.bg}; width: 10px; }}
QScrollBar::handle:vertical {{ background: {p.border}; border-radius: 5px; min-height: 24px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; width: 0; }}
"""


STYLESHEET = stylesheet(DARK)
