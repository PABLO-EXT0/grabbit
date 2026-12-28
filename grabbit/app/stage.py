"""The Now page: the living river (river/), what it is told, and what it asks for; and the shore
above it: the link field, the way between Waiting, Now and Library, and the settings button."""

from __future__ import annotations

import logging
import math
import os
import time
from functools import lru_cache
from pathlib import Path

from PySide6.QtCore import (
    QEvent,
    QPoint,
    QPointF,
    QRect,
    QRectF,
    QSize,
    Qt,
    QTimer,
    QUrl,
    QVariantAnimation,
    Signal,
)
from PySide6.QtGui import (
    QColor,
    QCursor,
    QFont,
    QFontMetricsF,
    QGuiApplication,
    QIcon,
    QImage,
    QKeySequence,
    QOffscreenSurface,
    QOpenGLContext,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QRegion,
)
from PySide6.QtQuick import QQuickWindow, QSGRendererInterface
from PySide6.QtQuickWidgets import QQuickWidget
from PySide6.QtWidgets import QLabel, QLineEdit, QPushButton, QVBoxLayout, QWidget

from grabbit import __version__

from . import art, theme
from .river import bridge
from .river.course import Course

ICONS = Path(__file__).with_name("icons")
SWITCH = "GRABBIT_RIVER"  # "still" draws without the graphics card, "alive" always with it
STARTING = "river/starting"  # set while the graphics card is asked for the first picture
LIVE_MS = 120  # how often a limit that is being dragged is really set
RETRY_MS = 30_000  # after running water proved too slow, it is tried again
RETRY_MOST_MS = 600_000
RETRY_SOON_S = 60  # failing within this long of a retry doubles the next pause
CALM_MS = 5_000  # after the window changes, its frames are slow for reasons of their own
# The radius of a quality's drop beside the biggest one: the root of its usual size
DROPS = {-1: 1.0, 2160: 1.0, 1440: 0.77, 1080: 0.6, 720: 0.44, 480: 0.32, 360: 0.24, 0: 0.16}

log = logging.getLogger(__name__)


@lru_cache(maxsize=32)
def icon(name: str) -> QIcon:
    return QIcon(str(ICONS / f"{name}.png"))


