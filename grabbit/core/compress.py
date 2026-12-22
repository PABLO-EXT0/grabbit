"""Re-encode a finished video to H.265 (or H.264 when ffmpeg lacks libx265) to save space.

`compress_video` writes a smaller sibling `<name>.compress.tmp` and leaves the original alone;
the caller swaps it in as the very last step (`Result.output`), so an error, a cancel or a
crash never costs the user the download.
"""

import asyncio
import contextlib
import json
import logging
import os
import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from .categories import EXTENSIONS, category
from .osutil import find_tool, low_priority, lower_priority, quiet

log = logging.getLogger(__name__)

PRESETS = ("off", "light", "balanced", "small")
CRF = {"light": 24, "balanced": 28, "small": 32}
CRF_X264 = {"light": 23, "balanced": 26, "small": 29}
AUDIO_ONLY = {".mp3", ".m4a", ".aac", ".flac", ".wav", ".ogg", ".opus", ".wma", ".mka"}
_TEXT_SUBS = {"subrip", "srt", "ass", "ssa", "mov_text", "webvtt", "text"}
# Besides the Video folder's own. A file without a suffix is judged by what is in it.
VIDEO_SUFFIXES = {f".{e}" for e in EXTENSIONS["Video"].split()} | {
    "", ".asf", ".divx", ".f4v", ".m2ts", ".mts", ".rmvb", ".vob",
}  # fmt: skip
TMP_SUFFIX = ".compress.tmp"
BACKUP_SUFFIX = ".compress.bak"  # the original, while the compressed file takes its place
DURATION_SLACK = 1.0  # seconds a faithful copy may differ from its source
# What ffmpeg says (at -v error) when it could not read everything; it still exits with 0.
_DAMAGE = re.compile(
    rb"error while decoding|invalid data found|invalid nal unit|corrupt|concealing|partial file"
    rb"|ended prematurely|error (?:submitting|processing) packet|decode_slice_header"
    rb"|missing picture"
    rb"|non-existing [sp]ps|no frame!|header missing|is not allocated|error decoding",
    re.I,
)
_HIGH_DEPTH = re.compile(r"1[0246](le|be)$|^p0?[0-9]1[0246]|^x2(rgb|bgr)10")
_HDR = {"smpte2084", "arib-std-b67"}
_encoders: dict[str, bool] = {}


@dataclass
class Result:
    status: str  # "compressed", "skipped" or "failed"
    reason: str = ""
    before: int = 0
    after: int = 0
    output: Path | None = None  # the finished temp file when status == "compressed"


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


def encoder_threads(x265: bool) -> list[str]:
    n = str(thread_count())
    if x265:
        return ["-x265-params", f"pools={n}:frame-threads=1", "-threads", n]
    return ["-threads", n]


