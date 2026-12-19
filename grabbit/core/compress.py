"""Re-encode a finished video to H.265 (or H.264 when ffmpeg lacks libx265) to save space.

The original is replaced only when ffmpeg succeeds and the result is smaller, so an error
or a cancel never costs the user the download.
"""

import asyncio
import contextlib
import json
import logging
import os
from dataclasses import dataclass
from pathlib import Path

from .osutil import find_tool, quiet

log = logging.getLogger(__name__)

PRESETS = ("off", "light", "balanced", "small")
CRF = {"light": 24, "balanced": 28, "small": 32}
CRF_X264 = {"light": 23, "balanced": 26, "small": 29}
AUDIO_ONLY = {".mp3", ".m4a", ".aac", ".flac", ".wav", ".ogg", ".opus", ".wma", ".mka"}
_MATROSKA = {".mkv", ".webm"}
_encoders: dict[str, bool] = {}


@dataclass
class Result:
    status: str  # "compressed", "skipped" or "failed"
    reason: str = ""
    before: int = 0
    after: int = 0


async def _run(*command: str) -> tuple[int, bytes]:
    process = await asyncio.create_subprocess_exec(
        *command,
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
        **quiet(),
    )
    try:
        out, _ = await process.communicate()
    except BaseException:  # cancelled: don't leave ffmpeg running
        with contextlib.suppress(ProcessLookupError):
            process.kill()
        await process.wait()
        raise
    return process.returncode, out


async def has_x265(ffmpeg: str) -> bool:
    if ffmpeg not in _encoders:
        try:
            code, out = await _run(ffmpeg, "-hide_banner", "-encoders")
            _encoders[ffmpeg] = code == 0 and b"libx265" in out
        except OSError:
            return False
    return _encoders[ffmpeg]


async def _probe(ffprobe: str, src: Path) -> list[dict]:
    code, out = await _run(
        ffprobe, "-v", "error", "-show_entries", "stream=codec_type,codec_name", "-of", "json",
        str(src),
    )  # fmt: skip
    if code != 0:
        raise ValueError("unreadable")
    return json.loads(out).get("streams", [])


def _size(path: Path) -> int:
    try:
        return path.stat().st_size
    except OSError:
        return 0


def _final_suffix(src: Path) -> str:
    name = src.name.removesuffix(".part")
    return Path(name).suffix.lower()


async def compress_video(src: Path, preset: str, ffmpeg: str, ffprobe: str | None = None) -> Result:
    """Compress `src` in place (it may be a `.part` file named after its final path)."""
    if preset not in CRF:
        return Result("skipped", "off")
    suffix = _final_suffix(src)
    if suffix in AUDIO_ONLY:
        return Result("skipped", "audio file")
    tmp = src.with_name(src.name + ".compress.tmp")
    try:
        before = (await asyncio.to_thread(src.stat)).st_size
        ffprobe = ffprobe or find_tool("ffprobe")
        if not ffprobe:
            return Result("failed", "ffprobe is not installed", before)
        streams = await _probe(ffprobe, src)
        videos = [s for s in streams if s.get("codec_type") == "video"]
        if not videos:
            return Result("skipped", "no video", before)
        if videos[0].get("codec_name") in ("hevc", "av1"):
            return Result("skipped", "already efficient", before)
        x265 = await has_x265(ffmpeg)
        mkv = suffix in _MATROSKA
        command = [ffmpeg, "-v", "error", "-y", "-i", str(src), "-map", "0:v:0", "-map", "0:a?"]
        if suffix == ".mkv":
            command += ["-map", "0:s?"]
        command += ["-c:v", "libx265" if x265 else "libx264", "-preset", "medium"]
        command += ["-crf", str((CRF if x265 else CRF_X264)[preset]), "-pix_fmt", "yuv420p"]
        if x265:
            command += ["-tag:v", "hvc1"] if not mkv else []
        audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
        if audio and audio.get("codec_name") == "aac":
            command += ["-c:a", "copy"]
        else:
            command += ["-c:a", "aac", "-b:a", "128k"]
        if suffix == ".mkv":
            command += ["-c:s", "copy"]
        if not mkv:
            command += ["-movflags", "+faststart"]
        command += ["-f", "matroska" if mkv else "mp4", str(tmp)]
        code, _ = await _run(*command)
        after = await asyncio.to_thread(_size, tmp)
        if code != 0 or after == 0:
            return Result("failed", f"ffmpeg exited {code}", before)
        if after >= before:
            return Result("skipped", "no smaller", before, after)
        await asyncio.to_thread(os.replace, tmp, src)
        return Result("compressed", "", before, after)
    except (OSError, ValueError) as error:
        return Result("failed", repr(error))
    finally:
        with contextlib.suppress(OSError):
            tmp.unlink()