class FileMap(QWidget):
    """The whole file as one line: each connection fills its own part."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(9)
        self.filled: tuple[art.Run, ...] = ()
        self.marks: tuple[float, ...] = ()
        self.setAccessibleName("Parts of the file")

    def show_parts(self, filled: tuple[art.Run, ...], marks: tuple[float, ...]) -> None:
        if (filled, marks) != (self.filled, self.marks):
            self.filled, self.marks = filled, marks
            self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        width, height = self.width(), self.height()
        edges = [0.0, *self.marks, 1.0]
        # Many short parts would leave more gap than line.
        gap = 4 if width / len(edges) > 24 else 1
        for left, right in zip(edges, edges[1:], strict=False):
            box = QRectF(left * width, 0, max(1.0, (right - left) * width - gap), height)
            painter.fillRect(box, QColor(255, 255, 255, 62))
            for start, stop in self.filled:
                part = QRectF(start * width, 0, (stop - start) * width, height).intersected(box)
                if part.width() > 0:
                    painter.fillRect(part, QColor(theme.ACCENT))


# --- how it can be drawn


def _opengl_works() -> bool:
    context, surface = QOpenGLContext(), QOffscreenSurface()
    if not context.create():
        return False
    surface.setFormat(context.format())
    surface.create()
    works = surface.isValid() and context.makeCurrent(surface)
    if works:
        context.doneCurrent()
    return bool(works)


def choose_graphics(store) -> bool:
    """Whether the graphics card draws the river. Asked once, before the first picture.

    Without OpenGL (Windows and macOS have their own ways, which fall back by themselves), and
    after a start that a driver did not survive, Qt draws it without the card."""
    known = getattr(choose_graphics, "alive", None)
    if known is not None:
        return known
    wish = os.environ.get(SWITCH, "")
    platform = QGuiApplication.platformName()
    alive = platform not in ("offscreen", "minimal") and wish != "still"
    if alive and wish != "alive":
        if str(store.value(STARTING, "")) == __version__:
            log.warning("the river did not get as far as its first picture last time")
            alive = False  # until the next version
        elif platform not in ("windows", "cocoa"):
            alive = _opengl_works()
    if not alive:
        QQuickWindow.setGraphicsApi(QSGRendererInterface.GraphicsApi.Software)
    choose_graphics.alive = alive
    log.info("the river is drawn %s the graphics card", "with" if alive else "without")
    return alive


class NowPage(QWidget):
    """The river. It loads when it is first looked at and stands still when nobody looks."""

    toggle = Signal(int)
    menu = Signal(int, QPoint)
    first = Signal(int)
    move = Signal(int, int)  # a waiting download, and its new place in line from 0
    remove = Signal(int)
    clear = Signal()  # everything that waits
    shuffle = Signal()  # ...to be put in a random order
    library = Signal()
    listing = Signal()  # the plain list is wanted
    to_link = Signal(str)  # the link field is wanted; with this text if there is any
    dropped = Signal()  # never mind the typed links
    submitted = Signal()
    picked = Signal(int)  # a quality for the typed links: -1 best, 0 audio, or a height
    options = Signal()
    playlist = Signal()
    looked = Signal(int)  # the download looked at closely, 0 for none
    wanted = Signal(tuple)  # the downloads on the page
    travelled = Signal(float)  # where the page is: 0 Waiting, 1 Now
    answered = Signal(str)
    trouble = Signal(str)  # it cannot be shown at all

    def __init__(self, service, pictures, parent=None):
        super().__init__(parent)
        self.service = service
        self.course = Course(service, pictures)
        self.line = bridge.WaitingLine(self)
        self.line.course = self.course
        self.river = bridge.River(self.line, self)
        self.river.asked.connect(self._asked)
        self.glass: QQuickWidget | None = None
        self._loaded = False
        self.prints: bridge.Prints | None = None
        self.state: dict = {}
        self.found: dict = {}
        self.warnings: list[str] = []
        self._trusted = False  # the graphics card has drawn a first picture
        self._limit: int | None = None  # dragged, not set yet
        self._broken = False  # a shader failed: the water stays still
        self._revived = -math.inf  # when running water was last tried again
        self._wait = RETRY_MS
        self._retry = QTimer(self)
        self._retry.setSingleShot(True)
        self._retry.timeout.connect(self._revive)
        self._covered = False  # something lies over the river
        self._calm = QTimer(self)
        self._calm.setSingleShot(True)
        self._calm.setInterval(CALM_MS)
        self._calm.timeout.connect(self._judge)
        self._live = QTimer(self)
        self._live.setSingleShot(True)
        self._live.setInterval(LIVE_MS)
        self._live.timeout.connect(self._set_limit)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName("Now")
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        QGuiApplication.instance().applicationStateChanged.connect(self._wake)

    # --- its life

    def load(self) -> None:
        """Make the river. Called just before the window shows: added to one that is on screen
        already, a widget drawn by the graphics card makes the whole window blink."""
        if self._loaded:
            return
        self._loaded = True
        store = self.service.settings.store
        alive = choose_graphics(store)
        if alive:
            store.setValue(STARTING, __version__)
            store.sync()
        bridge.register()
        self.river.gpu = alive
        self.river.set_look()
        self.river.ratio = self.devicePixelRatioF()
        self.glass = glass = QQuickWidget(self)
        glass.setResizeMode(QQuickWidget.ResizeMode.SizeRootObjectToView)
        glass.setClearColor(QColor(theme.BG))
        glass.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        glass.engine().warnings.connect(self._warned)
        glass.sceneGraphError.connect(self._no_scene)
        glass.quickWindow().afterRendering.connect(self._drawn)
        self.prints = bridge.Prints(self.course)
        self.prints.jobs = {job.id: job for job in self.service.jobs()}
        glass.engine().addImageProvider("river", self.prints)
        glass.setInitialProperties({"river": self.river})
        self.layout().addWidget(glass)
        self.setFocusProxy(glass)
        glass.setSource(QUrl.fromLocalFile(str(bridge.QML / "River.qml")))
        if glass.status() == QQuickWidget.Status.Error:
            for error in glass.errors():
                log.error("%s", error.toString())
                self.warnings.append(error.toString())
            self.trouble.emit("The river could not be loaded.")

    def _drawn(self) -> None:
        """The first picture is there: the graphics card can be trusted."""
        if self._trusted:
            return
        self._trusted = True
        store = self.service.settings.store
        if choose_graphics.alive and store.contains(STARTING):
            store.remove(STARTING)

    def _warned(self, warnings) -> None:
        for warning in warnings:
            text = warning.toString()
            log.warning("%s", text)
            self.warnings.append(text)
        del self.warnings[:-50]

    def _no_scene(self, error, message: str) -> None:
        log.error("no graphics for the river: %s", message)  # the mark stays: still next time
        self.trouble.emit("This computer cannot draw the river. Here is the list instead.")

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self.load()
        self.window().installEventFilter(self)
        self.hold()
        self._wake()

    def hideEvent(self, event) -> None:
        super().hideEvent(event)
        self._wake()

    def cover(self, covered: bool) -> None:
        """Something lies over the river, or no longer does."""
        self._covered = covered
        self.hold()

    def hold(self) -> None:
        """Do not judge the graphics card for a while: a window that is opening, moving, covered
        or behind a dialog is drawn slowly by any card."""
        self.river.judged = False
        self._calm.start()

    def _judge(self) -> None:
        if self._covered or QGuiApplication.modalWindow() is not None:
            self._calm.start()  # look again later
        else:
            self.river.judged = True

    def eventFilter(self, watched, event) -> bool:
        if event.type() in (
            QEvent.Type.Resize,
            QEvent.Type.WindowActivate,
            QEvent.Type.WindowDeactivate,
            QEvent.Type.WindowBlocked,
            QEvent.Type.WindowUnblocked,
            QEvent.Type.WindowStateChange,
        ):
            self.hold()
        if event.type() in (QEvent.Type.WindowStateChange, QEvent.Type.Show, QEvent.Type.Hide):
            self._wake()
        elif event.type() == QEvent.Type.DevicePixelRatioChange:
            self.river.ratio = self.devicePixelRatioF()
        return super().eventFilter(watched, event)

    def _wake(self, *_) -> None:
        """Run the water only while somebody can see it."""
        Active = Qt.ApplicationState.ApplicationActive
        awake = (
            (self.isVisible() or (self.glass is not None and self.glass.isVisible()))
            and not self.window().isMinimized()
            and QGuiApplication.applicationState() == Active
        )
        if self.river.awake and not awake:
            self.river.hidden.emit()
        self.river.awake = awake

    def shut(self) -> None:
        """The window closes for good."""
        self._retry.stop()
        QGuiApplication.instance().applicationStateChanged.disconnect(self._wake)
        self.course.save()
        if self.glass is not None:
            self._drawn()  # it ends in good order: no driver took it down
            self.river.awake = False
            self.glass.setSource(QUrl())

    def keyPressEvent(self, event) -> None:
        if event.matches(QKeySequence.StandardKey.Paste):
            self.to_link.emit(QGuiApplication.clipboard().text())
        else:
            super().keyPressEvent(event)

    # --- what is true

    def set_look(self) -> None:
        self.river.set_look()
        if self.glass is not None:
            self.glass.setClearColor(QColor(theme.BG))

    def show_state(self, jobs, events) -> None:
        self.river.motion = not theme.still()
        if self.prints is not None:
            self.prints.jobs = {job.id: job for job in jobs}
        self.state = self.course.state(jobs, events)
        if self._limit is not None:  # the hand on the banks knows better
            self.state["limit"] = self._limit
        self.line.show(self.course.held, self.course.line)
        self.river.set_state(self.state)

    def look_at(self, job_id: int) -> None:
        """Bring one download close (0: let go of it)."""
        self.course.closer_id = job_id
        self.river.closerAsked.emit(job_id)

    def go(self, place: int) -> None:
        self.river.placeAsked.emit(place)

    def note(self, text: str, act: str = "", key: str = "") -> None:
        """A small note over the water; pressing `act` comes back as `answered(key)`."""
        self.river.noteAsked.emit(text, act, key)

    def show_links(self, found: dict) -> None:
        """What the links in the field are; empty when there are none."""
        self.found = found
        self.river.set_found(found)

    def qualities(self, choices, heights=()) -> list[dict]:
        """The drops of the add sheet; with `heights`, only what the page really has."""
        if heights:
            known = dict((value, label) for label, value in choices)
            values = [-1, *sorted(heights, reverse=True), 0]
            choices = [(known.get(value, f"{value}p"), value) for value in values]
        top = max((height for height in heights), default=2160)
        found = []
        for label, value in choices:
            share = DROPS.get(value) or min(1.0, max(0.16, value / 2160))
            if value > 0:
                share = min(1.0, share / (DROPS.get(top) or max(0.16, top / 2160)))
            found.append({"value": value, "label": label, "share": round(share, 3)})
        return found

    # --- what the hands ask for

    def _asked(self, name: str, args: tuple) -> None:
        getattr(self, f"_on_{name}")(*args)

    def _on_toggle(self, job_id: int) -> None:
        self.toggle.emit(job_id)

    def _on_first(self, job_id: int) -> None:
        self.first.emit(job_id)

    def _on_move(self, job_id: int, place: int) -> None:
        self.move.emit(job_id, place)

    def _on_menu(self, job_id: int) -> None:
        self.menu.emit(job_id, QCursor.pos())

    def _on_remove(self, job_id: int) -> None:
        self.remove.emit(job_id)

    def _on_shuffle(self) -> None:
        self.shuffle.emit()

    def _on_clear(self) -> None:
        self.clear.emit()

    def _on_closer(self, job_id: int) -> None:
        self.course.closer_id = job_id
        self.looked.emit(job_id)

    def _on_shown(self, ids: tuple) -> None:
        self.course.shown = set(ids)
        self.wanted.emit(ids)

    def _on_travelled(self, along: float) -> None:
        self.travelled.emit(along)

    def _on_landed(self) -> None:
        self.answered.emit("landed")

    def _on_library(self) -> None:
        self.library.emit()

    def _on_list(self) -> None:
        self.listing.emit()

    def _on_link(self) -> None:
        self.to_link.emit("")

    def _on_forget(self) -> None:
        self.dropped.emit()

    def _on_pick(self, height: int) -> None:
        self.picked.emit(height)

    def _on_take(self) -> None:
        self.submitted.emit()

    def _on_playlist(self) -> None:
        self.playlist.emit()

    def _on_options(self) -> None:
        self.options.emit()

    def _on_answer(self, key: str) -> None:
        self.answered.emit(key)

    def _on_broken(self, message: str) -> None:
        log.error("a shader failed, the water stands still from now on: %s", message)
        self._broken = True
        self.river.gpu = False

    def _on_too_slow(self) -> None:
        if os.environ.get(SWITCH) != "alive" and self.river.gpu:
            log.warning("the graphics card is too slow for running water, for now")
            self.river.gpu = False
            # failing again soon after a retry: leave a longer pause before the next one
            soon = time.monotonic() - self._revived < RETRY_SOON_S
            self._wait = min(RETRY_MOST_MS, self._wait * 2) if soon else RETRY_MS
            self._retry.start(self._wait)

    def _revive(self) -> None:
        """Try running water again: what slowed it down has often passed."""
        if self._broken:
            return
        if not self.river.awake:  # nobody looks, so nothing could be measured
            self._retry.start(RETRY_MS)
            return
        self._revived = time.monotonic()
        self.river.gpu = True

    # the speed

    def _on_pace(self, name: str) -> None:
        manager = self.service.manager
        if name == "full" and manager.settings.profile().limit:
            manager.set_speed_limit(0)  # the profile would still hold it back
        else:
            manager.set_speed_preset(name)
        self._changed()

    def _on_limit(self, limit: int, name: str, final: bool) -> None:
        if name:
            self._limit = None
            self._live.stop()
            if self.service.manager.speed_limit != limit or not limit:
                self._on_pace(name)
            return
        self._limit = limit
        if final:
            self._on_limit_done()
        elif not self._live.isActive():
            self._live.start()

    def _set_limit(self) -> None:
        if self._limit is not None:
            self.service.manager.set_speed_limit(self._limit)

    def _on_limit_done(self) -> None:
        self._live.stop()
        self._set_limit()
        self._limit = None
        self._changed()

    def _on_cap(self, job_id: int, limit: int) -> None:
        try:
            self.service.manager.set_job_limit(job_id, limit)
        except (KeyError, ValueError):  # it ended while it was held
            return

    def _changed(self) -> None:
        self.answered.emit("refresh")


# --- the shore


class LinkField(QLineEdit):
    """Where new water comes from."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("source")
        self.setPlaceholderText("Paste a link")
        self.setAccessibleName("Link")

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        if self.text() or self.hasFocus() or self.width() < 200:
            return
        painter = QPainter(self)  # the key that leads here
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        box = QRectF(self.width() - 30, (self.height() - 24) / 2 - 1, 22, 23)
        painter.setPen(QPen(QColor(theme.MUTED), 1.5))
        painter.drawRoundedRect(box, 6, 6)
        font = QFont(theme.SANS)
        font.setPixelSize(13)
        painter.setFont(font)
        painter.drawText(box, Qt.AlignmentFlag.AlignCenter, "/")


