"""What the window (and, from Phase 4, IPC) asks the application to do."""

import os
from collections.abc import Mapping
from contextlib import suppress
from pathlib import Path

from PySide6.QtCore import QSettings, QStandardPaths

from grabbit.core.api import DEFAULT_SEGMENTS, MAX_SEGMENTS, Job, Manager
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
            categorize=self.settings.categorize,
        )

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
