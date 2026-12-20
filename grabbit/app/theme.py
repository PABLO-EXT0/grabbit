"""The desktop app's look: Smoked Obsidian Gold (dark mode only).

`resolve(mode)` always returns the sole dark palette; `stylesheet(palette)`
styles every widget from it. Module-level colour constants mirror `DARK` for
callers that do not hold a palette reference.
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
    accent_ink: str
    success: str
    danger: str
    warning: str
    glass: str
    edge: str
    glow: str
    glass_strong: str = "rgba(24, 25, 29, 240)"
    accent2: str = "#67D5E8"


DARK = Palette(
    "dark",
    bg="#0F1013",
    surface="#18191D",
    elevated="#22242A",
    border="#2C2F36",
    text="#F5F2EB",
    muted="#B6B2AA",
    accent="#FFC847",
    accent_hover="#FFD56B",
    accent_soft="#3A2F14",
    on_accent="#17130A",
    accent_ink="#FFC847",
    success="#69D39A",
    danger="#FF8585",
    warning="#FFD166",
    glass="rgba(31, 32, 36, 194)",
    edge="rgba(255, 255, 255, 41)",
    glow="rgba(255, 200, 71, 51)",
    glass_strong="rgba(24, 25, 29, 240)",
    accent2="#67D5E8",
)
LIGHT = DARK
THEMES = ("dark",)
SPACING = {"s1": 4, "s2": 8, "s3": 12, "s4": 16, "s5": 24, "s6": 32}
RADIUS = {"r1": 4, "r2": 6, "r3": 10}
ROW_HEIGHT = 32
SIDEBAR_WIDTH = 196
SIDEBAR_COMPACT_WIDTH = 56
PROGRESS_HEIGHT = 6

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


def current() -> Palette:
    """The active palette (always Smoked Obsidian Gold dark mode)."""
    return DARK


def use(_palette: Palette) -> None:
    """Keep the app locked to the Smoked Obsidian Gold dark palette."""
    global _current
    _current = DARK


def status_color(status: str, palette: Palette | None = None) -> str:
    p = palette or DARK
    return {
        "done": p.success,
        "failed": p.danger,
        "paused": p.warning,
        "running": p.accent_ink,
        "queued": p.accent2,
        "cancelled": p.muted,
    }.get(status, p.muted)


def system_is_dark() -> bool:
    """Dark mode is the only supported desktop theme."""
    return True


def resolve(_mode: str = "dark") -> Palette:
    """Always return the Smoked Obsidian Gold dark palette."""
    return DARK


def apply(app, mode: str = "dark") -> Palette:
    """Apply the Smoked Obsidian Gold dark stylesheet to a QApplication."""
    palette = resolve(mode)
    use(palette)
    sheet = stylesheet(palette)
    if app.styleSheet() != sheet:
        app.setStyleSheet(sheet)
    return palette


def stylesheet(p: Palette) -> str:
    return f"""
