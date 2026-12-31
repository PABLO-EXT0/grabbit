"""What ties the river's drawing (qml/) to Python: its state, its pictures, the waiting line, and
the water for computers that cannot draw it alive.

QML calls the slots of `River`; each one that asks for something to happen comes out of `asked`
with its name and arguments, and stage.py carries it out."""

from __future__ import annotations

import json
import math
from pathlib import Path

from PySide6.QtCore import (
    Property,
    QAbstractListModel,
    QByteArray,
    QModelIndex,
    QObject,
    QPointF,
    QRectF,
    Qt,
    Signal,
    Slot,
)
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen
from PySide6.QtQml import qmlRegisterType
from PySide6.QtQuick import QQuickImageProvider, QQuickPaintedItem

from grabbit.core.__main__ import human

from .. import art, joblist, theme
from .course import headline, speed_text

QML = Path(__file__).with_name("qml")
SHOWN_DROPS = 1500  # drops drawn in the waiting place; the list has every download


class River(QObject):
    """The page's one object: properties are what is true, slots are what the hands ask for."""

    asked = Signal(str, tuple)
    lookChanged = Signal()  # noqa: N815  (QML wants these names)
    ratioChanged = Signal()  # noqa: N815
    gpuChanged = Signal()  # noqa: N815
    motionChanged = Signal()  # noqa: N815
    awakeChanged = Signal()  # noqa: N815
    judgedChanged = Signal()  # noqa: N815
    stateChanged = Signal()  # noqa: N815
    foundChanged = Signal()  # noqa: N815
    topChanged = Signal()  # noqa: N815
    placeChanged = Signal()  # noqa: N815
    placeAsked = Signal(int)  # noqa: N815
    closerAsked = Signal(int)  # noqa: N815
    noteAsked = Signal(str, str, str)  # noqa: N815
    pourAsked = Signal(str, int)  # noqa: N815
    hidden = Signal()

    def __init__(self, line: WaitingLine, parent=None):
        super().__init__(parent)
        self._line = line
        self._look: dict = {}
        self._ratio, self._top = 1.0, 0.0
        self._gpu = self._motion = True
        self._awake = False
        self._judged = True
        self._state = self._found = "{}"
        self._place = 1

    def _set(self, name: str, value) -> None:
        if getattr(self, f"_{name}") != value:
            setattr(self, f"_{name}", value)
            getattr(self, f"{name}Changed").emit()

    def set_look(self) -> None:
        now = theme.current()
        self._set(
            "look",
            {
                "bg": now.bg,
                "text": now.text,
                "soft": now.muted,
                "bad": now.danger,
                "font": theme.DISPLAY,
                "night": now.name == "night",
            },
        )

    def set_state(self, state: dict) -> None:
        self._set("state", json.dumps(state, separators=(",", ":")))

    def set_found(self, found: dict) -> None:
        self._set("found", json.dumps(found))

    def _get_place(self) -> int:
        return self._place

    def _set_place(self, place: int) -> None:
        self._set("place", place)

    look = Property("QVariantMap", lambda self: self._look, notify=lookChanged)
    ratio = Property(
        float, lambda self: self._ratio, lambda self, v: self._set("ratio", v), notify=ratioChanged
    )
    gpu = Property(
        bool, lambda self: self._gpu, lambda self, v: self._set("gpu", v), notify=gpuChanged
    )
    motion = Property(
        bool,
        lambda self: self._motion,
        lambda self, v: self._set("motion", v),
        notify=motionChanged,
    )
    awake = Property(
        bool, lambda self: self._awake, lambda self, v: self._set("awake", v), notify=awakeChanged
    )
    judged = Property(  # whether a slow frame now would say anything about the graphics card
        bool, lambda self: self._judged, lambda s, v: s._set("judged", v), notify=judgedChanged
    )
    top = Property(
        float, lambda self: self._top, lambda self, v: self._set("top", v), notify=topChanged
    )
    state = Property(str, lambda self: self._state, notify=stateChanged)
    found = Property(str, lambda self: self._found, notify=foundChanged)
    place = Property(int, _get_place, _set_place, notify=placeChanged)
    tones = Property("QVariantList", lambda self: [list(t) for t in theme.TONES], constant=True)
    line = Property(QObject, lambda self: self._line, constant=True)

    @Slot(float, result=str)
    def speedText(self, speed: float) -> str:  # noqa: N802
        return speed_text(speed)

    @Slot(int)
    def toggle(self, job_id: int) -> None:
        self.asked.emit("toggle", (job_id,))

    @Slot(int)
    def first(self, job_id: int) -> None:
        self.asked.emit("first", (job_id,))

    @Slot(int, int)
    def move(self, job_id: int, place: int) -> None:
        self.asked.emit("move", (job_id, place))

    @Slot(int)
    def menu(self, job_id: int) -> None:
        self.asked.emit("menu", (job_id,))

    @Slot(int)
    def remove(self, job_id: int) -> None:
        self.asked.emit("remove", (job_id,))

    @Slot(int)
    def closer(self, job_id: int) -> None:
        self.asked.emit("closer", (job_id,))

    @Slot(str)
    def pace(self, name: str) -> None:
        self.asked.emit("pace", (name,))

    @Slot(float, str, bool)
    def limit(self, limit: float, name: str, final: bool) -> None:
        self.asked.emit("limit", (int(limit), name, final))

    @Slot()
    def limitDone(self) -> None:  # noqa: N802
        self.asked.emit("limit_done", ())

    @Slot(int, float)
    def cap(self, job_id: int, limit: float) -> None:
        self.asked.emit("cap", (job_id, int(limit)))

    @Slot("QVariantList")
    def shown(self, ids: list) -> None:
        self.asked.emit("shown", (tuple(int(i) for i in ids),))

    @Slot(float)
    def travelled(self, along: float) -> None:
        self.asked.emit("travelled", (along,))

    @Slot()
    def landed(self) -> None:
        self.asked.emit("landed", ())

    @Slot()
    def openLibrary(self) -> None:  # noqa: N802
        self.asked.emit("library", ())

    @Slot()
    def openList(self) -> None:  # noqa: N802
        self.asked.emit("list", ())

    @Slot()
    def toLink(self) -> None:  # noqa: N802
        self.asked.emit("link", ())

    @Slot()
    def forget(self) -> None:
        self.asked.emit("forget", ())

    @Slot(int)
    def pick(self, height: int) -> None:
        self.asked.emit("pick", (height,))

    @Slot()
    def take(self) -> None:
        self.asked.emit("take", ())

    @Slot()
    def playlist(self) -> None:
        self.asked.emit("playlist", ())

    @Slot()
    def options(self) -> None:
        self.asked.emit("options", ())

    @Slot(str)
    def bulk(self, verb: str) -> None:
        """Something done to all selected downloads."""
        self.asked.emit("bulk", (verb,))

    @Slot(str, str)
    def siteWide(self, verb: str, host: str) -> None:  # noqa: N802
        self.asked.emit("site_wide", (verb, host))

    @Slot()
    def shuffle(self) -> None:
        self.asked.emit("shuffle", ())

    @Slot()
    def clearWaiting(self) -> None:  # noqa: N802
        self.asked.emit("clear", ())

    @Slot(str)
    def answer(self, key: str) -> None:
        self.asked.emit("answer", (key,))

    @Slot(str)
    def broken(self, log: str) -> None:
        self.asked.emit("broken", (log,))

    @Slot()
    def tooSlow(self) -> None:  # noqa: N802
        self.asked.emit("too_slow", ())


