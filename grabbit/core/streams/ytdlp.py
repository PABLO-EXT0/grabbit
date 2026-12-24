"""The fallback for pages whose manifest Grabbit can't handle: let yt-dlp try the page.

Only on the user's request. yt-dlp is told to leave DRM-protected formats alone. It gets no
cookies, except those of a browser the user chose in Settings (off by default): yt-dlp reads
them on this machine and sends each only to the site it belongs to. The ones captured for a
media server are never passed on, they are not for whatever the page leads to.
"""

import asyncio
import dataclasses
import os
import shutil
import sqlite3
from collections import deque
from contextlib import suppress
from pathlib import Path

import httpx

from ..db import Database, Job
from ..osutil import find_tool, kill_group, own_session, replace
from ..probe import FetchError, probe, safe_name, scoped
from ..ratelimit import TokenBucket
from ..segmenter import download, part_path, parts_dir, reserve, retrying, unique_path
from ..toolbox import toolbox
from . import kvs
from .base import DRM_MESSAGE, StreamError, best, output_name, title_name
from .facebook import LOGIN_REQUIRED, is_login_error, resolve
from .firefox import cookie_options
from .lifeline import tie
from .mux import tools

PROGRESS = (
    "download:grabbit:%(progress.downloaded_bytes)s %(progress.total_bytes)s"
    " %(progress.total_bytes_estimate)s %(progress.speed)s %(progress.eta)s"
)
# H.264 with AAC plays everywhere; sites offer it up to 1080p.
SORT = "vcodec:h264,lang,quality,{}fps,hdr:12,acodec:aac"
GONE_TRIES = 3
GONE_WAIT = 5.0  # seconds before asking a site again for links it called gone
BROWSERS = ("brave", "chrome", "chromium", "edge", "firefox", "opera", "vivaldi")
SIGN_IN = (
    "The site wants proof that you are not a robot. Open it in your browser and sign in, then"
    " choose that browser under Settings, Use browser's sign-in, and try again. In Firefox,"
    " use a normal tab to sign in, not a container or private one. YouTube can restrict an account"
    " that is used for downloading: a spare one is safer."
)


def explain(reason: str) -> str:
    """The message for a failed run: yt-dlp's own, or advice when the site asks for a sign-in."""
    low = reason.lower()
    if "not a bot" in low:
        return SIGN_IN
    if is_login_error(reason):
        return LOGIN_REQUIRED
    return f"yt-dlp: {reason[:300]}"


def usable(job: Job) -> bool:
    """Whether yt-dlp may be offered for this job. Never for protected content."""
    return bool(
        job.kind == "stream"
        and job.status == "failed"
        and job.page_url
        and job.error != DRM_MESSAGE
        and find_tool("yt-dlp")
    )


async def download_link(db: Database, job: Job, client, **options) -> None:
    """A typed address that may be anything: a web page goes to yt-dlp, the rest is a file."""
    page = False
    try:
        info = await retrying(
            lambda: probe(client, job.url, job.headers),
            lambda: 0,
            options["retries"],
            options["backoff"],
        )
        page = (info.content_type or "").partition(";")[0].strip().lower() == "text/html"
    except FetchError as error:
        if error.status in (None, 429) or not find_tool("yt-dlp"):
            raise
        page = True  # sites often refuse a plain client; yt-dlp knows how to ask
    if page and find_tool("yt-dlp"):
        # Back into the queue, so that the limits on page downloads apply to it.
        db.update(job.id, only_if="running", kind="ytdlp", page_url=job.url, status="queued")
        return
    db.update(job.id, kind="file")
    job.kind = "file"
    await download(db, job, client, **options)


