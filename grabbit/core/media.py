"""Pictures and lengths of finished media files, made with ffmpeg."""

from __future__ import annotations

import asyncio
from pathlib import Path

from .categories import category
from .osutil import find_tool, kill_group, own_session

TIMEOUT = 25.0  # seconds ffmpeg gets for one look at a file
IMAGES = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp"}


async def frame(path: Path, max_width: int = 1280) -> bytes | None:
    """A PNG frame of a video, or the cover inside a song. A picture is returned as it is."""
    try:
        if path.suffix.lower() in IMAGES:
            return await asyncio.to_thread(path.read_bytes)
        ffmpeg = find_tool("ffmpeg")
        if not ffmpeg or category(path.name) not in ("Video", "Audio"):
            return None
        for start in ("12", "0"):  # past the opening black; short clips from the beginning
            output = await _run(
                *(ffmpeg, "-nostdin", "-v", "error", "-ss", start, "-i", str(path)),
                *("-map", "0:v:0", "-frames:v", "1", "-vf", f"scale='min({max_width},iw)':-2"),
                *("-f", "image2pipe", "-c:v", "png", "-"),
            )
            if output:
                return output
    except OSError:
        return None
    return None


async def duration(path: Path) -> float | None:
    """The length in seconds of a video or song."""
    ffprobe = find_tool("ffprobe")
    if not ffprobe or category(path.name) not in ("Video", "Audio"):
        return None
    try:
        output = await _run(
            ffprobe, "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)
        )
        return float(output or "")
    except (OSError, ValueError):
        return None


async def _run(*command: str) -> bytes | None:
    """What the command wrote, or None if it took too long. Never left running."""
    process = await asyncio.create_subprocess_exec(
        *command,
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
        **own_session(),
    )
    try:
        output, _ = await asyncio.wait_for(process.communicate(), TIMEOUT)
    except TimeoutError:
        return None
    finally:
        if process.returncode is None:
            kill_group(process.pid)
            await process.wait()
    return output