class WaitingLine(QAbstractListModel):
    """Everything that waits: the stopped ones first, then the line in the order it starts. The
    view asks for a row only when it shows, so thousands cost no more than twelve."""

    ROLES = (
        "job",
        "title",
        "sub",
        "bad",
        "amount",
        "act",
        "number",
        "queued",
        "tone",
        "rests",
        "chosen",
    )
    counted = Signal()
    picking = Signal()  # the selection changed

    def __init__(self, parent=None):
        super().__init__(parent)
        self.course = None
        self.held: list = []
        self.queue: list = []
        self.rows: list = []
        self.words = ""
        self.only_site = ""  # show this site's downloads alone
        self.only_state = ""  # ...or only the "queued", "paused" or "failed" ones
        self.picked: set[int] = set()  # selected, always among the rows shown
        self._anchor = 0  # where a run of selected rows starts
        self._sites: list[dict] = []
        self._total = ""

    def roleNames(self) -> dict:  # noqa: N802
        base = Qt.ItemDataRole.UserRole + 1
        return {base + n: QByteArray(name.encode()) for n, name in enumerate(self.ROLES)}

    def rowCount(self, parent=QModelIndex()) -> int:  # noqa: B008, N802
        return 0 if parent.isValid() else len(self.rows)

    def data(self, index, role=0):
        if not index.isValid() or not 0 <= index.row() < len(self.rows):
            return None
        at = role - Qt.ItemDataRole.UserRole - 1
        if not 0 <= at < len(self.ROLES):
            return None
        return self._value(self.ROLES[at], index.row())

    def _value(self, name: str, row: int):
        job, place = self.rows[row]
        if name == "job":
            return job.id
        if name == "title":
            return headline(job)
        if name == "bad":
            return job.status == "failed"
        if name == "queued":
            return job.status == "queued"
        if name == "chosen":
            return job.id in self.picked
        if name == "number":
            return str(place) if place else ""
        if name == "act":
            return {"queued": "Go first", "failed": "Try again"}.get(job.status, "Resume")
        if name == "tone":
            return theme.TONES[theme.ink_index(joblist.site_of(job))][2]
        rests = self.course.service.manager.rate_limit_wait(job) > 0
        if name == "rests":
            return rests
        if name == "sub":
            site = joblist.site_of(job)
            if job.status == "queued" and not rests:
                # the same long sentence on hundreds of rows drowned their names
                waits = job.link_state in ("need", "asked")
                return f"{site}, link not read yet" if waits else site
            return self.course._why(
                job,
                job.downloaded,
                job.downloaded / job.size if job.size else None,
                self.course.service.manager.rate_limit_wait(job),
                0.0,
                None,
            )
        quality = f"{job.max_height}p" if job.max_height else ""
        if job.max_height == 0:
            quality = "audio only"
        size = human(job.size) if job.size and job.kind != "stream" else ""
        return ", ".join(word for word in (size, quality) if word)

    def show(self, held: list, queue: list) -> None:
        """Take the line as it is now; the view hears only about what changed."""
        if held == self.held and queue == self.queue:
            if self.course.service.manager._queue.cooling:
                self._tell()  # seconds count down
            return
        self.held, self.queue = held, queue
        self._sort(keep_place=True)

    @Slot(str)
    def find(self, words: str) -> None:
        self.words = words.strip().lower()
        self._sort()

    @Slot(str)
    def showSite(self, host: str) -> None:  # noqa: N802
        if host != self.only_site:
            self.only_site = host
            self._sort()

    @Slot(str)
    def showState(self, state: str) -> None:  # noqa: N802
        if state != self.only_state:
            self.only_state = state
            self._sort()

    @Slot(int, bool)
    def pick(self, job_id: int, run: bool = False) -> None:
        """Select a row or let go of it; `run` selects every row from the last one to it."""
        shown = [job.id for job, _ in self.rows]
        if job_id not in shown:
            return
        if run and self._anchor in shown:
            start, end = sorted((shown.index(self._anchor), shown.index(job_id)))
            self.picked |= set(shown[start : end + 1])
        else:
            self.picked ^= {job_id}
            self._anchor = job_id
        self._picked_changed()

    @Slot()
    def pickAll(self) -> None:  # noqa: N802
        self.picked = {job.id for job, _ in self.rows}
        self._picked_changed()

    @Slot()
    def pickNone(self) -> None:  # noqa: N802
        if self.picked:
            self.picked = set()
            self._picked_changed()

    def _picked_changed(self) -> None:
        self._tell()
        self.picking.emit()

    def chosen(self, *statuses: str) -> list[int]:
        """The selected downloads in the order shown, optionally only those in `statuses`."""
        return [
            job.id
            for job, _ in self.rows
            if job.id in self.picked and (not statuses or job.status in statuses)
        ]

    @Slot(int, result=int)
    def placeOf(self, row: int) -> int:  # noqa: N802
        """The place in the whole line (from 0) of the download in a row; -1 if not waiting."""
        return self.rows[row][1] - 1 if 0 <= row < len(self.rows) else -1

    def _sort(self, keep_place: bool = False) -> None:
        rows = [(job, 0) for job in self.held]
        rows += [(job, place) for place, job in enumerate(self.queue, 1)]
        counts: dict[str, int] = {}
        for job, _ in rows:
            host = joblist.site_of(job)
            counts[host] = counts.get(host, 0) + 1
        self._sites = [
            {"host": host, "count": count}
            for host, count in sorted(counts.items(), key=lambda each: (-each[1], each[0]))
            if host
        ]
        if self.only_site not in counts:
            self.only_site = ""  # its last one left
        if self.only_state and not any(job.status == self.only_state for job, _ in rows):
            self.only_state = ""
        if self.only_site:
            rows = [row for row in rows if joblist.site_of(row[0]) == self.only_site]
        if self.only_state:
            rows = [row for row in rows if row[0].status == self.only_state]
        if self.words:
            rows = [
                row
                for row in rows
                if self.words in f"{headline(row[0])} {joblist.site_of(row[0])}".lower()
            ]
        new = [job.id for job, _ in rows]
        old = [job.id for job, _ in self.rows]
        if new == old:
            self.rows = rows
            self._tell()
        elif keep_place and self._splice(rows, old, new):
            self._tell()
        else:
            self.beginResetModel()
            self.rows = rows
            self.endResetModel()
        left = sum(
            max(0, job.size - job.downloaded)
            for job in self.queue
            if job.size and job.kind != "stream"
        )
        self._total = human(left) if left else ""
        kept = self.picked & {job.id for job, _ in self.rows}
        if kept != self.picked:  # nothing out of sight may be acted on
            self.picked = kept
        self.counted.emit()
        self.picking.emit()

    def _splice(self, rows: list, old: list, new: list) -> bool:
        """Take rows out and put rows in one run at a time, so the view holds on to what is being
        read. False, and nothing done, when those that stay also changed places."""
        before, after = set(old), set(new)
        if [i for i in old if i in after] != [i for i in new if i in before]:
            return False
        end = len(old)
        while end:  # from the bottom, so the places above stay true
            start = end
            while start and old[start - 1] not in after:
                start -= 1
            if start < end:
                self.beginRemoveRows(QModelIndex(), start, end - 1)
                del self.rows[start:end]
                self.endRemoveRows()
                end = start
            else:
                end -= 1
        start = 0
        while start < len(new):
            end = start
            while end < len(new) and new[end] not in before:
                end += 1
            if end > start:
                self.beginInsertRows(QModelIndex(), start, end - 1)
                self.rows[start:start] = rows[start:end]
                self.endInsertRows()
            start = end + 1
        self.rows = rows
        return True

    def _tell(self) -> None:
        if self.rows:
            self.dataChanged.emit(self.index(0), self.index(len(self.rows) - 1))

    summary = Property(str, lambda self: f"{len(self.queue):,} waiting", notify=counted)
    total = Property(str, lambda self: self._total, notify=counted)
    waiting = Property(int, lambda self: len(self.queue), notify=counted)
    stopped = Property(int, lambda self: len(self.held), notify=counted)
    count = Property(int, lambda self: len(self.rows), notify=counted)
    everything = Property(int, lambda self: len(self.held) + len(self.queue), notify=counted)
    sites = Property("QVariantList", lambda self: self._sites, notify=counted)
    states = Property(
        "QVariantList",
        lambda self: sorted(
            {job.status for job in (*self.held, *self.queue)},
            key=("queued", "paused", "failed").index,
        ),
        notify=counted,
    )
    site = Property(str, lambda self: self.only_site, notify=counted)
    state = Property(str, lambda self: self.only_state, notify=counted)
    selected = Property(int, lambda self: len(self.picked), notify=picking)
    movable = Property(int, lambda self: len(self.chosen("queued")), notify=picking)
    pausable = Property(int, lambda self: len(self.chosen("queued")), notify=picking)
    resumable = Property(int, lambda self: len(self.chosen("paused", "failed")), notify=picking)

    @Slot(int, result=int)
    def rowOf(self, job_id: int) -> int:  # noqa: N802
        return next((row for row, (job, _) in enumerate(self.rows) if job.id == job_id), -1)