class _Stop(QPushButton):
    """One place on the river line, with its count."""

    def __init__(self, name: str, parent):
        super().__init__(name, parent)
        self.setObjectName("stop")
        self.name, self.count = name, ""
        self.setCheckable(True)
        self.setAutoExclusive(False)
        self.setAutoDefault(False)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def set_count(self, count: str) -> None:
        if count != self.count:
            self.count = count
            self.setAccessibleName(f"{self.name} {count}".strip())
            self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        font = QFont(theme.SANS)
        font.setPixelSize(13 if self.width() < 90 else 15)
        font.setWeight(QFont.Weight.DemiBold)
        metrics = QFontMetricsF(font)
        painter.setFont(font)
        gap = 5 if self.count else 0
        count = self.count
        name, more = metrics.horizontalAdvance(self.name), metrics.horizontalAdvance(count)
        if name + gap + more > self.width():
            count, more, gap = "", 0, 0
        x = (self.width() - name - gap - more) / 2
        y = self.height() - 6
        painter.setPen(QColor(theme.TEXT))
        painter.drawText(QPointF(x, y), self.name)
        painter.setPen(QColor(theme.MUTED))
        painter.drawText(QPointF(x + name + gap, y), count)
        if self.hasFocus():
            painter.setPen(QPen(QColor(theme.TEXT), 2))
            wide = name + gap + more + 12
            painter.drawRoundedRect(QRectF(x - 6, y - 16, wide, 21), 7, 7)