async def _kvs_direct(db: Database, job: Job, client, seen: dict | None = None, **options) -> bool:
    """Download a KVS video page's MP4 itself, no yt-dlp. False if the page is not one.

    A page that is not confirmed KVS, or that shows a browser check, is left to yt-dlp;
    `seen["challenge"]` then tells the caller about the check."""
    page = job.page_url or job.url
    if job.max_height == 0 or not kvs.worth_trying(page):
        return False
    # The job's cookies were captured for job.url, which need not be the page's host.
    for_page = scoped(job.headers, httpx.URL(job.url), httpx.URL(page))
    for attempt in range(2):  # the signed links can expire: ask once more
        try:
            video = await kvs.resolve(page, client, for_page)
        except kvs.Challenge:
            if seen is not None:
                seen["challenge"] = True
            return False  # yt-dlp may still get through
        except StreamError:
            return False  # let yt-dlp try
        if video is None:
            return False
        _, url, ext = best(
            list(video.variants),
            job.max_height,
            lambda v: v[0],
            lambda v: v[0],
        )
        headers = scoped(for_page, httpx.URL(page), httpx.URL(url))
        headers = {k: v for k, v in headers.items() if k.lower() != "referer"}
        headers["Referer"] = video.url
        # a copy: the stored job stays the page, so that a retry asks for fresh links
        direct = dataclasses.replace(job, url=url, headers=headers, kind="file")
        title = title_name(video.title or job.title or "")
        reserve(db, direct, title + ext if title else output_name(url))
        try:
            await download(db, direct, client, **options)
        except FetchError as error:
            if attempt or error.status not in (403, 404, 410):
                raise
            continue
        return True
    return True


async def download_ytdlp(
    db: Database,
    job: Job,
    client,
    *,
    retries: int,
    backoff: float,
    interval: float,
    report,
    limiters: tuple[TokenBucket, ...] = (),
) -> None:
    seen: dict = {}
    options = dict(retries=retries, backoff=backoff, interval=interval, report=report)
    if await _kvs_direct(db, job, client, seen, limiters=limiters, **options):
        return
    try:
        await _download_with_ytdlp(
            db, job, seen, interval=interval, retries=retries, report=report, limiters=limiters
        )
    except StreamError as error:
        if str(error) != DRM_MESSAGE and (
            seen.get("challenge") or await _checked(job, client, str(error))
        ):
            raise StreamError(kvs.CHALLENGE) from error
        raise


async def _checked(job: Job, client, error: str) -> bool:
    """Whether a refused page is a browser check, for an address that gave no hint of its kind."""
    if "403" not in error:
        return False
    page = job.page_url or job.url
    try:
        status, html, final = await kvs.load(
            client, page, scoped(job.headers, httpx.URL(job.url), httpx.URL(page))
        )
    except StreamError:
        return False
    return kvs.classify(status, html, final) == "challenge"


