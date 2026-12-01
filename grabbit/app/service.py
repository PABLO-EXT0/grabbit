"""What the window (and, from Phase 4, IPC) asks the application to do."""

import os
from collections.abc import Mapping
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
        return self.manager.add(url, headers, dest, segments=segments, kind=kind, page_url=page_url)

    def jobs(self) -> list[Job]:
        hidden = self._hidden()
        return [job for job in self.manager.list() if _key(job) not in hidden]

    async def remove(self, job_id: int) -> None:
        """Take a job off the list, cancelling it first. Finished files stay on disk."""
        if self.manager.get(job_id).status not in FINISHED:
            try:
                await self.manager.cancel(job_id)
            except ValueError:  # it may have finished in the meantime
                if self.manager.get(job_id).status not in FINISHED:
                    raise
        # shortcut: the engine can't delete jobs, so the row is only hidden; use a
        # Manager.remove() once the core has one.
        hidden = self._hidden() | {_key(self.manager.get(job_id))}
        self.settings.store.setValue("hidden", " ".join(sorted(hidden)))
        self.settings.store.sync()

    def _hidden(self) -> set[str]:
        return set(str(self.settings.store.value("hidden", "")).split())


def _key(job: Job) -> str:
    # The creation time keeps a recreated database (ids restart at 1) from inheriting entries.
    return f"{job.id}@{job.created_at}"
