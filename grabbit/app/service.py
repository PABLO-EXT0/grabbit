"""What the window (and, from Phase 4, IPC) asks the application to do."""

import json
import os
import secrets
from collections.abc import Callable, Mapping
from contextlib import suppress
from dataclasses import dataclass, replace
from pathlib import Path
from urllib.parse import urlsplit

from PySide6.QtCore import QSettings, QStandardPaths

from grabbit.core.api import DEFAULT_SEGMENTS, MAX_SEGMENTS, Job, Manager
from grabbit.core.categories import category
from grabbit.core.playlist import Entry, choose, file_name, folder_name
from grabbit.core.probe import safe_name

from .joblist import SORTS, STATUSES, TYPES, View

FINISHED = {"done", "cancelled"}


class Settings:
    """GUI preferences and window state in an INI file."""

    def __init__(self, path: Path):
        self.store = QSettings(str(path), QSettings.Format.IniFormat)

    @property
    def folder(self) -> Path:
        default = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DownloadLocation)
        return Path(self.store.value("folder") or default)

    @folder.setter
    def folder(self, value: Path | str) -> None:
        self.store.setValue("folder", str(Path(value).expanduser().absolute()))

    @property
    def takeovers(self) -> dict[int, str]:
        """Unfinished downloads taken over from a browser: job id to address."""
        try:
            stored = json.loads(str(self.store.value("takeovers", "{}")))
            return {int(job_id): str(url) for job_id, url in stored.items()}
        except (ValueError, AttributeError):
            return {}

    @takeovers.setter
    def takeovers(self, value: dict[int, str]) -> None:
        self.store.setValue("takeovers", json.dumps(value))

    @property
    def auto_update(self) -> bool:
        """Whether to look for a new version at startup and once a day."""
        return str(self.store.value("auto_update", "true")).lower() == "true"

    @auto_update.setter
    def auto_update(self, value: bool) -> None:
        self.store.setValue("auto_update", "true" if value else "false")

    @property
    def categorize(self) -> bool:
        """Whether downloads are sorted into Video, Audio, ... subfolders."""
        return str(self.store.value("categorize", "false")).lower() == "true"

    @categorize.setter
    def categorize(self, value: bool) -> None:
        self.store.setValue("categorize", "true" if value else "false")

    def _flag(self, key: str, default: bool) -> bool:
        return str(self.store.value(key, default)).lower() == "true"

    @property
    def pause_metered(self) -> bool:
        """Whether downloads wait while the system calls the connection metered."""
        return self._flag("pause_metered", False)

    @pause_metered.setter
    def pause_metered(self, value: bool) -> None:
        self.store.setValue("pause_metered", "true" if value else "false")

    def _number(self, key: str, default: int) -> int:
        try:
            return int(self.store.value(key, default))
        except (TypeError, ValueError):
            return default

    @property
    def quality(self) -> int | None:
        """The video height to ask for: None for the best, 0 for audio only."""
        value = self._number("quality", -1)
        return None if value < 0 else value

    @quality.setter
    def quality(self, value: int | None) -> None:
        self.store.setValue("quality", -1 if value is None else value)

    @property
    def clipboard_watch(self) -> bool:
        """Whether copied links are offered for download."""
        return self._flag("clipboard_watch", False)

    @clipboard_watch.setter
    def clipboard_watch(self, value: bool) -> None:
        self.store.setValue("clipboard_watch", "true" if value else "false")

    @property
    def playlist_limit(self) -> int:
        return self._number("playlist_limit", 0)

    @playlist_limit.setter
    def playlist_limit(self, value: int) -> None:
        self.store.setValue("playlist_limit", value)

    @property
    def view(self) -> View:
        """How the list was last filtered and sorted (the search is not remembered)."""

        def one_of(key: str, allowed, default: str) -> str:
            value = str(self.store.value(f"view/{key}", default))
            return value if value in allowed else default

        return View(
            status=one_of("status", STATUSES, "all"),
            type=one_of("type", TYPES, ""),
            site=str(self.store.value("view/site", "")),
            sort=one_of("sort", SORTS, "added"),
            ascending=self._flag("view/ascending", False),
            active_first=self._flag("view/active_first", True),
        )

    @view.setter
    def view(self, view: View) -> None:
        for key in ("status", "type", "site", "sort"):
            self.store.setValue(f"view/{key}", getattr(view, key))
        for key in ("ascending", "active_first"):
            self.store.setValue(f"view/{key}", "true" if getattr(view, key) else "false")

    @property
    def segments(self) -> int:
        try:
            value = int(self.store.value("segments", DEFAULT_SEGMENTS))
        except (TypeError, ValueError):
            return DEFAULT_SEGMENTS
        return max(1, min(value, MAX_SEGMENTS))

    @segments.setter
    def segments(self, value: int) -> None:
        self.store.setValue("segments", value)