class RiverLine(QWidget):
    """The river drawn small, with its three places and a drop that shows where you are."""

    PLACES = (("waiting", "Waiting"), ("downloads", "Now"), ("history", "Library"))
    chosen = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.stops = {key: _Stop(name, self) for key, name in self.PLACES}
        for key, stop in self.stops.items():
            stop.setProperty("place", key)
            stop.clicked.connect(self._clicked)
        self.along: float | None = 1.0  # 0, 1, 2; None: at none of the three
        self._way = QVariantAnimation(self)
        self._way.setDuration(420)
        self._way.valueChanged.connect(self._float)

    def _clicked(self) -> None:
        self.chosen.emit(self.sender().property("place"))

    def _float(self, value) -> None:
        self.set_along(value)

    def set_along(self, along: float | None) -> None:
        if along != self.along:
            self.along = along
            for at, stop in enumerate(self.stops.values()):
                stop.setChecked(along is not None and round(along) == at)
            self.update()

    def snap(self, along: float | None) -> None:
        """Stop an in-flight transition and synchronously select one place."""
        self._way.stop()
        self.along = None if along is None else float(along)
        for at, stop in enumerate(self.stops.values()):
            stop.setChecked(along is not None and round(along) == at)
        self.update()

    def travel(self, to: float) -> None:
        """Float there by itself."""
        if theme.still() or not self.isVisible() or self.along is None:
            self._way.stop()
            self.set_along(to)
        elif self._way.endValue() != to or self._way.state() != self._way.State.Running:
            self._way.stop()
            self._way.setStartValue(float(self.along))
            self._way.setEndValue(float(to))
            self._way.start()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        third = self.width() / 3
        for at, stop in enumerate(self.stops.values()):
            stop.setGeometry(QRect(round(at * third), 0, round(third), self.height()))

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        ink = QColor(theme.TEXT)
        third, y0 = self.width() / 3, max(18.0, (self.height() - 26) * 0.46)

        def height(x: float) -> float:
            return y0 + 4.2 * math.sin(x * 0.052) + 2 * math.sin(x * 0.021 + 1)

        start, end = third / 2, self.width() - third / 2
        path = QPainterPath(QPointF(start, height(start)))
        x = start
        while x < end:
            x = min(end, x + 4)
            path.lineTo(x, height(x))
        pen = QPen(ink, 3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        painter.drawPath(path)
        painter.setBrush(QColor(theme.BG))
        for at in range(3):
            x = start + at * third
            painter.drawEllipse(QPointF(x, height(x)), 5.5, 5.5)
        if self.along is not None:
            x = start + max(-0.1, min(2.1, self.along)) * third
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(ink)
            painter.drawEllipse(QPointF(x, height(x)), 10.5, 10.5)


class Shore(QWidget):
    """What stands over every page: the link field, the river line and two buttons. It is laid
    out by hand, like the river under it, and lets the mouse through between its parts."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.brand = QLabel("Grabbit", self)
        self.brand.setObjectName("wordmark")
        self.link = LinkField(self)
        self.line = RiverLine(self)
        self.all_btn = QPushButton("Pause all", self)
        self.tune = QPushButton(self)
        self.tune.setObjectName("square")
        self.tune.setAccessibleName("Everything else")
        self.tune.setToolTip("Playlists, sites, schedule, settings and the rest")
        for each in (self.all_btn, self.tune):
            each.setAutoDefault(False)
            each.setCursor(Qt.CursorShape.PointingHandCursor)
        self._small, self._pixels = False, 24
        self.set_busy(True)

    @property
    def small(self) -> bool:
        return self._small

    @staticmethod
    def unit(width: int, height: int) -> tuple[float, bool]:
        """The scale of the river, and whether it takes its small shape, as in world.js."""
        scale = min(1.7, max(0.7, min(width / 1280, height / 800)))
        return scale, width / scale < 1000 or height / scale < 740

    def set_busy(self, busy: bool) -> None:
        self.busy = busy
        text = "Pause all" if busy else "Resume all"
        self.all_btn.setText("" if self._small else text)
        self.all_btn.setAccessibleName(text)
        self.all_btn.setToolTip(text)
        self.dress()

    def dress(self) -> None:
        """The icons, in the colours of the active palette."""
        ratio = self.devicePixelRatioF()

        def sign(name: str) -> QIcon:
            image: QImage = bridge.draw_icon(name, theme.TEXT, round(20 * ratio))
            image.setDevicePixelRatio(ratio)
            return QIcon(QPixmap.fromImage(image))

        self.tune.setIcon(sign("tune"))
        self.all_btn.setIcon(sign("pause" if self.busy else "play") if self._small else QIcon())
        for button in (self.tune, self.all_btn):
            button.setIconSize(QSize(20, 20))
        self._size_link(self._pixels)
        self.update()

    def arrange(self, width: int, height: int) -> int:
        """Lay it out for a window of this size; returns how high it is."""
        s, small = self.unit(width, height)
        if small != self._small:
            self._small = small
            self.all_btn.setObjectName("square" if small else "")
            self.all_btn.style().unpolish(self.all_btn)
            self.all_btn.style().polish(self.all_btn)
            self.set_busy(self.busy)
        self.brand.setVisible(not small)
        if small:
            high, side = 62, 12
            field = max(138, round(width * 0.27))
            self.link.setGeometry(side, 10, field, 40)
            self._size_link(17)
            x = width - side
            for button in (self.tune, self.all_btn):
                x -= 40
                button.setGeometry(x, 10, 38, 38)
                x -= 2
            left = side + field + 10
            room = min(330, x - left - 6)
            self.line.setGeometry(left + (x - left - 6 - room) // 2, 4, room, 54)
        else:
            high, side = round(112 * s), round(40 * s)
            self.brand.setGeometry(side, round(20 * s), 200, round(32 * s))
            self.link.setGeometry(side, round(58 * s), round(332 * s), round(47 * s))
            self._size_link(round(24 * s))
            button = 38
            x = width - round(28 * s) - button
            self.tune.setGeometry(x, round(45 * s) - button // 2, button, button)
            words = self.all_btn.fontMetrics().horizontalAdvance
            spare = words("Resume all") - words(self.all_btn.text())  # room for either
            wide = max(94, self.all_btn.sizeHint().width() + max(0, spare))
            self.all_btn.setGeometry(x - wide - 8, round(45 * s) - button // 2, wide, button)
            wide = round(430 * s)
            self.line.setGeometry((width - wide) // 2, round(12 * s), wide, round(62 * s))
        self.setGeometry(0, 0, width, high)
        parts = QRegion()
        for each in (self.brand, self.link, self.line, self.all_btn, self.tune):
            if not each.isHidden():
                parts = parts.united(each.geometry())
        self.setMask(parts)
        return high

    def _size_link(self, pixels: int) -> None:
        self._pixels = pixels
        sheet = (
            f"font-size: {pixels}px; font-weight: 600; padding: 0;"
            f"border: 0; border-bottom: 3px solid {theme.TEXT};"
            f"placeholder-text-color: {theme.TEXT}"
        )
        if self.link.styleSheet() != sheet:
            self.link.setStyleSheet(sheet)
