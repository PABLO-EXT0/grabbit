"""Join the downloaded parts into one mp4 with ffmpeg, copying the codecs.

ffmpeg only ever sees local files we wrote, opened with a protocol and format whitelist,
so nothing a server sends can make it read other files or open connections.
"""

import asyncio
import os
import shutil
from pathlib import Path

from ..osutil import find_tool, quiet
from ..toolbox import toolbox
from .base import StreamError

MISSING = "ffmpeg is not installed. Install it to download streams."
_SAFE = [
    *("-protocol_whitelist", "file"),
    *("-format_whitelist", "concat,mpegts,mov,aac,mp3,matroska,webm"),
]
CHUNK = 1024 * 1024


def tools() -> tuple[str, str]:
    """Paths of ffmpeg and ffprobe; GRABBIT_FFMPEG overrides the ffmpeg used."""
    ffmpeg = find_tool(os.environ.get("GRABBIT_FFMPEG", "ffmpeg"))
    ffprobe = find_tool("ffprobe")
    if not (ffmpeg and ffprobe):
        if problem := toolbox.problems.get("ffmpeg"):
            raise StreamError(f"Streams need ffmpeg, which could not be downloaded: {problem}")
        raise StreamError(MISSING)
    return ffmpeg, ffprobe


async def mux(tracks: list[list[list[Path]]], work: Path, out: Path) -> None:
    """`tracks` hold groups of part files; one track, or video then audio."""
    ffmpeg, ffprobe = tools()
    work, out = work.absolute(), out.absolute()  # noqa: ASYNC240 - no I/O
    inputs = []  # (format, file)
    for t, groups in enumerate(tracks):
        joined = []
        for g, files in enumerate(groups):
            if len(files) == 1:
                joined.append(files[0])
                continue
            # shortcut: needs room for a second copy; use the concat protocol if that bites
            target = work / f"{t}-{g}.joined"
            with open(target, "wb") as sink:  # noqa: ASYNC230 - opening is instant
                for file in files:  # one thread call per part, so cancelling stays quick
                    await asyncio.to_thread(_append, sink, file)
            joined.append(target)
        formats = [_sniff(file) for file in joined]
        if len(joined) == 1:
            inputs.append((formats[0], joined[0]))
            continue
        listing = work / f"{t}.ffconcat"
        listing.write_text(
            "ffconcat version 1.0\n" + "".join(f"file '{file.name}'\n" for file in joined)
        )
        inputs.append(("concat", listing))

    offsets = [0.0] * len(inputs)
    if len(inputs) > 1:
        # ffmpeg starts every input at zero, which would lose the audio/video offset.
        starts = [await _start_time(ffprobe, *item) for item in inputs]
        offsets = [start - min(starts) for start in starts]

    command = [ffmpeg, "-nostdin", "-hide_banner", "-v", "error", "-y"]
    for (form, file), offset in zip(inputs, offsets, strict=True):
        if offset:
            command += ["-itsoffset", f"{offset:.6f}"]
        command += [*_SAFE, "-f", form, "-i", f"file:{file}"]
    maps = ("0:v:0", "1:a:0") if len(inputs) > 1 else ("0:v?", "0:a?")
    command += [arg for stream in maps for arg in ("-map", stream)]
    command += ["-c", "copy", "-movflags", "+faststart", "-f", "mp4", f"file:{out}"]
    await _run(command)
    if not out.stat().st_size:  # noqa: ASYNC240 - one stat
        raise StreamError("ffmpeg produced an empty file")


def _append(sink, file: Path) -> None:
    with open(file, "rb") as source:
        shutil.copyfileobj(source, sink, CHUNK)


def _sniff(file: Path) -> str:
    """The demuxer for a file, from its first bytes; anything unexpected is refused."""
    with open(file, "rb") as source:
        head = source.read(16)
        if head[:3] == b"ID3" and len(head) >= 10:  # packed audio: look behind the tag
            size = 0
            for byte in head[6:10]:
                size = size << 7 | byte & 0x7F
            source.seek(10 + size)
            return "aac" if _adts(source.read(2)) else "mp3"
    if head[:1] == b"\x47":
        return "mpegts"
    if head[4:8] in (b"ftyp", b"styp", b"moof", b"moov", b"sidx", b"emsg"):
        return "mov"
    if head[:4] == b"\x1a\x45\xdf\xa3":
        return "matroska"
    if _adts(head):
        return "aac"
    if len(head) > 1 and head[0] == 0xFF and head[1] & 0xE0 == 0xE0:
        return "mp3"
    raise StreamError("Unsupported segment format")


def _adts(head: bytes) -> bool:
    return len(head) > 1 and head[0] == 0xFF and head[1] & 0xF6 == 0xF0


async def _start_time(ffprobe: str, form: str, file: Path) -> float:
    out = await _run(
        [ffprobe, "-v", "error", "-show_entries", "format=start_time", "-of", "csv=p=0"]
        + [*_SAFE, "-f", form, f"file:{file}"]
    )
    try:
        return float(out)
    except ValueError:  # "N/A"
        return 0.0


async def _run(command: list[str]) -> str:
    process = await asyncio.create_subprocess_exec(
        *command,
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        **quiet(),
    )
    try:
        out, errors = await process.communicate()
    finally:
        if process.returncode is None:
            process.kill()
            await process.wait()
    if process.returncode:
        tail = " ".join(errors.decode(errors="replace").split("\n")[-4:]).strip()
        raise StreamError(f"ffmpeg failed: {tail or process.returncode}")
    return out.decode(errors="replace").strip()