class Drops(QQuickPaintedItem):
    """The waiting ones as drops, lined up at their springs: the next stands closest."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAntialiasing(True)
        self._line: WaitingLine | None = None
        self.drops: list[tuple[float, float, float, object]] = []

    @Slot(QObject, str, float, float)
    def lay(self, line: WaitingLine, springs: str, unit: float, edge: float = 0.0) -> None:
        """Place them right of `edge`. `springs`: {site: [x, y, radius]} in our own pixels."""
        self._line, self.drops = line, []
        by_site: dict[str, list] = {}
        for job in line.queue[:SHOWN_DROPS]:
            by_site.setdefault(joblist.site_of(job) or "this computer", []).append(job)
        total = sum(map(len, by_site.values())) or 1
        largest = max((job.size or 0 for job in line.queue[:SHOWN_DROPS]), default=0) or 1
        places = json.loads(springs)
        for site, jobs in by_site.items():
            if site not in places:
                continue
            x0, y0, r0 = places[site]
            many = len(jobs) > 12
            room = 70 + ((440 if many else 230) - 70) * math.sqrt(len(jobs) / total)
            room *= unit * (1 if many else 0.62)
            step = min(128 * unit, max(6.4 * unit, math.sqrt(420 * unit * room / len(jobs))))
            across = max(1, min(int(room / step), math.ceil(math.sqrt(len(jobs) * 1.5))))
            middle = min(max(y0, 150 * unit + room / 2), self.height() - 40 * unit - room / 2)
            start = x0 - r0 - 18 * unit
            stride = min(step, max(2.0, (start - edge) / ((len(jobs) - 1) // across + 1.8)))
            for n, job in enumerate(jobs):
                column, row = divmod(n, across)
                far = column * step
                fan = min(1.0, far / (300 * unit)) if many else 1.0
                fan = 0.13 + 0.87 * fan * fan * (3 - 2 * fan) if many else 1.0
                bend = min(1.0, column / 14) if many else 0.0
                share = min(1.0, max(0.4, math.sqrt((job.size or largest * 0.3) / largest)))
                radius = step * (0.5 if len(jobs) > 60 else 0.44) * share
                shift = 0.5 if row % 2 and across > 2 else 0.0
                x = start - (column + 0.5 + shift) * stride
                y = y0 + (middle - y0) * bend + (row - (across - 1) / 2) * step * fan
                self.drops.append((x, y, radius, job))
        self.update()

    def paint(self, painter: QPainter) -> None:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        paths: dict[str, QPainterPath] = {}
        for x, y, radius, job in self.drops:
            tone = theme.tones_for(joblist.site_of(job))[2]
            path = paths.setdefault(tone, QPainterPath())
            path.setFillRule(Qt.FillRule.WindingFill)
            path.addEllipse(QPointF(x, y), radius, radius)
        for tone, path in paths.items():
            painter.fillPath(path, QColor(tone))

    @Slot(float, float, result=str)
    def near(self, x: float, y: float) -> str:
        """The drop under the pointer, as JSON, or nothing."""
        best, reach = None, 12.0
        for drop in self.drops:
            far = math.hypot(drop[0] - x, drop[1] - y) - drop[2]
            if far < reach:
                best, reach = drop, far
        if best is None:
            return ""
        x, y, radius, job = best
        size = f", {human(job.size)}" if job.size and job.kind != "stream" else ""
        return json.dumps({"id": job.id, "x": x, "y": y, "r": radius, "text": headline(job) + size})


class StillWater(QQuickPaintedItem):
    """The river as a printed picture, for a computer without a usable graphics card."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._night, self._ground, self._lead = False, QColor("white"), QColor("black")
        self._streams: list[dict] = []

    def _look(self, name: str, value) -> None:
        setattr(self, name, value)
        self.update()

    night = Property(bool, lambda self: self._night, lambda self, v: self._look("_night", v))
    ground = Property(QColor, lambda self: self._ground, lambda self, v: self._look("_ground", v))
    lead = Property(QColor, lambda self: self._lead, lambda self, v: self._look("_lead", v))

    @Slot(str)
    def draw(self, drawing: str) -> None:
        streams = json.loads(drawing)
        if streams != self._streams:
            self._streams = streams
            self.update()

    def paint(self, painter: QPainter) -> None:
        Mode = QPainter.CompositionMode
        box = self.boundingRect()
        painter.fillRect(box, self._ground)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        inks = (
            Mode.CompositionMode_Screen if self._night else Mode.CompositionMode_Multiply,
            Mode.CompositionMode_SourceOver,
        )
        size = box.size().toSize()
        if size.isEmpty():
            return
        for stream in self._streams:
            sheet = QImage(size, QImage.Format.Format_ARGB32_Premultiplied)
            sheet.fill(Qt.GlobalColor.transparent)
            pen = QPainter(sheet)
            pen.setRenderHint(QPainter.RenderHint.Antialiasing)
            pen.setPen(Qt.PenStyle.NoPen)
            for tone, *points in stream["bands"]:
                xs, ys, halves = points[0::3], points[1::3], points[2::3]
                if max(halves) < 0.6:
                    continue
                band = QPainterPath()
                over = [QPointF(x, y - h) for x, y, h in zip(xs, ys, halves, strict=True)]
                under = [QPointF(x, y + h) for x, y, h in zip(xs, ys, halves, strict=True)]
                band.addPolygon([*over, *reversed(under)])
                pen.fillPath(band, QColor(stream["tones"][int(tone)]))
            pen.end()
            painter.setOpacity(stream["alpha"])
            painter.setCompositionMode(inks[0])
            painter.drawImage(0, 0, sheet)
            painter.setCompositionMode(inks[1])
            if bed := stream["bed"]:
                line = QPen(self._lead, 2, Qt.PenStyle.CustomDashLine, Qt.PenCapStyle.RoundCap)
                line.setDashPattern([0.1, 4.5])
                painter.setPen(line)
                painter.setOpacity(0.45)
                painter.drawPolyline(
                    [QPointF(x, y) for x, y in zip(bed[0::2], bed[1::2], strict=True)]
                )
                painter.setPen(Qt.PenStyle.NoPen)
        painter.setOpacity(1)


