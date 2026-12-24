"""The desktop app's look: River.

Ink on white paper by day, lit water on deep ink by night. `stylesheet(palette)` styles every
widget from a palette. `set_mode()` picks the palette (auto follows the system), `current()` is the
active one, and the module-level colour names (`theme.TEXT`, `theme.BG`, ...) always read it.
"""

from dataclasses import dataclass
from pathlib import Path

FONTS = Path(__file__).with_name("fonts")
ICONS = Path(__file__).with_name("icons")
SANS = "Familjen Grotesk"  # weights 400, 500, 600 and 700
DISPLAY = SANS  # titles and big numbers: the same face, bold and tight


@dataclass(frozen=True)
class Palette:
    name: str
    bg: str
    surface: str  # a quiet patch: a hovered row, a picture still to come
    elevated: str  # a selected row, a track, a pressed button
    border: str
    text: str
    muted: str
    accent: str  # progress and the chosen thing
    accent_hover: str
    accent_soft: str
    on_accent: str
    accent_ink: str  # the accent as text
    success: str
    danger: str
    warning: str
    paper: str  # a pool of ink that holds something: menus, notices, the bar of choices
    on_paper: str
    veil: str  # a button lying on a picture, a hovered button
    veil_hover: str
    main: str  # the main action
    on_main: str
    main_hover: str
    pool: str  # a hovered or chosen line inside a pool
    faint: str  # text of what cannot be used, inside and outside a pool


DAY = Palette(
    "day",
    bg="#FFFFFF",
    surface="#F3F3F8",
    elevated="#E6E6EF",
    border="#C6C6D6",
    text="#14142B",
    muted="#5A5A72",
    accent="#2547F4",
    accent_hover="#1428C4",
    accent_soft="#DDE3FF",
    on_accent="#FFFFFF",
    accent_ink="#2547F4",
    success="#00674D",
    danger="#C4122F",
    warning="#7A4A00",
    paper="#1C1C3A",
    on_paper="#FFFFFF",
    veil="rgba(20, 20, 43, 18)",
    veil_hover="rgba(20, 20, 43, 32)",
    main="#14142B",
    on_main="#FFFFFF",
    main_hover="#33335C",
    pool="#34345E",
    faint="#8E8EA6",
)
NIGHT = Palette(
    "night",
    bg="#0B0B1C",
    surface="#161630",
    elevated="#24243F",
    border="#4A4A70",
    text="#F4F3FF",
    muted="#A9A8C6",
    accent="#7F97FF",
    accent_hover="#A3B4FF",
    accent_soft="#232B5E",
    on_accent="#0B0B1C",
    accent_ink="#A3B4FF",
    success="#5CCBA8",
    danger="#FF8593",
    warning="#FFC95C",
    paper="#24243F",
    on_paper="#F4F3FF",
    veil="rgba(244, 243, 255, 26)",
    veil_hover="rgba(244, 243, 255, 46)",
    main="#F4F3FF",
    on_main="#0B0B1C",
    main_hover="#FFFFFF",
    pool="#3B3B62",
    faint="#77769A",
)
DARK = NIGHT  # its name before there were two
MODES = ("auto", "light", "dark")
ROW_HEIGHT = 44
PROGRESS_HEIGHT = 6
MARGIN = 40  # the side margin of every page

# One ink per site, the same table and the same choice on the desktop and on Android.
INKS = (
    ("cobalt", "#2547F4"),
    ("coral", "#FF5A3C"),
    ("marigold", "#FFB60A"),
    ("jade", "#00A37A"),
    ("plum", "#8A2BC2"),
    ("magenta", "#E0218A"),
    ("sky", "#0093D6"),
    ("moss", "#5E8C00"),
)
# The same inks as pale, light, full and deep, chosen to print well over each other.
TONES = (
    ("#C9D3FF", "#7F97FF", "#2547F4", "#1428C4"),
    ("#FFD2C4", "#FF9A7D", "#FF5A3C", "#DB2D2A"),
    ("#FFE7AE", "#FFD05C", "#FFB60A", "#EE8A00"),
    ("#BDEBDB", "#5CCBA8", "#00A37A", "#007A62"),
    ("#E3CBF4", "#B983E0", "#8A2BC2", "#601A97"),
    ("#FFC9E4", "#F583BE", "#E0218A", "#AB0F64"),
    ("#C6EBFF", "#6CCBF7", "#0093D6", "#0068A3"),
    ("#DCEBB4", "#A3C44E", "#5E8C00", "#426400"),
)

