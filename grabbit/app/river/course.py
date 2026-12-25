"""What the river shows: every download's words and numbers, worked out from the real ones.

Nothing here draws. `Course.state` makes one plain dict that the page's QML reads."""

from __future__ import annotations

import os
import time
from collections import deque
from collections.abc import Iterable, Mapping
from math import ceil
from operator import itemgetter

from grabbit.core.__main__ import human, percent, printable, size_text
from grabbit.core.api import Event, Job
from grabbit.core.queue import site_rank
from grabbit.core.schedule import is_active
from grabbit.core.settings import SPEED_PRESET_LIMITS

from .. import art, joblist, theme

FLOOR = 512 * 1024  # bytes per second: a slower line than this still makes a whole river
SHELF, HELD, SPRINGS = 8, 8, 8  # how many of each the page can ever have room for
WINDOW = 2.0  # seconds over which a connection's own speed is measured
BROWSER_QUIET = 150.0  # seconds; a working extension asks every few while links are wanted
GONE = 20.0  # how long the page is told where a download went
COLUMNS = 16  # the most parts the closer look can draw side by side


def speed_parts(speed: float) -> tuple[str, str]:
    """A speed as a short number and its unit, at most three digits."""
    if speed < 1:
        return "0", "MiB/s"
    for unit in ("B/s", "KiB/s", "MiB/s", "GiB/s"):
        if speed < 1000 or unit == "GiB/s":
            break
        speed /= 1024
    return (f"{speed:.1f}" if speed < 9.95 and unit != "B/s" else f"{speed:.0f}"), unit


def speed_text(speed: float) -> str:
    return " ".join(speed_parts(speed))


def left_text(seconds: float | None) -> str:
    if seconds is None:
        return ""
    seconds = int(seconds + 0.5)
    if seconds < 60:
        return f"{seconds} s left"
    minutes = (seconds + 30) // 60
    if minutes < 60:
        return f"{minutes} min left"
    if minutes < 48 * 60:
        return f"{minutes // 60} h {minutes % 60} min left"
    days = minutes // 1440
    return f"{days} days left" if days < 100 else ""  # a crawl is not an estimate


def seeders_text(swarm) -> str:
    if swarm is None:
        return ""
    total = max(swarm.known, swarm.seeds)
    if not total:
        return "Looking for seeders"
    if total > swarm.seeds:
        return f"{swarm.seeds} of {total} seeders"
    return f"{total} seeder" if total == 1 else f"{total} seeders"


def speed_hint(swarm, speed: float, limit: int) -> str:
    """In plain words, what decides how fast this torrent goes."""
    if swarm is None:
        return ""
    if limit and speed >= 0.8 * limit:
        return f"Held back by your speed limit of {speed_text(limit)}."
    if not swarm.peers:
        return "Nobody sharing it has answered yet. If this stays, try a torrent with more seeders."
    if max(swarm.known, swarm.seeds) < 5:
        return (
            "Few seeders, so it only goes as fast as they send. "
            "A torrent with more seeders would be faster."
        )
    return "As fast as the seeders send through Underpass."


def headline(job: Job) -> str:
    """A title to read, not a file name: no extension, no underscores."""
    if not job.path and job.title:
        return printable(job.title)
    stem, ext = os.path.splitext(joblist.name(job))
    text = stem if 1 < len(ext) <= 6 else stem + ext
    return printable(text if " " in text else text.replace("_", " ").replace("+", " "))


def in_line(jobs: Iterable[Job], sites: list[str]) -> list[Job]:
    """The waiting downloads in the order they start."""
    waiting = [
        (-job.priority, site_rank(joblist.site_of(job), sites), job.id, job)
        for job in jobs
        if job.status == "queued"
    ]
    return [each[3] for each in sorted(waiting, key=itemgetter(0, 1, 2))]