QWidget {{
    background: {p.bg};
    color: {p.text};
    font-size: 13px;
}}
QWidget#root {{
    background: qradialgradient(
        cx:0.12, cy:0, radius:0.9, fx:0.12, fy:0,
        stop:0 {p.glow}, stop:0.55 rgba(15, 16, 19, 255), stop:1 {p.bg}
    );
}}
QToolBar {{
    background: {p.bg};
    border: 0;
    border-bottom: 1px solid {p.border};
    spacing: 4px;
    padding: 6px 12px;
}}
QToolButton {{
    background: transparent;
    border: 1px solid transparent;
    border-radius: 6px;
    padding: 5px 10px;
    color: {p.text};
}}
QToolButton:hover {{
    background: {p.elevated};
    border-color: {p.border};
}}
QToolButton:pressed {{
    background: {p.surface};
}}
QToolButton:disabled {{
    color: {p.muted};
}}
QToolButton:focus, QPushButton:focus, QLineEdit:focus,
QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus {{
    border: 1px solid {p.accent_ink};
}}
QTableWidget, QListWidget, QTreeWidget {{
    background: {p.bg};
    alternate-background-color: {p.surface};
    border: 0;
    outline: 0;
    selection-background-color: {p.accent_soft};
    selection-color: {p.text};
}}
QTableWidget::item {{
    padding: 0 8px;
    border-bottom: 1px solid {p.border};
}}
QTableWidget::item:hover {{
    background: {p.elevated};
}}
QTableWidget::item:selected {{
    background: {p.accent_soft};
    color: {p.text};
}}
QListWidget::item {{
    padding: 7px 10px;
    border-radius: 6px;
}}
QListWidget::item:hover {{
    background: {p.elevated};
}}
QListWidget::item:selected {{
    background: {p.accent_soft};
    color: {p.accent_ink};
}}
QHeaderView::section {{
    background: {p.bg};
    color: {p.muted};
    border: 0;
    border-bottom: 1px solid {p.border};
    padding: 6px 8px;
    font-size: 11px;
    font-weight: 600;
}}
QProgressBar {{
    background: {p.elevated};
    border: 0;
    border-radius: 3px;
    color: transparent;
    text-align: center;
    min-height: {PROGRESS_HEIGHT}px;
    max-height: {PROGRESS_HEIGHT}px;
    margin: 0;
}}
QProgressBar::chunk {{
    background: qlineargradient(
        x1:0, y1:0, x2:1, y2:0,
        stop:0 {p.accent}, stop:1 {p.accent2}
    );
    border-radius: 3px;
}}
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QPlainTextEdit, QTextEdit {{
    background: {p.surface};
    color: {p.text};
    border: 1px solid {p.border};
    border-radius: 6px;
    padding: 5px 8px;
    selection-background-color: {p.accent};
    selection-color: {p.on_accent};
}}
QComboBox::drop-down {{
    border: 0;
    width: 22px;
}}
QComboBox QAbstractItemView {{
    background: {p.surface};
    color: {p.text};
    border: 1px solid {p.border};
    selection-background-color: {p.accent_soft};
    selection-color: {p.text};
}}
QPushButton {{
    background: {p.surface};
    color: {p.text};
    border: 1px solid {p.border};
    border-radius: 6px;
    padding: 6px 14px;
}}
QPushButton:hover {{
    background: {p.elevated};
    border-color: {p.edge};
}}
QPushButton:pressed {{
    background: {p.bg};
}}
QPushButton:default, QPushButton#accentBtn {{
    background: qlineargradient(
        x1:0, y1:0, x2:0, y2:1,
        stop:0 {p.accent_hover}, stop:1 {p.accent}
    );
    border: 1px solid {p.accent};
    color: {p.on_accent};
    font-weight: 600;
}}
QPushButton:default:hover, QPushButton#accentBtn:hover {{
    background: {p.accent_hover};
    border-color: {p.accent_hover};
}}
QPushButton#dangerBtn {{
    background: rgba(255, 133, 133, 24);
    border: 1px solid {p.danger};
    color: {p.danger};
    font-weight: 600;
}}
QPushButton#dangerBtn:hover {{
    background: rgba(255, 133, 133, 46);
}}
QPushButton#ghostBtn {{
    background: transparent;
    border: 1px solid transparent;
    color: {p.muted};
    padding: 4px 8px;
}}
QPushButton#ghostBtn:hover {{
    background: {p.elevated};
    color: {p.text};
}}
QPushButton:disabled {{
    color: {p.muted};
    background: {p.surface};
    border-color: {p.border};
}}
QPushButton#chip {{
    background: {p.surface};
    border: 1px solid {p.border};
    border-radius: 13px;
    padding: 4px 14px;
    color: {p.muted};
}}
QPushButton#chip:hover {{
    background: {p.elevated};
    color: {p.text};
}}
QPushButton#chip:checked {{
    background: {p.accent_soft};
    border-color: {p.accent_ink};
    color: {p.accent_ink};
    font-weight: 600;
}}
QPushButton#chip:focus {{
    border: 1px solid {p.text};
}}
QPushButton#nav {{
    background: transparent;
    border: 0;
    border-left: 3px solid transparent;
    border-radius: 0;
    text-align: left;
    padding: 5px 16px;
    color: {p.muted};
}}
QPushButton#nav:hover {{
    background: {p.elevated};
    color: {p.text};
}}
QPushButton#nav:checked {{
    background: qlineargradient(
        x1:0, y1:0, x2:1, y2:0,
        stop:0 {p.accent_soft}, stop:1 transparent
    );
    border-left: 3px solid {p.accent};
    color: {p.accent_ink};
    font-weight: 600;
}}
QPushButton#nav[compact="true"] {{
    text-align: center;
    padding: 5px 0;
}}
QWidget#sidebar {{
    background: {p.glass};
    border-right: 1px solid {p.edge};
}}
QWidget#sidebar[compact="true"] {{
    background: {p.glass_strong};
    border-right: 1px solid {p.edge};
}}
QWidget#sidebar QLabel, QWidget#sidebar QCheckBox {{
    background: transparent;
}}
QWidget#header {{
    background: {p.glass};
    border: 1px solid {p.edge};
    border-radius: 10px;
    margin: 8px 8px 0 8px;
}}
QWidget#header QLabel {{
    background: transparent;
}}
QFrame#glassCard {{
    background: {p.glass};
    border: 1px solid {p.edge};
    border-radius: 10px;
}}
QFrame#glassCard QLabel {{
    background: transparent;
}}
QFrame#inspector {{
    background: {p.glass_strong};
    border-left: 1px solid {p.edge};
    border-top: 1px solid {p.edge};
    border-radius: 10px 0 0 10px;
}}
QFrame#inspector QLabel {{
    background: transparent;
}}
QFrame#hudOverlay {{
    background: {p.glass_strong};
    border: 1px solid {p.edge};
    border-top: 1px solid rgba(255, 255, 255, 92);
    border-radius: 14px;
}}
QFrame#hudOverlay QLabel {{
    background: transparent;
}}
QDialog#palette {{
    background: {p.glass_strong};
    border: 1px solid {p.edge};
    border-radius: 12px;
}}
QDialog#palette QLineEdit {{
    background: {p.surface};
    border: 1px solid {p.accent_soft};
    border-radius: 8px;
    padding: 8px 12px;
    font-size: 14px;
}}
QDialog#palette QLineEdit:focus {{
    border: 1px solid {p.accent};
}}
QDialog#palette QListWidget {{
    background: transparent;
    border: 0;
}}
QLabel#kpi {{
    font-size: 28px;
    font-weight: 700;
    color: {p.accent_ink};
}}
QLabel#meta {{
    font-size: 12px;
    color: {p.muted};
}}
QLabel#micro {{
    font-size: 10px;
    color: {p.muted};
    font-weight: 600;
}}
QLabel#pill {{
    background: {p.accent_soft};
    color: {p.accent_ink};
    border: 1px solid rgba(255, 200, 71, 90);
    border-radius: 9px;
    padding: 2px 8px;
    font-size: 11px;
    font-weight: 600;
}}
QLabel#title {{
    font-size: 18px;
    font-weight: 600;
}}
QLabel#pct {{
    font-size: 12px;
    color: {p.muted};
}}
QCheckBox::indicator {{
    width: 14px;
    height: 14px;
    border: 1px solid {p.muted};
    border-radius: 3px;
    background: {p.surface};
}}
QCheckBox::indicator:checked {{
    background: {p.accent};
    border-color: {p.accent};
}}
QToolButton::menu-indicator {{
    image: none;
}}
QMenu {{
    background: {p.glass_strong};
    color: {p.text};
    border: 1px solid {p.edge};
    border-radius: 8px;
    padding: 4px;
}}
QMenu::item {{
    padding: 6px 16px;
    border-radius: 5px;
}}
QMenu::item:selected {{
    background: {p.elevated};
    color: {p.accent_ink};
}}
QMenu::separator {{
    height: 1px;
    background: {p.border};
    margin: 4px 8px;
}}
QDialog, QMessageBox {{
    background: {p.bg};
}}
QTabWidget::pane {{
    border: 0;
    border-top: 1px solid {p.border};
}}
QTabBar::tab {{
    background: transparent;
    color: {p.muted};
    padding: 8px 16px;
    border-bottom: 2px solid transparent;
}}
QTabBar::tab:hover {{
    color: {p.text};
}}
QTabBar::tab:selected {{
    color: {p.accent_ink};
    border-bottom: 2px solid {p.accent};
}}
QToolTip {{
    background: {p.glass_strong};
    color: {p.text};
    border: 1px solid {p.edge};
    border-radius: 4px;
    padding: 4px 6px;
}}
QStatusBar {{
    background: {p.bg};
    border-top: 1px solid {p.border};
    color: {p.muted};
}}
QStatusBar QLabel {{
    color: {p.muted};
}}
QScrollBar:vertical {{
    background: transparent;
    width: 6px;
    margin: 2px 0;
}}
QScrollBar::handle:vertical {{
    background: {p.border};
    border-radius: 3px;
    min-height: 24px;
}}
QScrollBar::handle:vertical:hover {{
    background: {p.muted};
}}
QScrollBar:horizontal {{
    background: transparent;
    height: 6px;
    margin: 0 2px;
}}
QScrollBar::handle:horizontal {{
    background: {p.border};
    border-radius: 3px;
    min-width: 24px;
}}
QScrollBar::handle:horizontal:hover {{
    background: {p.muted};
}}
QScrollBar::add-line, QScrollBar::sub-line,
QScrollBar::add-page, QScrollBar::sub-page {{
    background: transparent;
    height: 0;
    width: 0;
}}
"""


STYLESHEET = stylesheet(DARK)