async def _download_with_ytdlp(
    db: Database, job: Job, seen: dict, *, retries, interval, report, limiters=()
):
    program = find_tool("yt-dlp")
    if not program:
        raise StreamError("yt-dlp is not installed.")
    await toolbox.ensure("ffmpeg", "Deno")
    ffmpeg, _ = tools()
    audio = job.max_height == 0
    suffix = ".m4a" if audio else ".mp4"
    path = reserve(
        db, job, str(Path(output_name(job.url, job.title)).with_suffix(suffix)), suffix=suffix
    )
    work = parts_dir(path)
    options = [
        *("--ignore-config", "--no-allow-unplayable-formats", "--no-playlist"),
        *("--newline", "--progress", "--progress-template", PROGRESS),
        *("--ffmpeg-location", ffmpeg, "--abort-on-unavailable-fragments"),
        # Relative to the working folder: yt-dlp would expand "$VAR" in a path given to it.
        *("-o", "video.%(ext)s", "--retries", str(retries)),
        *("--print-to-file", "after_move:%(title).100B", "title.txt"),
        # Back off: many queued videos from one site soon meet its request limit.
        *("--retry-sleep", "http:exp=1:30", "--retry-sleep", "extractor:exp=1:30"),
    ]
    # yt-dlp can't share our buckets: the tightest cap at its start is the best it can be told.
    if rates := [bucket.rate for bucket in limiters if bucket.rate]:
        options += ["--limit-rate", str(min(rates))]
    if audio:
        options += ["-f", "bestaudio/best", "-x", "--audio-format", "m4a"]
    else:
        options += ["--merge-output-format", "mp4", "--remux-video", "mp4", "-S"]
        if job.max_height:
            options.append(f"res:{job.max_height}," + SORT.format(""))
        else:
            options.append(SORT.format("res,"))
    for name, value in job.headers.items():
        if option := {"user-agent": "--user-agent", "referer": "--referer"}.get(name.lower()):
            options += [option, value]
    page_url = await resolve(
        job.page_url, job.headers, browser=db.setting("cookies_from_browser", "")
    )  # Facebook share links redirect
    for attempt in range(1, GONE_TRIES + 1):
        work.mkdir(exist_ok=True)  # yt-dlp resumes from what is already in it
        (work / "title.txt").unlink(missing_ok=True)
        # A new copy of the cookies for each run, so that a retry sees the newest.
        async with cookie_options(
            db.setting("cookies_from_browser", ""), db.setting("cookies_file", "")
        ) as cookies:
            command = [program, *options, *cookies, "--", page_url]
            code, errors = await _run(command, work, db, job.id, interval, report)
        if not code:
            break
        reason = next((e for e in reversed(errors) if e.startswith("ERROR")), None)
        reason = reason or (errors[-1] if errors else f"exit code {code}")
        if "drm" in reason.lower():
            raise StreamError(DRM_MESSAGE)
        if "HTTP Error 410" not in reason or attempt == GONE_TRIES:
            raise StreamError(explain(reason))
        # The links the site handed out have expired: start over and ask for new ones.
        shutil.rmtree(work, ignore_errors=True)
        await asyncio.sleep(GONE_WAIT)
    result = work / f"video{suffix}"
    if not result.is_file():
        raise StreamError(f"yt-dlp finished without producing an {suffix[1:]} file")
    size = result.stat().st_size
    target = _titled(db, job, path, work / "title.txt")
    replace(result, part_path(target))
    db.update(job.id, path=target, size=size, downloaded=size)
    if target != path:
        part_path(path).unlink(missing_ok=True)
        shutil.rmtree(work, ignore_errors=True)


def _titled(db: Database, job: Job, path: Path, note: Path) -> Path:
    """A free name made from the video's title, next to `path`. `path` itself without a title,
    or when a file name was asked for."""
    if not (job.dest.endswith(os.sep) or os.path.isdir(job.dest)):
        return path
    try:
        title = note.read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return path
    title = safe_name(title.replace("/", "_").replace("\\", "_"))
    if title in ("", "NA"):
        title = title_name(job.title or "")  # the page's own title, as the next best name
        if not title:
            return path
    target = path.with_name(safe_name(title + path.suffix))
    return path if target == path else unique_path(target, db.claimed_paths(job.id))


async def _run(command, work: Path, db, job_id: int, interval: float, report):
    """One yt-dlp run: its exit code and the last lines it wrote to stderr."""
    process = await asyncio.create_subprocess_exec(
        *command,
        cwd=work,
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        **own_session(),  # so that stopping also stops the ffmpeg it starts
    )
    errors = deque(maxlen=20)
    untie = tie(process.pid)  # if Grabbit is killed or crashes, yt-dlp goes with it
    try:
        async with asyncio.TaskGroup() as readers:  # both pipes, so neither fills up
            readers.create_task(_progress(db, job_id, process.stdout, interval, report))
            readers.create_task(_keep(process.stderr, errors))
        await process.wait()
    finally:
        if process.returncode is None:
            kill_group(process.pid)
            await process.wait()
        untie()
    return process.returncode, errors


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