class Course:
    """Turns the downloads into what the page shows. Remembers only what a single look at them
    cannot tell: how fast this line gets, each connection's pace, and where files went."""

    def __init__(self, service, pictures):
        self.service, self.pictures = service, pictures
        self.best = float(service.settings.store.value("river/best", 0) or 0)
        self.line: list[Job] = []  # waiting, in order
        self.held: list[Job] = []  # paused and failed, the latest first
        self.shown: set[int] = set()  # what the page has on it
        self.closer_id = 0
        self.online = True
        self.metered = False
        self._paces: dict[int, deque] = {}
        self._gone: dict[int, tuple[str, float]] = {}

    # --- one download

    def job(self, job: Job, event: Event | None) -> dict:
        manager = self.service.manager
        live = event if event and event.status == job.status == "running" else None
        downloaded = live.downloaded if live else job.downloaded
        share = percent(downloaded, job.size, job.status)
        share = None if share is None else max(0.0, min(share, 1.0))
        wait = manager.rate_limit_wait(job)
        speed = live.speed if live and self.online else 0.0
        cap = manager.job_limit(job.id)
        host = joblist.site_of(job)
        swarm = manager.swarm(job.id) if job.kind == "torrent" and live else None
        why = self._why(job, downloaded, share, wait, speed, live)
        if swarm is not None:
            why = ", ".join((why, seeders_text(swarm)))
        return {
            "id": job.id,
            "site": printable(host) or "this computer",
            "ink": theme.ink_index(host),
            "status": job.status,
            "title": headline(job),
            "share": share,
            "percent": "" if share is None else str(int(share * 100)),
            "speed": speed,
            "speedText": self._rate(speed),
            "leftText": left_text(live.eta) if speed > 0 else "",
            "why": why,
            "swarm": seeders_text(swarm),
            "hint": speed_hint(
                swarm, speed, min((v for v in (cap, manager.speed_limit) if v), default=0)
            ),
            "rests": wait > 0,
            "cap": cap,
            "capText": f"max {speed_text(cap)}" if cap else "",
            "canLimit": manager.can_limit(job),
            "parts": self._parts(job) if job.status == "running" else [],
            "picture": f"{job.id}/{self.pictures.small(job).cacheKey()}",
            "columns": [],
        }

    def _rate(self, speed: float) -> str:
        if not self.online:
            return "Not connected"
        return speed_text(speed) if speed > 0 else "Starting"

    def _amount(self, job: Job, downloaded: int) -> str:
        if job.kind == "stream" and job.size:
            return f"{downloaded} of {job.size} pieces"
        if job.size:
            return f"{human(downloaded)} of {human(job.size)}"
        return human(downloaded) if downloaded else ""

    def _why(self, job, downloaded, share, wait, speed, live) -> str:
        """The line under a title that is not running, or runs in a small row."""
        so_far = "" if share is None else f"{int(share * 100)}%"
        if job.status == "running":
            words = [so_far, self._rate(speed), left_text(live.eta) if speed > 0 else ""]
            return ", ".join(word for word in words if word)
        if job.status == "paused":
            if share and job.size and job.kind != "stream":
                return f"{so_far} of {human(job.size)}, paused"
            return ", ".join(word for word in (so_far or human(downloaded), "paused") if word)
        if job.status == "failed":
            return printable(job.error or "It did not work.")
        if job.status == "queued":
            if wait > 0:
                return f"The site asked for a break, back in {int(wait + 0.99)} s"
            if job.link_state in ("need", "asked"):
                return "Waiting for the browser to send its link"
            if job.kind == "torrent" and not self.service.manager.underpass_connected:
                return "Needs Underpass"
            return size_text(job) if job.size else joblist.type_of(job)
        return ""

    def _parts(self, job: Job) -> list[float]:
        """How fast each connection is, 1 being the usual; empty when nobody can tell."""
        if job.kind not in ("file", "link"):
            return []
        segments = self.service.manager.segments(job.id)
        if len(segments) < 2:
            return []
        now, marks = time.monotonic(), {s.start: s.done for s in segments}
        seen = self._paces.setdefault(job.id, deque())
        if not seen or seen[-1][1] != marks:
            seen.append((now, marks))
        while len(seen) > 2 and now - seen[1][0] > WINDOW:
            seen.popleft()
        before, open_ = seen[0][1], [s for s in segments if not s.complete]
        if len(seen) < 2 or not open_:
            return [1.0] * min(8, max(1, len(open_)))
        gained = [max(0, s.done - before.get(s.start, 0)) for s in open_]
        usual = sum(gained) / len(gained)
        if usual <= 0:
            return [1.0] * min(8, len(open_))
        return [round(min(1.6, max(0.18, each / usual)), 2) for each in gained[:8]]

    def _columns(self, job: Job, share: float | None) -> list[list[float]]:
        """Where each part of the file starts and how full it is, for the closer look."""
        if job.kind in ("file", "link") and job.size:
            segments = self.service.manager.segments(job.id)
            if segments and all(s.stop is not None for s in segments):
                if len(segments) <= COLUMNS:
                    return [
                        [s.start / job.size, min(1.0, s.done / max(1, s.stop - s.start))]
                        for s in sorted(segments, key=lambda s: s.start)
                    ]
                runs = art.runs(segments, job.size)
                step = 1 / COLUMNS
                return [
                    [
                        n * step,
                        sum(
                            max(0.0, min(stop, (n + 1) * step) - max(start, n * step))
                            for start, stop in runs
                        )
                        / step,
                    ]
                    for n in range(COLUMNS)
                ]
        return [[0.0, share or 0.0]]

    def closer(self, job: Job, event: Event | None) -> dict:
        """A download looked at closely: everything there is to know about it."""
        found = self.job(job, event)
        live = event if event and event.status == job.status == "running" else None
        downloaded = live.downloaded if live else job.downloaded
        found["columns"] = self._columns(job, found["share"])
        state = found["why"]
        if job.status == "running":
            state = ", ".join(t for t in (found["speedText"], found["leftText"]) if t)
            if not self.online:
                state = "No internet, it carries on by itself"
        elif job.status == "paused":
            state = "Paused"
        elif job.status == "queued" and not found["rests"]:
            place = next((n for n, each in enumerate(self.line, 1) if each.id == job.id), 1)
            own = job.link_state in ("need", "asked") or found["why"] == "Needs Underpass"
            state = found["why"] if own else ""
            state = state or ("Next in line" if place == 1 else f"Waiting, number {place} in line")
        rows = [("So far", self._amount(job, downloaded) or "Nothing yet")]
        parts = [] if job.kind == "stream" else self.service.manager.segments(job.id)
        if len(parts) > 1:
            done = sum(part.complete for part in parts)
            busy = f"{min(len(parts) - done, job.segments)} at once, " if live else ""
            rows.append(("Parts", f"{busy}{done} of {len(parts)} done"))
        if job.max_height is not None:
            rows.append(("Quality", f"{job.max_height}p" if job.max_height else "Audio only"))
        if found["swarm"]:
            rows.append(("From", found["swarm"]))
        rows.append(("Site", found["site"]))
        rows.append(("File", printable(joblist.name(job))))
        rows.append(("Address", printable(job.page_url or job.url)))
        found |= {"stateText": state, "rows": [list(row) for row in rows]}
        found["canFirst"] = job.status in ("queued", "paused", "failed")
        return found

    # --- everything together

    def limit_text(self, limit: int) -> str:
        settings = self.service.manager.settings
        if not limit or limit == SPEED_PRESET_LIMITS.get(settings.speed_preset):
            return ""
        profile = settings.profile()
        name = f"{printable(profile.name)}: no" if limit == profile.limit else "No"
        return f"{name} faster than {speed_text(limit)}"

    def _nothing(self, running: int, waiting: int) -> str:
        """What the open water says when nothing runs."""
        if running:
            return ""
        if not self.online:
            return "No internet. Everything carries on by itself when it is back."
        if self.metered and waiting:
            return "Your connection is metered, so downloads wait."
        settings = self.service.manager.settings
        if waiting and settings.schedule and not self._on_schedule(settings):
            return "Outside your schedule. Downloads wait until it opens."
        if waiting and (stuck := self._stuck()):
            return stuck
        if self.held or waiting:
            return ""
        return "Paste a link, and it becomes a stream."

    def _stuck(self) -> str:
        """Why none of the waiting downloads can start, where that is not plain to see."""
        manager = self.service.manager
        resting = [(manager.rate_limit_wait(job), job) for job in self.line]
        if all(wait > 0 for wait, _ in resting):
            wait, job = min(resting, key=itemgetter(0))
            site = printable(joblist.site_of(job)) or "The site"
            left = f"{ceil(wait / 60)} min" if wait > 90 else f"{ceil(wait)} s"
            return f"{site} is turning downloads away. Grabbit tries again in {left}."
        paced = [(max(wait, manager.pace_wait(job)), job) for wait, job in resting]
        if all(wait > 0 for wait, _ in paced):
            wait, job = min(paced, key=itemgetter(0))
            site = printable(joblist.site_of(job)) or "The site"
            return f"Going gently so {site} keeps answering. Next one in {ceil(wait)} s."
        unlinked = all(job.link_state in ("need", "asked") for job in self.line)
        if unlinked and manager.browser_silence() > BROWSER_QUIET:
            return "Your browser has stopped sending links. Open it and check Grabbit is on."
        return ""

    @staticmethod
    def _on_schedule(settings) -> bool:
        from datetime import datetime

        return is_active(settings.schedule, datetime.now())

    def state(self, jobs: list[Job], events: Mapping[int, Event]) -> dict:
        manager = self.service.manager
        by_id = {job.id: job for job in jobs}
        running = sorted((job for job in jobs if job.status == "running"), key=lambda job: job.id)
        self.line = in_line(jobs, self.service.site_order)
        self.held = [job for job in reversed(jobs) if job.status in ("paused", "failed")]
        live = {job.id for job in running}
        self._paces = {job_id: seen for job_id, seen in self._paces.items() if job_id in live}
        speed = sum(
            event.speed
            for job in running
            if self.online and (event := events.get(job.id)) and event.status == "running"
        )
        # a single burst must not make every later stream look thin
        self.best = max(self.best * 0.9998, self.best + (min(speed, 4 * self.best) - self.best) / 4)
        if not self.best:
            self.best = speed
        limit = manager.speed_limit
        half, quiet = SPEED_PRESET_LIMITS["half"], SPEED_PRESET_LIMITS["quiet"]
        number, unit = speed_parts(speed)

        now = time.monotonic()
        for job_id in self.shown:
            job = by_id.get(job_id)
            fate = "removed" if job is None else "done" if job.status == "done" else ""
            if job is not None and job.status == "cancelled":
                fate = "removed"
            if not fate:
                self._gone.pop(job_id, None)
            elif job_id not in self._gone:
                self._gone[job_id] = (fate, now)
        self._gone = {i: gone for i, gone in self._gone.items() if now - gone[1] < GONE}

        sites: dict[str, dict] = {}
        breaks: dict[str, float] = {}
        for job in self.line:
            host = joblist.site_of(job)
            spring = sites.get(host)
            if spring is None:
                spring = sites[host] = {
                    "site": printable(host) or "this computer",
                    "ink": theme.ink_index(host),
                    "count": 0,
                }
                if (wait := manager.rate_limit_wait(job)) > 0:
                    breaks[spring["site"]] = round(wait, 1)
            spring["count"] += 1
        springs = sorted(sites.values(), key=lambda s: -s["count"])[:SPRINGS]

        closer = by_id.get(self.closer_id)
        if closer is None or closer.status in ("done", "cancelled"):
            closer = None
            self.closer_id = 0
        return {
            "run": [self.job(job, events.get(job.id)) for job in running],
            "held": [self.job(job, None) for job in self.held[:HELD]],
            "heldCount": len(self.held),
            "shelf": [self.job(job, None) for job in self.line[:SHELF]],
            "waiting": len(self.line),
            "waitingText": f"{len(self.line):,} waiting",
            "sites": springs,
            "breaks": breaks,
            "left": {str(job_id): gone[0] for job_id, gone in self._gone.items()},
            "closer": self.closer(closer, events.get(closer.id)) if closer else None,
            "online": self.online,
            "number": number,
            "numberUnit": unit,
            "limit": limit,
            "limitText": self.limit_text(limit),
            "pace": self._pace(limit),
            "half": half,
            "quiet": quiet,
            "best": max(FLOOR, self.best),
            "full": max(2 * half, self.best),
            "tones": theme.TONES,
            "idleInk": 0,
            "nothing": self._nothing(len(running), len(self.line)),
        }

    @staticmethod
    def _pace(limit: int) -> str:
        return next((name for name, cap in SPEED_PRESET_LIMITS.items() if cap == limit), "")

    def save(self) -> None:
        self.service.settings.store.setValue("river/best", round(self.best))
