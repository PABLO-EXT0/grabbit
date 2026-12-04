"""What the window (and, from Phase 4, IPC) asks the application to do."""

import os
from collections.abc import Mapping
from contextlib import suppress
from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import QSettings, QStandardPaths

from grabbit.core.api import DEFAULT_SEGMENTS, MAX_SEGMENTS, Job, Manager
from grabbit.core.playlist import Entry, choose, file_name, folder_name
from grabbit.core.probe import safe_name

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


class AppService:
    """Use only from the thread that runs the event loop, like `Manager`."""

    def __init__(self, manager: Manager, settings: Settings):
        self.manager, self.settings = manager, settings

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
    ) -> int:
        """Queue a download and return its id. Raises ValueError for bad input.

        `filename_hint` may come from a web page: only its last path component is used.
        """
        folder = Path(folder or self.settings.folder).expanduser()
        # An empty name leaves a trailing separator, which tells the engine "directory".
        dest = os.path.join(folder, safe_name(filename_hint or ""))
        segments = self.settings.segments if segments is None else segments
        return self.manager.add(
            url,
            headers,
            dest,
            segments=segments,
            kind=kind,
            page_url=page_url,
            max_height=max_height,
            categorize=self.settings.categorize if categorize is None else categorize,
        )

    def add_entry(
        self, entry: Entry, title: str | None, folder: Path | str, max_height: int | None
    ) -> int:
        """Queue a listed video; with a playlist `title`, numbered, in a folder of that name."""
        url, ext = choose(entry, max_height)
        folder = Path(folder or self.settings.folder)
        if title is not None:
            folder /= folder_name(title)
        return self.add_download(
            url,
            {"Referer": entry.referer} if entry.referer else None,
            file_name(replace(entry, ext=ext), numbered=title is not None),
            folder=folder,
            kind=entry.kind,
            page_url=url if entry.kind == "ytdlp" else None,
            max_height=max_height,
            categorize=None if title is None else False,  # a playlist stays in its folder
        )

    def listed(self) -> set[str]:
        """Addresses (without their scheme) of the downloads in the list, cancelled ones aside."""
        return {_bare(job.url) for job in self.manager.list() if job.status != "cancelled"}

    def has_entry(self, entry: Entry, listed: set[str]) -> bool:
        """Whether this video, in any quality, is among `listed()`."""
        return any(_bare(url) in listed for url in (entry.url, *(v[1] for v in entry.variants)))

    def jobs(self) -> list[Job]:
        return self.manager.list()

    async def remove(self, job_id: int) -> None:
        """Delete a job, cancelling it first. Finished files stay on disk."""
        await self.manager.remove(job_id)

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


def _bare(url: str) -> str:
    return url.partition("://")[2]