def _host(url: str) -> str:
    return (urlsplit(url).hostname or "").removeprefix("www.")


@dataclass
class Ask:
    job_id: int
    url: str
    shown: bool = False
    height: int | None = None
    closed: bool = False


class AppService:
    """Use only from the thread that runs the event loop, like `Manager`."""

    def __init__(self, manager: Manager, settings: Settings):
        self.manager, self.settings = manager, settings
        self.pasted: set[int] = set()  # single links the user pasted here, not yet ended
        self.asks: dict[str, Ask] = {}  # pages opened in the browser to learn their qualities
        # set by the window, weakly: called with (token, title, heights) to let the user choose
        self.show_qualities: Callable[[], Callable | None] = lambda: None

    def ask_qualities(self, job_id: int, url: str) -> str:
        """The address to open so that the extension sends this page's qualities back."""
        token = secrets.token_urlsafe(12)
        self.asks[token] = Ask(job_id, url)
        return f"{url.split('#')[0]}#grabbit-ask={token}"

    def offer_qualities(self, token: str, url: str, heights: object, title: str) -> None:
        ask, show = self.asks.get(token), self.show_qualities()
        if ask is None or show is None or _host(url) != _host(ask.url):
            raise ValueError("Grabbit did not ask about this page.")
        if not isinstance(heights, list):
            raise ValueError("heights must be a list")
        found = {h for h in heights[:50] if type(h) is int and 0 <= h < 10_000}
        if not found:
            raise ValueError("No qualities were found.")
        if not ask.shown:  # a reloaded page asks again: one dialog is enough
            ask.shown = True
            show(token, title[:200], sorted(found, reverse=True))

    def choose_quality(self, token: str, height: int | None) -> None:
        """The user's choice; None if they closed the dialog."""
        if ask := self.asks.get(token):
            ask.height, ask.closed = height, height is None

    def picked(self, token: str) -> dict:
        ask = self.asks.get(token)
        if ask is None or ask.closed:
            return {"state": "cancelled"}
        if ask.height is None:
            return {"state": "waiting"}
        return {"state": "chosen", "height": ask.height}

    def answered(self, token: str) -> int | None:
        """The chosen video was sent: the failed job it replaces, once."""
        ask = self.asks.get(token)
        if ask is None or ask.height is None:
            return None
        return self.asks.pop(token).job_id

    def add_download(
        self,
        url: str,
        headers: Mapping[str, str] | None = None,
        filename_hint: str | None = None,
        *,
        folder: Path | str | None = None,
        segments: int | None = None,
        kind: str | None = None,
        page_url: str | None = None,
        max_height: int | None = None,
        categorize: bool | None = None,
        title: str | None = None,
        dedupe: bool = False,
        needs_link: bool = False,
    ) -> int:
        """Queue a download and return its id. Raises ValueError for bad input.

        `filename_hint` may come from a web page: only its last path component is used.
        """
        # A value nobody chose (none, or just the app's own default) is left to the site's
        # rule; anything else the user picked wins over it.
        rule = self.manager.rule_for(url)
        folder = self._folder(rule, folder)
        # An empty name leaves a trailing separator, which tells the engine "directory".
        dest = os.path.join(folder, safe_name(filename_hint or ""))
        if segments is None or (rule and rule.max_segments and segments == self.settings.segments):
            segments = None if rule and rule.max_segments else self.settings.segments
        return self.manager.add(
            url,
            headers,
            dest,
            segments=segments,
            kind=kind,
            page_url=page_url,
            max_height=max_height,
            categorize=self.settings.categorize if categorize is None else categorize,
            title=title,
            dedupe=dedupe,
            needs_link=needs_link,
        )

    def _folder(self, rule, folder: Path | str | None) -> Path:
        """Where a download goes: the folder asked for, else the site rule's, else the app's."""
        chosen = Path(folder).expanduser() if folder else None
        if chosen is None or chosen == self.settings.folder:
            if rule and rule.folder:
                return Path(rule.folder).expanduser()
            return self.settings.folder
        return chosen

    def add_entry(
        self, entry: Entry, title: str | None, folder: Path | str, max_height: int | None
    ) -> int:
        """Queue a listed video; with a playlist `title`, numbered, in a folder of that name."""
        url, ext = choose(entry, max_height)
        kind = entry.kind
        if max_height == 0 and category(f"x{ext}") != "Audio":
            url, ext, kind = entry.url, ".m4a", "ytdlp"  # yt-dlp takes the sound out
        if title is not None:
            folder = self._folder(self.manager.rule_for(url), folder)
            folder /= folder_name(title)
        return self.add_download(
            url,
            {"Referer": entry.referer} if entry.referer else None,
            file_name(replace(entry, ext=ext), numbered=title is not None),
            folder=folder,
            kind=kind,
            page_url=url if kind == "ytdlp" else None,
            max_height=max_height,
            categorize=None if title is None else False,  # a playlist stays in its folder
        )

    def listed(self) -> set[str]:
        """Addresses (without their scheme) of the downloads in the list, cancelled ones aside."""
        return {_bare(job.url) for job in self.manager.list() if job.status != "cancelled"}

    def has_entry(self, entry: Entry, listed: set[str]) -> bool:
        """Whether this video, in any quality, is among `listed()`."""
        return any(_bare(url) in listed for url in (entry.url, *(v[1] for v in entry.variants)))

    def note_takeover(self, job_id: int) -> None:
        """Remember a download the browser handed over, until the user was told where it went."""
        self.settings.takeovers = self.settings.takeovers | {job_id: self.manager.get(job_id).url}

    def saved_takeovers(self, jobs: list[Job]) -> list[Job]:
        """Handed-over downloads among `jobs` that have finished, each returned once."""
        waiting = self.settings.takeovers
        if not waiting:
            return []
        # a removed job's number can be given to another: the address has to match too
        mine = {job.id: job for job in jobs if waiting.get(job.id) == job.url}
        done = [job for job in mine.values() if job.status == "done"]
        left = {job_id: waiting[job_id] for job_id, job in mine.items() if job.status != "done"}
        if left != waiting:
            self.settings.takeovers = left
        return done

    def jobs(self) -> list[Job]:
        return self.manager.list()

    async def remove(self, job_id: int, *, delete_file: bool = False) -> None:
        """Delete a job, cancelling it first. Finished files stay unless `delete_file`."""
        await self.manager.remove(job_id, delete_file=delete_file)

    async def forget_hidden(self) -> None:
        """Delete the jobs that versions without `Manager.remove` only hid from the list."""
        hidden = set(str(self.settings.store.value("hidden", "")).split())
        if not hidden:
            return
        for job in self.manager.list():
            # The creation time keeps a recreated database (ids restart at 1) from matching.
            if f"{job.id}@{job.created_at}" in hidden:
                with suppress(KeyError, ValueError):  # busy: it shows up again, remove it there
                    await self.manager.remove(job.id)
        self.settings.store.remove("hidden")
        self.settings.store.sync()

    # --- queue priority, batch controls, pacing, speed presets

    async def pause_many(self, job_ids: list[int]) -> int:
        return await self.manager.pause_many(job_ids)

    def resume_many(self, job_ids: list[int]) -> int:
        return self.manager.resume_many(job_ids)

    def move(self, job_ids: list[int], where: str, among: list[int]) -> None:
        self.manager.move(job_ids, where, among)

    async def resume_only_site(self, site: str) -> tuple[int, int]:
        return await self.manager.resume_only_site(site)

    async def pause_except_site(self, site: str) -> int:
        return await self.manager.pause_except_site(site)

    def retry_failed(self) -> int:
        return self.manager.retry_failed()

    def host_pacing_snapshot(self) -> list[dict]:
        return self.manager.host_pacing_snapshot()

    @property
    def site_order(self) -> list[str]:
        return self.manager.site_order

    def set_site_order(self, hosts: list[str]) -> list[str]:
        return self.manager.set_site_order(hosts)

    def prioritize_site(self, host: str) -> list[str]:
        return self.manager.prioritize_site(host)

    def move_site_priority(self, host: str, delta: int) -> list[str]:
        return self.manager.move_site_priority(host, delta)

    @property
    def speed_preset(self) -> str:
        return self.manager.speed_preset

    def set_speed_preset(self, preset: str) -> None:
        self.manager.set_speed_preset(preset)

    @property
    def default_site_jobs(self) -> int:
        return self.manager.default_site_jobs

    def set_default_site_jobs(self, limit: int) -> None:
        self.manager.set_default_site_jobs(limit)

    @property
    def site_concurrency(self) -> dict[str, int]:
        return self.manager.site_concurrency

    def set_site_concurrency(self, host: str, limit: int | None) -> None:
        self.manager.set_site_concurrency(host, limit)


def _bare(url: str) -> str:
    return url.partition("://")[2]
