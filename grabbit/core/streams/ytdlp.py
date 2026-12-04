"""The fallback for pages whose manifest Grabbit can't handle: let yt-dlp try the page.

Only on the user's request. yt-dlp is told to leave DRM-protected formats alone, and it gets
no cookies: they were captured for the media server, not for whatever the page leads to.
"""

import asyncio
import sqlite3
from collections import deque
from contextlib import suppress

from ..db import Database, Job
from ..osutil import find_tool, kill_group, own_session, replace
from ..segmenter import part_path, parts_dir, reserve
from .base import DRM_MESSAGE, StreamError, output_name
from .mux import tools

PROGRESS = (
    "download:grabbit:%(progress.downloaded_bytes)s %(progress.total_bytes)s"
    " %(progress.total_bytes_estimate)s %(progress.speed)s %(progress.eta)s"
)


def usable(job: Job) -> bool:
    """Whether yt-dlp may be offered for this job. Never for protected content."""
    return bool(
        job.kind == "stream"
        and job.status == "failed"
        and job.page_url
        and job.error != DRM_MESSAGE
        and find_tool("yt-dlp")
    )


async def download_ytdlp(
    db: Database, job: Job, client, *, retries: int, backoff: float, interval: float, report
) -> None:
    program = find_tool("yt-dlp")
    if not program:
        raise StreamError("yt-dlp is not installed.")
    ffmpeg, _ = tools()
    path = reserve(db, job, output_name(job.url), suffix=".mp4")
    work = parts_dir(path)
    work.mkdir(exist_ok=True)  # yt-dlp resumes from what is already in it
    options = [
        *("--ignore-config", "--no-allow-unplayable-formats", "--no-playlist"),
        *("--newline", "--progress", "--progress-template", PROGRESS),
        *("--ffmpeg-location", ffmpeg, "--merge-output-format", "mp4", "--remux-video", "mp4"),
        # Relative to the working folder: yt-dlp would expand "$VAR" in a path given to it.
        *("-o", "video.%(ext)s", "--retries", str(retries)),
        # Back off: many queued videos from one site soon meet its request limit.
        *("--retry-sleep", "http:exp=1:30", "--retry-sleep", "extractor:exp=1:30"),
    ]
    if job.max_height:
        options += ["-S", f"res:{job.max_height}"]
    for name, value in job.headers.items():
        if option := {"user-agent": "--user-agent", "referer": "--referer"}.get(name.lower()):
            options += [option, value]
    # shortcut: if Grabbit itself is killed, yt-dlp runs on; tie their lifetimes if that bites
    process = await asyncio.create_subprocess_exec(
        program,
        *options,
        "--",
        job.page_url,
        cwd=work,
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        **own_session(),  # so that stopping also stops the ffmpeg it starts
    )
    errors = deque(maxlen=20)

    try:
        async with asyncio.TaskGroup() as readers:  # both pipes, so neither fills up
            readers.create_task(_progress(db, job.id, process.stdout, interval, report))
            readers.create_task(_keep(process.stderr, errors))
        await process.wait()
    finally:
        if process.returncode is None:
            kill_group(process.pid)
            await process.wait()
    if process.returncode:
        reason = next((e for e in reversed(errors) if e.startswith("ERROR")), None)
        reason = reason or (errors[-1] if errors else f"exit code {process.returncode}")
        if "drm" in reason.lower():
            raise StreamError(DRM_MESSAGE)
        raise StreamError(f"yt-dlp: {reason[:300]}")
    result = work / "video.mp4"
    if not result.is_file():
        raise StreamError("yt-dlp finished without producing an mp4 file")
    size = result.stat().st_size
    replace(result, part_path(path))
    db.update(job.id, size=size, downloaded=size)


async def _keep(stream, lines: deque) -> None:
    async for line in stream:
        lines.append(line.decode(errors="replace").strip())


async def _progress(db: Database, job_id: int, stream, interval: float, report) -> None:
    """Pass on the lines our --progress-template makes yt-dlp print."""
    loop = asyncio.get_running_loop()
    last = 0.0
    async for line in stream:
        prefix, _, rest = line.decode(errors="replace").partition("grabbit:")
        fields = rest.split()
        if prefix or len(fields) != 5 or loop.time() - last < interval:
            continue
        done, total, estimate, speed, eta = map(_number, fields)
        if done is None:
            continue
        last = loop.time()
        done = int(done)
        total = int(total or estimate or 0) or None
        with suppress(sqlite3.OperationalError):  # the next line records it
            db.update(job_id, downloaded=done, size=total)
        report(done, total, speed or 0.0, eta)


def _number(text: str) -> float | None:
    try:
        return float(text)
    except ValueError:  # yt-dlp prints NA for what it doesn't know
        return None