_active = DAY
_NAMES = {
    "BG": "bg",
    "SURFACE": "surface",
    "ELEVATED": "elevated",
    "TEXT": "text",
    "MUTED": "muted",
    "ACCENT": "accent",
    "ACCENT_TEXT": "on_accent",
    "SUCCESS": "success",
    "DANGER": "danger",
    "WARNING": "warning",
}


def __getattr__(name: str) -> str:
    """`theme.TEXT` and the like: the colour in the active palette, never a stale copy."""
    if name in _NAMES:
        return getattr(_active, _NAMES[name])
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def ink_index(host: str) -> int:
    """Where a site stands in INKS: FNV-1a (32 bit) of its lowercase host without "www."."""
    name = (host or "").strip().lower().removeprefix("www.")
    value = 0x811C9DC5
    for byte in name.encode():
        value = ((value ^ byte) * 0x01000193) & 0xFFFFFFFF
    return value % len(INKS)


def ink_for(host: str) -> str:
    """The one ink of a site, as "#RRGGBB"."""
    return INKS[ink_index(host)][1]


def tones_for(host: str) -> tuple[str, str, str, str]:
    """A site's ink as four tones: pale, light, full and deep."""
    return TONES[ink_index(host)]


def _light(color: str) -> float:
    parts = [int(color[at : at + 2], 16) / 255 for at in (1, 3, 5)]
    parts = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in parts]
    return 0.2126 * parts[0] + 0.7152 * parts[1] + 0.0722 * parts[2]


def contrast(one: str, other: str) -> float:
    """The contrast ratio of two "#RRGGBB" colours, 1 to 21."""
    low, high = sorted((_light(one), _light(other)))
    return (high + 0.05) / (low + 0.05)


def on_ink(ink: str) -> str:
    """Black or white, whichever reads better on `ink`."""
    return "#FFFFFF" if contrast("#FFFFFF", ink) >= contrast(DAY.text, ink) else DAY.text


def pool_for(host: str) -> tuple[str, str]:
    """A ground in a site's ink for ordinary text, and the colour of that text."""
    ink = ink_for(host)
    on = on_ink(ink)
    while contrast(on, ink) < 4.5:  # a touch deeper or paler, until small words read well
        step = 0.96 if on == "#FFFFFF" else 1.04
        parts = (min(255, round(int(ink[at : at + 2], 16) * step)) for at in (1, 3, 5))
        ink = "#{:02X}{:02X}{:02X}".format(*parts)
    return ink, on


def load_fonts() -> None:
    """Make the bundled typeface available to the stylesheet. Needs a running QApplication."""
    from PySide6.QtGui import QFontDatabase

    if not getattr(load_fonts, "done", False):
        load_fonts.done = True
        for file in sorted(FONTS.glob("*.ttf")):
            QFontDatabase.addApplicationFont(str(file))


def current() -> Palette:
    """The active palette."""
    return _active


def resolve(mode: str) -> Palette:
    """The palette of a theme setting; "auto" (and anything unknown) asks the system."""
    if mode in ("light", "dark"):
        return DAY if mode == "light" else NIGHT
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QGuiApplication

    app = QGuiApplication.instance()
    dark = app is not None and app.styleHints().colorScheme() == Qt.ColorScheme.Dark
    return NIGHT if dark else DAY


def set_mode(mode: str) -> Palette:
    """Make the palette of a theme setting the active one and return it."""
    global _active
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QGuiApplication

    app = QGuiApplication.instance()
    if app is not None and app.property("_grabbit_mode") != mode:
        app.setProperty("_grabbit_mode", mode)
        Scheme = Qt.ColorScheme  # the title bar and the system's own dialogs follow too
        app.styleHints().setColorScheme(
            {"light": Scheme.Light, "dark": Scheme.Dark}.get(mode, Scheme.Unknown)
        )
    _active = resolve(mode)
    return _active


def still() -> bool:
    """Whether the system asks for less motion: then nothing travels, sways or fades."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QGuiApplication

    app = QGuiApplication.instance()
    if app is None:
        return True
    style = app.styleHints()  # held: PySide frees what hangs on it with it
    try:
        return style.accessibility().motionPreference() == Qt.MotionPreference.ReducedMotion
    except (AttributeError, RuntimeError):  # an older Qt does not know
        return False


def status_color(status: str, palette: Palette | None = None) -> str:
    p = palette or _active
    return {
        "done": p.success,
        "failed": p.danger,
        "paused": p.warning,
        "running": p.accent_ink,
        "queued": p.muted,
        "cancelled": p.muted,
    }.get(status, p.muted)


def status_tone(status: str) -> str:
    """The meaning of a download's status, for set_tone()."""
    return {
        "done": "success",
        "failed": "danger",
        "paused": "warning",
        "running": "accent",
    }.get(status, "muted")


