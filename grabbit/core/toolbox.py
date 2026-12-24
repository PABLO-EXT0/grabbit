"""The programs Grabbit needs beside it, fetched by Grabbit itself (Windows).

yt-dlp ships inside the packaged app. ffmpeg (with ffprobe) and Deno, which yt-dlp needs for
YouTube, are fetched once into %LOCALAPPDATA%\\Grabbit\\tools. Each is a fixed version whose
SHA-256 is written here: anything else is refused. A program already on PATH is used as it is.
"""

import asyncio
import hashlib
import logging
import shutil
import tempfile
import zipfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

import httpx

from . import update
from .osutil import find_tool, replace, windows_root

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Tool:
    name: str
    url: str  # a zip
    sha256: str
    programs: tuple[str, ...]  # their names in the zip, in whatever folder


# To move to a newer version change the address and the checksum: installed copies follow.
# `python -m tests.windows_tools` (CI) fetches and runs them.
TOOLS = (
    Tool(
        "ffmpeg",
        "https://github.com/GyanD/codexffmpeg/releases/download/9.1/ffmpeg-9.1-essentials_build.zip",
        "b9bbbb3acece000cbeec994f856649354e52c773807841e78908374b24d658fd",
        ("ffmpeg.exe", "ffprobe.exe"),
    ),
    Tool(
        "Deno",
        "https://files.pythonhosted.org/packages/3a/c6/b5170c7e5b9dc6953bd2eaa3d0ddbf1225ae1ec4edefee79eb86a98c14fd/deno-2.9.10-py3-none-win_amd64.whl",
        "d3adbccdb1e5e33d3ba738f75ae9ad690957dd82da461510a87cee5131042b66",
        ("deno.exe",),
    ),
)


class ToolError(Exception):
    """Why a program could not be fetched; what was there before is as it was."""


def folder() -> Path:
    return windows_root() / "tools"


def _note(tool: Tool) -> Path:
    """Says which version Grabbit put there. Programs the user put there have none."""
    return folder() / f"{tool.name.lower()}.sha256"


def needed(tool: Tool) -> bool:
    try:
        if _note(tool).read_text("utf-8").strip() != tool.sha256:
            return True
    except (OSError, ValueError):
        pass
    return not all(find_tool(Path(program).stem) for program in tool.programs)


async def install(
    tool: Tool,
    http: httpx.AsyncClient,
    report: Callable[[int, int], None] = lambda done, total: None,
) -> None:
    """Fetch, check and unpack one tool."""
    try:
        folder().mkdir(parents=True, exist_ok=True)
        work = Path(tempfile.mkdtemp(prefix="fetch-", dir=folder()))
    except OSError as error:
        raise ToolError(str(error)) from error
    try:
        archive = work / "archive.zip"
        digest, done = hashlib.sha256(), 0
        async with http.stream("GET", tool.url) as response:
            response.raise_for_status()
            total = int(response.headers.get("Content-Length") or 0)
            with open(archive, "wb") as file:  # noqa: ASYNC230 (short local writes)
                async for chunk in response.aiter_bytes():
                    done += len(chunk)
                    if done > update.MAX_SIZE:
                        raise ToolError(f"{tool.name} is implausibly large.")
                    digest.update(chunk)
                    file.write(chunk)
                    report(done, total)
        if digest.hexdigest() != tool.sha256:
            raise ToolError(f"The download of {tool.name} is damaged or not the original.")
        await asyncio.to_thread(_unpack, tool, archive, work)
    except (httpx.HTTPError, OSError, zipfile.BadZipFile) as error:
        raise ToolError(str(error) or type(error).__name__) from error
    finally:
        shutil.rmtree(work, ignore_errors=True)


def _unpack(tool: Tool, archive: Path, work: Path) -> None:
    with zipfile.ZipFile(archive) as zipped:
        members = {PurePosixPath(name).name: name for name in zipped.namelist()}
        for program in tool.programs:
            if program not in members:
                raise ToolError(f"The download of {tool.name} has no {program}.")
            with zipped.open(members[program]) as source, open(work / program, "wb") as target:
                shutil.copyfileobj(source, target, 1 << 20)
    for program in tool.programs:  # only once all of them are there
        replace(work / program, folder() / program)
    _note(tool).write_text(tool.sha256, "utf-8")


class Toolbox:
    """Fetches what is missing, one download for all who wait. Off until the installed app
    turns it on: a checkout and Linux use the system's programs."""

    def __init__(self, tools=TOOLS, client=update.client):
        self.tools, self.client = tools, client
        self.enabled = False
        self.tell: Callable[[str], None] = lambda text: None  # news for the user
        self.problems: dict[str, str] = {}
        self._tasks: dict[str, asyncio.Task] = {}
        self._percent: dict[str, int] = {}

    def enable(self, tell: Callable[[str], None]) -> None:
        self.enabled, self.tell = True, tell
        for leftover in folder().glob("fetch-*"):  # Grabbit was killed during a download
            shutil.rmtree(leftover, ignore_errors=True)

    async def ensure(self, *names: str) -> None:
        """Wait until these are there, or until fetching them failed (see `problems`)."""
        if not self.enabled:
            return
        waiting = []
        for tool in self.tools:
            if tool.name not in names:
                continue
            task = self._tasks.get(tool.name)
            if task:
                self.tell(f"Waiting for {tool.name} ({self._percent.get(tool.name, 0)}%).")
            elif await asyncio.to_thread(needed, tool):
                # someone else may have started it during the look
                task = self._tasks.get(tool.name) or self._start(tool)
            if task:
                waiting.append(task)
        if waiting:
            await asyncio.wait(waiting)  # cancelling one who waits leaves the download alone

    async def ensure_all(self) -> None:
        await self.ensure(*(tool.name for tool in self.tools))

    def _start(self, tool: Tool) -> asyncio.Task:
        task = self._tasks[tool.name] = asyncio.ensure_future(self._fetch(tool))
        task.add_done_callback(lambda _: self._tasks.pop(tool.name, None))
        return task

    async def _fetch(self, tool: Tool) -> None:
        def report(done: int, total: int) -> None:
            self._percent[tool.name] = 100 * done // total if total else 0

        self.tell(f"Getting {tool.name}, which videos need. This happens once.")
        try:
            async with self.client() as http:
                await install(tool, http, report)
        except ToolError as error:
            log.warning("could not fetch %s: %s", tool.name, error)
            self.problems[tool.name] = str(error)
            self.tell(f"Could not get {tool.name}: {error} The next video tries again.")
        else:
            log.info("fetched %s", tool.name)
            self.problems.pop(tool.name, None)
            self.tell(f"{tool.name} is ready.")
        finally:
            self._percent.pop(tool.name, None)

    def cancel(self) -> list[asyncio.Task]:
        tasks = list(self._tasks.values())
        for task in tasks:
            task.cancel()
        return tasks


toolbox = Toolbox()