def thread_count() -> int:
    """Half the cores (at least one), so a compression leaves the rest of the PC alone."""
    return max(1, (os.cpu_count() or 2) // 2)


async def _run_ffmpeg(
    command: list[str], on_progress: Callable[[float], None] | None, total: float
):
    """Run ffmpeg at low priority, reporting out_time / total through `on_progress`.

    Returns (exit code, whether it complained that some of the input could not be read)."""
    process = await asyncio.create_subprocess_exec(
        *command,
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        **(quiet() | low_priority()),
    )
    lower_priority(process.pid)
    errors = asyncio.create_task(_damaged(process.stderr))  # drained, so the pipe never fills
    try:
        assert process.stdout is not None
        async for raw in process.stdout:
            key, _, value = raw.decode(errors="replace").strip().partition("=")
            if on_progress and total > 0 and key in ("out_time_us", "out_time_ms"):
                with contextlib.suppress(ValueError):
                    on_progress(min(1.0, max(0.0, int(value) / 1e6 / total)))
        await process.wait()
        damaged = await errors
    except BaseException:  # cancelled: don't leave ffmpeg running
        errors.cancel()
        with contextlib.suppress(ProcessLookupError):
            process.kill()
        await process.wait()
        raise
    return process.returncode, damaged


async def _damaged(stream: asyncio.StreamReader) -> bool:
    found, rest = False, b""
    while chunk := await stream.read(65536):
        *lines, rest = (rest + chunk).split(b"\n")
        found = found or any(map(_DAMAGE.search, lines))
    return found or bool(_DAMAGE.search(rest))


async def has_x265(ffmpeg: str) -> bool:
    if ffmpeg not in _encoders:
        try:
            code, out = await _run(ffmpeg, "-hide_banner", "-encoders")
            _encoders[ffmpeg] = code == 0 and b"libx265" in out
        except OSError:
            return False
    return _encoders[ffmpeg]


async def _probe(ffprobe: str, src: Path) -> tuple[list[dict], float]:
    code, out = await _run(
        ffprobe, "-v", "error", "-of", "json", str(src),
        "-show_entries",
        "stream=index,codec_type,codec_name,pix_fmt,color_transfer"
        ":stream_disposition=attached_pic:format=duration,format_name",
    )  # fmt: skip
    if code != 0:
        raise ValueError("unreadable")
    data = json.loads(out)
    try:
        duration = float(data.get("format", {}).get("duration") or 0)
    except ValueError:
        duration = 0.0
    container = data.get("format", {}).get("format_name", "")
    return data.get("streams", []), duration, container


def _videos(streams: list[dict]) -> list[dict]:
    """The video streams, without cover art."""
    return [
        s
        for s in streams
        if s.get("codec_type") == "video" and not s.get("disposition", {}).get("attached_pic")
    ]


def _kinds(streams: list[dict]) -> tuple[int, int, int]:
    """How many video, audio and subtitle streams: what a compressed copy must keep."""
    kinds = [s.get("codec_type") for s in streams]
    return len(_videos(streams)), kinds.count("audio"), kinds.count("subtitle")


def _is_picture(container: str) -> bool:
    return "image2" in container or "_pipe" in container or container in ("gif", "apng")


def _deep_or_hdr(stream: dict) -> bool:
    """10 bits or more, or an HDR transfer curve: 8-bit 4:2:0 output would lose it."""
    return bool(_HIGH_DEPTH.search(stream.get("pix_fmt", ""))) or (
        stream.get("color_transfer") in _HDR
    )


async def _unfaithful(ffprobe: str, tmp: Path, streams: list[dict], duration: float) -> str:
    """Why `tmp` must not replace its source; "" if it holds all of it."""
    if duration <= 0:
        return "the length of the original is unknown, so the copy can't be checked"
    copied, length, _ = await _probe(ffprobe, tmp)
    if _kinds(copied) != _kinds(streams):
        return "streams are missing from the copy"
    if abs(length - duration) > DURATION_SLACK:
        return f"the copy is {length:.0f} s long, the original {duration:.0f} s"
    return ""


def _size(path: Path) -> int:
    try:
        return path.stat().st_size
    except OSError:
        return 0


def _final_suffix(src: Path) -> str:
    name = src.name.removesuffix(".part")
    return Path(name).suffix.lower()


def output_suffix(src: Path) -> str:
    """The suffix the compressed file must carry: it is MKV or MP4 data, whatever `src` was."""
    return ".mkv" if _final_suffix(src) == ".mkv" else ".mp4"


def remove_stale_tmp(src: Path) -> None:
    """Delete a leftover temp file from an interrupted compression of `src`."""
    with contextlib.suppress(OSError):
        src.with_name(src.name + TMP_SUFFIX).unlink()


async def compress_video(
    src: Path,
    preset: str,
    ffmpeg: str,
    ffprobe: str | None = None,
    on_progress: Callable[[float], None] | None = None,
) -> Result:
    """Compress `src` (maybe a `.part` file) into a sibling temp file; `src` is never touched.

    ffmpeg runs at low priority on half the cores; `on_progress` gets the fraction done (0..1).
    """
    if preset not in CRF:
        return Result("skipped", "off")
    suffix = _final_suffix(src)
    if suffix in AUDIO_ONLY:
        return Result("skipped", "audio file")
    if suffix == ".webm":
        return Result("skipped", "webm cannot hold H.265")
    # documents, archives and pictures; an unknown "name.v2" is left alone as well
    if category(f"x{suffix}") != "Video" and suffix not in VIDEO_SUFFIXES:
        return Result("skipped", "not a video")
    tmp = src.with_name(src.name + TMP_SUFFIX)
    keep = False
    remove_stale_tmp(src)
    try:
        before = (await asyncio.to_thread(src.stat)).st_size
        ffprobe = ffprobe or find_tool("ffprobe")
        if not ffprobe:
            return Result("failed", "ffprobe is not installed", before)
        try:
            streams, duration, container = await _probe(ffprobe, src)
        except ValueError:
            if suffix:
                raise
            return Result("skipped", "not a video", before)
        if _is_picture(container):
            return Result("skipped", "not a video", before)
        videos = _videos(streams)
        if not videos:
            return Result("skipped", "no video", before)
        if videos[0].get("codec_name") in ("hevc", "av1"):
            return Result("skipped", "already efficient", before)
        if any(map(_deep_or_hdr, videos)):
            return Result("skipped", "10-bit or HDR video, kept as it is", before)
        audios = [s for s in streams if s.get("codec_type") == "audio"]
        subs = [s for s in streams if s.get("codec_type") == "subtitle"]
        mkv = suffix == ".mkv"
        if not mkv and any(s.get("codec_name") not in _TEXT_SUBS for s in subs):
            return Result("skipped", "image subtitles", before)
        x265 = await has_x265(ffmpeg)
        command = [ffmpeg, "-v", "error", "-nostats", "-progress", "pipe:1", "-y", "-i", str(src)]
        for s in videos + audios + subs:  # cover art and data streams are left out
            command += ["-map", f"0:{s['index']}"]
        command += ["-c:v", "libx265" if x265 else "libx264", "-preset", "medium"]
        command += ["-crf", str((CRF if x265 else CRF_X264)[preset]), "-pix_fmt", "yuv420p"]
        command += encoder_threads(x265)
        if x265 and not mkv:
            command += ["-tag:v", "hvc1"]
        for n, s in enumerate(audios):
            if s.get("codec_name") == "aac":
                command += [f"-c:a:{n}", "copy"]
            else:
                command += [f"-c:a:{n}", "aac", f"-b:a:{n}", "128k"]
        if subs:
            command += ["-c:s", "copy" if mkv else "mov_text"]
        if not mkv:
            command += ["-movflags", "+faststart"]
        command += ["-f", "matroska" if mkv else "mp4", str(tmp)]
        code, damaged = await _run_ffmpeg(command, on_progress, duration)
        after = await asyncio.to_thread(_size, tmp)
        if code != 0 or after == 0:
            return Result("failed", f"ffmpeg exited {code}", before)
        if damaged:
            return Result("failed", "the video is damaged: ffmpeg could not read all of it", before)
        if after >= before:
            return Result("skipped", "no smaller", before, after)
        if reason := await _unfaithful(ffprobe, tmp, streams, duration):
            return Result("failed", reason, before, after)
        keep = True
        return Result("compressed", "", before, after, tmp)
    except (OSError, ValueError) as error:
        return Result("failed", repr(error))
    finally:
        if not keep:
            with contextlib.suppress(OSError):
                tmp.unlink()