# --- pictures, icons and the stones of the narrows


def _stroke(painter: QPainter, ink: QColor, width: float) -> None:
    pen = QPen(ink, width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)


# lines on a 24 by 24 field
LINES = {
    "more": ("14 4 20 4 20 10", "20 4 13 11", "10 20 4 20 4 14", "4 20 11 13"),
    "updown": ("8 9.5 12 5.5 16 9.5", "8 14.5 12 18.5 16 14.5"),
    "close": ("6 6 18 18", "18 6 6 18"),
    "squeezeDown": ("5 5.5 12 11 19 5.5", "5 13 12 18.5 19 13"),
    "squeezeUp": ("5 11 12 5.5 19 11", "5 18.5 12 13 19 18.5"),
    "plus": ("5 12 19 12", "12 5 12 19"),
    "check": ("5 12.5 10 17.5 19 7",),
    "minus": ("5 12 19 12",),
    "tune": ("4 8 20 8", "4 16 20 16"),
    "dots": (),
}


def draw_icon(name: str, ink: str, pixels: int) -> QImage:
    """One of the river's own small signs, at exactly the size it is shown in."""
    image = QImage(pixels, pixels, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.scale(pixels / 24, pixels / 24)
    color = QColor(ink)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(color)
    if name == "pause":
        for x in (5.0, 14.4):
            painter.drawRoundedRect(QRectF(x, 4, 4.6, 16), 2.3, 2.3)
    elif name == "play":
        painter.setPen(QPen(color, 2.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        path = QPainterPath(QPointF(8.3, 5.6))
        path.lineTo(18.4, 12)
        path.lineTo(8.3, 18.4)
        path.closeSubpath()
        pen = painter.pen()
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        painter.drawPath(path)
    elif name == "again":
        _stroke(painter, color, 2.4)
        painter.drawArc(QRectF(4.5, 4.5, 15, 15), 47 * 16, 313 * 16)
        painter.drawPolyline([QPointF(19.5, 3.5), QPointF(19.5, 7.9), QPointF(15.1, 7.9)])
    elif name == "search":
        _stroke(painter, color, 2.4)
        painter.drawEllipse(QPointF(10.5, 10.5), 6, 6)
        painter.drawLine(QPointF(15, 15), QPointF(20, 20))
    elif name == "dots":
        for x in (5, 12, 19):
            painter.drawEllipse(QPointF(x, 12), 2, 2)
    for line in LINES.get(name, ()):
        _stroke(painter, color, 2.4)
        numbers = [float(n) for n in line.split()]
        painter.drawPolyline(
            [QPointF(x, y) for x, y in zip(numbers[0::2], numbers[1::2], strict=True)]
        )
    if name == "tune":
        _stroke(painter, color, 2.4)
        painter.setBrush(color)
        for x, y in ((15, 8), (9, 16)):
            painter.drawEllipse(QPointF(x, y), 2.2, 2.2)
    painter.end()
    return image


def _belly(q: float) -> float:
    if q < 0:
        return max(0.0, 1 - (-q) ** 2.7) ** 0.5
    return max(0.0, 1 - q**1.9) ** 0.72


def draw_stone(top: bool, ink: str, left: float, right: float, unit: float, size) -> QImage:
    """A bank of the narrows: a stone the water has worn, blunt upstream, drawn out downstream."""
    wide, high = max(1, size.width()), max(1, size.height())
    image = QImage(wide, high, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    scale = wide / (left + right + 12)
    painter.scale(scale, scale)
    painter.translate(6, 6)
    tall = high / scale - 12
    if not top:
        painter.translate(0, tall)
        painter.scale(1, -1)
    c = 13 * unit
    path = QPainterPath(QPointF(c * 1.6, 0))
    path.quadTo(-unit, 0, 2 * unit, c)
    for i in range(3, 48):
        q = -1 + i / 25
        path.lineTo(left + q * (left if q < 0 else right), max(c * 0.8, _belly(q) * tall))
    path.quadTo(left + right + 4 * unit, unit, left + right - c * 2.2, 0)
    path.closeSubpath()
    painter.fillPath(path, QColor(ink))
    painter.end()
    return image


class Prints(QQuickImageProvider):
    """Hands QML its pictures: "small/<job>/<version>", "icon/<name>/<ink>", "stone/..."."""

    def __init__(self, course):
        super().__init__(QQuickImageProvider.ImageType.Image)
        self.course = course
        self.jobs: dict[int, object] = {}

    def requestImage(self, ident: str, size, wanted) -> QImage:  # noqa: N802
        try:
            image = self._make(ident.split("/"), wanted)
        except (ValueError, IndexError, KeyError):
            image = QImage()
        if image.isNull():
            image = QImage(2, 2, QImage.Format.Format_ARGB32_Premultiplied)
            image.fill(Qt.GlobalColor.transparent)
        if size is not None:
            size.setWidth(image.width())
            size.setHeight(image.height())
        return image

    def _make(self, parts: list[str], wanted) -> QImage:
        kind = parts[0]
        if kind == "icon":
            return draw_icon(parts[1], f"#{parts[2]}", max(8, wanted.width()))
        if kind == "stone":
            left, right, unit = map(float, parts[3:6])
            return draw_stone(parts[1] == "top", f"#{parts[2]}", left, right, unit, wanted)
        job = self.jobs[int(parts[1])]
        pictures = self.course.pictures
        picture = pictures.large(job) if kind == "large" else pictures.small(job)
        width = min(picture.width(), 1280 if kind == "large" else 640)
        return picture.copy(art.cover(picture, 16, 9).toAlignedRect()).scaled(
            width,
            round(width * 9 / 16),
            Qt.AspectRatioMode.IgnoreAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )


def register() -> None:
    """Make the drawn items known to QML; safe to call again."""
    if not getattr(register, "done", False):
        register.done = True
        qmlRegisterType(StillWater, "Grabbit", 1, 0, "StillWater")
        qmlRegisterType(Drops, "Grabbit", 1, 0, "Drops")
