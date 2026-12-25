"""Handing finished files to PABLO's other apps: VidSize, Boxcar and Cueform.

Each of them writes its own launch path, one line, to `<data>/vortexmc-apps/<name>` when it
starts. Running that with file paths as arguments hands them over, also while it is open.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from .categories import category
from .osutil import WINDOWS, start_detached

SONGS = frozenset({".aac", ".flac", ".m4a", ".mp3", ".ogg", ".opus", ".wav"})  # what Cueform takes


@dataclass(frozen=True)
class App:
    key: str
    name: str
    get: str  # where to get it
    takes: str  # for the person: what it takes

    def accepts(self, path: Path) -> bool:
        if self.key == "vidsize":
            return category(path.name) == "Video"
        if self.key == "cueform":
            return path.suffix.lower() in SONGS
        return True


APPS = (
    App("vidsize", "VidSize", "https://github.com/PABLO-EXT0/VidSize/releases", "videos"),
    App("boxcar", "Boxcar", "https://github.com/PABLO-EXT0/Boxcar/releases", "any file"),
    App("cueform", "Cueform", "https://github.com/PABLO-EXT0/Cueform/releases", "music"),
)


def registry(env=os.environ) -> Path:
    if WINDOWS:
        base = env.get("APPDATA") or Path.home() / "AppData" / "Roaming"
    else:
        base = env.get("XDG_DATA_HOME") or Path.home() / ".local" / "share"
    return Path(base) / "vortexmc-apps"


def launcher(app: App) -> Path | None:
    """The installed app's program, or None when it is missing or has never been started."""
    try:
        line = (registry() / app.key).read_text(encoding="utf-8-sig").strip()
    except (OSError, UnicodeError):
        return None
    program = Path(line)
    return program if line and program.is_absolute() and program.is_file() else None


def send(program: Path, paths: list[Path]) -> None:
    """Raises OSError when the app cannot be started."""
    start_detached([str(program), *(str(path.absolute()) for path in paths)])