def set_tone(widget, tone: str = "") -> None:
    """Give a label a meaning ("danger", "warning", "success", "accent", "muted" or none).

    The stylesheet knows the colour, so it stays right when day turns to night."""
    if (widget.property("tone") or "") != tone:
        widget.setProperty("tone", tone)
        widget.style().unpolish(widget)
        widget.style().polish(widget)


def stylesheet(p: Palette) -> str:
    def icon(name: str) -> str:  # drawn in dark ink ("-ink") or in light ink
        return f'url("{(ICONS / name).as_posix()}")'

    arrow = "-ink" if p.name == "day" else ""
    tick = "" if p.name == "day" else "-ink"
    return f"""
* {{
    font-family: "{SANS}";
    font-size: 15px;
    font-weight: 500;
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
    font-weight: 700;
    font-size: 20px;
    letter-spacing: -0.4px;
}}
QLabel#title {{
    font-weight: 700;
    font-size: 44px;
    letter-spacing: -1.3px;
}}
QLabel#section {{
    font-weight: 700;
    font-size: 24px;
    letter-spacing: -0.5px;
}}
QLabel#kpi {{
    font-weight: 700;
    font-size: 32px;
    letter-spacing: -1px;
}}
QLabel#strong, QLabel#pill {{
    font-weight: 700;
}}
QLabel#meta, QLabel#micro, QLabel#pct {{
    font-size: 14px;
    color: {p.muted};
}}
QLabel#error, QLabel[tone="danger"], QLabel#meta[tone="danger"] {{
    color: {p.danger};
    font-weight: 600;
}}
QLabel[tone="warning"], QLabel#meta[tone="warning"] {{
    color: {p.warning};
    font-weight: 600;
}}
QLabel[tone="accent"] {{
    color: {p.accent_ink};
}}
QLabel[tone="success"], QLabel#meta[tone="success"] {{
    color: {p.success};
    font-weight: 600;
}}
QLabel[tone="muted"] {{
    color: {p.muted};
}}

QPushButton, QToolButton {{
    background: transparent;
    color: {p.text};
    border: 2px solid {p.text};
    border-radius: 19px;
    padding: 0 16px;
    min-height: 34px;
    font-weight: 600;
}}
QToolButton::menu-indicator, QPushButton::menu-indicator {{
    image: none;
    width: 0;
}}
QPushButton:hover, QToolButton:hover {{
    background: {p.veil};
}}
QPushButton:pressed, QToolButton:pressed {{
    background: {p.veil_hover};
}}
QPushButton:default, QPushButton#accentBtn {{
    background: {p.main};
    border-color: {p.main};
    color: {p.on_main};
}}
QPushButton:default:hover, QPushButton#accentBtn:hover {{
    background: {p.main_hover};
    border-color: {p.main_hover};
}}
QPushButton#dangerBtn {{
    color: {p.danger};
    border-color: {p.danger};
}}
QPushButton#ghostBtn {{
    border-color: transparent;
    padding: 0 10px;
}}
QPushButton#square, QToolButton#square {{
    border-color: transparent;
    padding: 0;
    min-width: 34px;
    max-width: 34px;
}}
QPushButton:disabled, QToolButton:disabled {{
    color: {p.faint};
    border-color: {p.elevated};
}}
QPushButton#ghostBtn:disabled, QPushButton#square:disabled, QToolButton#square:disabled {{
    border-color: transparent;
}}
QPushButton#chip {{
    border-color: transparent;
    padding: 0 12px;
}}
QPushButton#chip:checked {{
    background: {p.main};
    border-color: {p.main};
    color: {p.on_main};
}}
QFrame#segmented {{
    background: transparent;
}}
QPushButton#nav {{
    border: 0;
    border-bottom: 3px solid transparent;
    border-radius: 0;
    padding: 0 12px;
    min-height: 40px;
    color: {p.muted};
}}
QPushButton#nav:hover {{
    background: transparent;
    color: {p.text};
}}
QPushButton#nav:checked {{
    border-bottom: 3px solid {p.text};
    color: {p.text};
}}
QPushButton:focus, QToolButton:focus, QCheckBox:focus {{
    border: 2px solid {p.accent};
}}
QPushButton#accentBtn:focus, QPushButton#dangerBtn:focus, QPushButton#ghostBtn:focus,
QPushButton#square:focus, QToolButton#square:focus, QPushButton#chip:focus,
QPushButton#chip:checked:focus {{
    border-color: {p.accent};
}}
QCheckBox:focus {{
    border-radius: 8px;
}}
QPushButton#nav:focus {{
    border: 0;
    border-bottom: 3px solid {p.accent};
}}
QPushButton#accentBtn:disabled, QPushButton:default:disabled {{
    background: {p.elevated};
    border-color: {p.elevated};
    color: {p.faint};
}}
QPushButton[tight="true"], QToolButton[tight="true"] {{
    padding: 0 10px;
}}
QPushButton#chip[tight="true"] {{
    padding: 0 6px;
    min-width: 28px;
}}
QPushButton#nav[tight="true"] {{
    padding: 0 7px;
}}

QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox {{
    background: transparent;
    color: {p.text};
    border: 0;
    border-bottom: 2px solid {p.text};
    border-radius: 0;
    padding: 0 2px;
    min-height: 36px;
    font-weight: 600;
    selection-background-color: {p.accent};
    selection-color: {p.on_accent};
}}
QPlainTextEdit, QTextEdit {{
    background: {p.surface};
    color: {p.text};
    border: 0;
    border-bottom: 2px solid {p.text};
    padding: 8px 12px;
    selection-background-color: {p.accent};
    selection-color: {p.on_accent};
}}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus,
QPlainTextEdit:focus, QTextEdit:focus {{
    border-bottom: 3px solid {p.accent};
}}
QLineEdit:disabled, QComboBox:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled {{
    color: {p.faint};
    border-bottom-color: {p.border};
}}
QLineEdit QToolButton {{
    background: transparent;
    border: 0;
    padding: 0;
    min-height: 0;
}}
QTableWidget QLineEdit, QTableWidget QComboBox, QTableWidget QSpinBox,
QTableWidget QDoubleSpinBox {{
    min-height: 32px;
    border-bottom-color: {p.border};
}}
QComboBox::drop-down {{
    border: 0;
    width: 22px;
}}
QComboBox::down-arrow {{
    image: {icon(f"down{arrow}.png")};
    width: 12px;
    height: 12px;
}}
QSpinBox::up-button, QDoubleSpinBox::up-button, QSpinBox::down-button,
QDoubleSpinBox::down-button {{
    border: 0;
    background: transparent;
    width: 22px;
}}
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow {{
    image: {icon(f"up{arrow}.png")};
    width: 11px;
    height: 11px;
}}
QSpinBox::down-arrow, QDoubleSpinBox::down-arrow {{
    image: {icon(f"down{arrow}.png")};
    width: 11px;
    height: 11px;
}}
QComboBox {{
    combobox-popup: 0;
}}
QComboBox QAbstractItemView {{
    background: {p.paper};
    color: {p.on_paper};
    border: 0;
    outline: 0;
    padding: 6px 0;
    selection-background-color: {p.pool};
    selection-color: {p.on_paper};
}}
QComboBox QAbstractItemView::item {{
    color: {p.on_paper};
    min-height: 34px;
    padding: 0 6px;
    border: 0;
}}
QComboBox QAbstractItemView::item:hover, QComboBox QAbstractItemView::item:selected {{
    background: {p.pool};
    color: {p.on_paper};
}}
QComboBox QAbstractItemView QScrollBar::handle {{
    background: {p.faint};
}}
QCheckBox {{
    spacing: 10px;
    border: 2px solid transparent;
    min-height: 32px;
    font-weight: 600;
}}
QCheckBox::indicator, QTableWidget::indicator, QListWidget::indicator {{
    width: 18px;
    height: 18px;
    border: 2px solid {p.text};
    border-radius: 11px;
    background: transparent;
}}
QCheckBox::indicator:checked, QTableWidget::indicator:checked, QListWidget::indicator:checked {{
    background: {p.main};
    image: {icon(f"check{tick}.png")};
}}
QCheckBox::indicator:disabled {{
    border-color: {p.border};
}}
QCheckBox:disabled {{
    color: {p.faint};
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
    padding: 8px 12px;
    border-radius: 12px;
}}
QListWidget::item:hover {{
    background: {p.surface};
}}
QListWidget::item:selected {{
    background: {p.elevated};
    color: {p.text};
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
    font-weight: 500;
}}
QProgressBar {{
    background: {p.elevated};
    border: 0;
    border-radius: {PROGRESS_HEIGHT // 2}px;
    color: transparent;
    min-height: {PROGRESS_HEIGHT}px;
    max-height: {PROGRESS_HEIGHT}px;
}}
QProgressBar::chunk {{
    background: {p.accent};
    border-radius: {PROGRESS_HEIGHT // 2}px;
}}

QWidget#lit QLabel {{
    color: #FFFFFF;
}}
QWidget#lit QPushButton {{
    color: #FFFFFF;
    border-color: #FFFFFF;
}}
QWidget#lit QPushButton:hover {{
    background: rgba(255, 255, 255, 40);
}}
QWidget#lit QProgressBar {{
    background: rgba(255, 255, 255, 70);
}}
QWidget#lit QProgressBar::chunk {{
    background: #FFFFFF;
}}
QFrame#inspector {{
    background: {p.surface};
}}
QWidget#film {{
    background: {p.bg};
}}
QFrame#pasteBox {{
    background: transparent;
    border-bottom: 3px solid {p.text};
}}
QFrame#pasteBox QLabel {{
    font-weight: 700;
}}
QFrame#pasteBox QLineEdit {{
    border: 0;
    padding: 0;
    font-size: 20px;
}}
QFrame#tray {{
    background: {p.paper};
}}
QFrame#tray QLabel, QFrame#tray QCheckBox {{
    color: {p.on_paper};
}}
QFrame#tray QPushButton {{
    color: {p.on_paper};
    border-color: {p.on_paper};
}}
QFrame#tray QPushButton:hover {{
    background: {p.pool};
}}
QFrame#tray QPushButton#accentBtn, QFrame#tray QPushButton:default {{
    background: {p.on_paper};
    border-color: {p.on_paper};
    color: {p.paper};
}}
QFrame#tray QPushButton:disabled, QFrame#tray QPushButton#accentBtn:disabled {{
    background: transparent;
    border-color: {p.pool};
    color: {p.faint};
}}
QFrame#tray QPushButton:focus, QFrame#tray QPushButton#accentBtn:focus {{
    border-color: #A3B4FF;
}}
QFrame#tray QComboBox {{
    color: {p.on_paper};
    border-bottom-color: {p.on_paper};
}}
QFrame#tray QComboBox::down-arrow {{
    image: {icon("down.png")};
}}
QFrame#tray QCheckBox::indicator {{
    border-color: {p.on_paper};
}}
QFrame#tray QCheckBox::indicator:checked {{
    background: {p.on_paper};
    image: {icon("check-ink.png")};
}}
QFrame#tray QLabel#total {{
    font-size: 20px;
    font-weight: 700;
}}

QDialog QLabel#section {{
    font-size: 26px;
}}
QMessageBox QLabel, QInputDialog QLabel {{
    font-size: 16px;
    padding: 8px 6px;
}}
QMessageBox QPushButton, QDialogButtonBox QPushButton {{
    min-width: 92px;
}}
QDialog#palette QListWidget::item:selected {{
    background: {p.main};
    color: {p.on_main};
}}

QMenu {{
    background: {p.paper};
    color: {p.on_paper};
    border: 0;
    padding: 8px;
}}
QMenu::item {{
    padding: 9px 18px;
    border-radius: 17px;
}}
QMenu::item:selected {{
    background: {p.pool};
}}
QMenu::item:disabled {{
    color: {p.faint};
}}
QMenu::separator {{
    height: 1px;
    background: {p.pool};
    margin: 6px 18px;
}}
QLabel#toast {{
    background: {p.paper};
    color: {p.on_paper};
    border-radius: 20px;
    padding: 12px 22px;
    font-weight: 600;
}}
QToolTip {{
    background: {p.paper};
    color: {p.on_paper};
    border: 0;
    padding: 6px 10px;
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
    padding: 9px 14px;
    margin: 2px 4px 2px 0;
    border: 0;
    border-radius: 19px;
    font-weight: 600;
}}
QTabBar::tab:hover {{
    color: {p.text};
}}
QTabBar::tab:selected {{
    background: {p.main};
    color: {p.on_main};
}}
QScrollBar:vertical {{
    background: transparent;
    width: 12px;
}}
QScrollBar:horizontal {{
    background: transparent;
    height: 12px;
}}
QScrollBar::handle {{
    background: {p.border};
    border-radius: 4px;
    margin: 2px;
    min-height: 34px;
    min-width: 34px;
}}
QScrollBar::handle:hover {{
    background: {p.text};
}}
QAbstractScrollArea::corner {{
    background: transparent;
    border: 0;
}}
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{
    background: transparent;
    width: 0;
    height: 0;
}}
"""
