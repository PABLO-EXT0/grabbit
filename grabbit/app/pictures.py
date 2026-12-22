"""The picture of each download, for the Big screen look.

A video's picture is, in this order: the site's own preview picture, once the download runs; a
frame of the finished file; and otherwise a drawn stand-in (`art.leader`), which every download
has from the first moment. Pictures are a decoration: nothing here may disturb a download, so
every failure is quiet and ends in the stand-in.

Only the interface uses this module. It reads jobs, never changes them.

No site is asked for anything while a metered connection is being waited out (`hold`), or at all
when `GRABBIT_NO_PICTURE_LOOKUPS` is set in the environment (the tests set it).
"""

from __future__ import annotations

import asyncio
import hashlib
import html
import logging
import os
import re
import weakref
from collections import OrderedDict
from functools import partial
from pathlib import Path
from urllib.parse import parse_qs, urljoin, urlsplit

import httpx
from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QImage

from grabbit.core.api import Job
from grabbit.core.osutil import data_dir, find_tool, kill_group, own_session

from . import art, joblist

log = logging.getLogger(__name__)

MAX_W, MAX_H = 1280, 720  # what is kept on the disk
SMALL_W, SMALL_H = 384, 216  # what lists show
KEEP_LARGE, KEEP_SMALL = 6, 400  # pictures held in memory
OFF_SWITCH = "GRABBIT_NO_PICTURE_LOOKUPS"  # set to anything: never ask a site for a picture
PAGE_BYTES, PICTURE_BYTES = 600_000, 8_000_000
FRAME_SECONDS = 25.0
YOUTUBE = re.compile(r"(?:^|\.)(?:youtube\.com|youtube-nocookie\.com)$")
META = re.compile(r"<meta\s[^>]*>", re.I)
ATTRIBUTE = re.compile(r"""([\w:-]+)\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>]+))""")
WANTED = ("og:image:secure_url", "og:image", "twitter:image", "twitter:image:src")
IMAGES = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp"}


def youtube_picture(url: str) -> str | None:
    """YouTube's own preview picture: its address follows from the video's id."""
    try:
        parts = urlsplit(url)
    except ValueError:
        return None
    host, path = parts.hostname or "", parts.path.strip("/").split("/")
    video = ""
    if host == "youtu.be":
        video = path[0]
    elif YOUTUBE.search(host):
        if path[0] in ("shorts", "embed", "live") and len(path) > 1:
            video = path[1]
        else:
            video = parse_qs(parts.query).get("v", [""])[0]
    return f"https://i.ytimg.com/vi/{video}/hqdefault.jpg" if _ID.fullmatch(video) else None


_ID = re.compile(r"[\w-]{11}")


def page_picture(text: str, base: str) -> str | None:
    """The preview picture a web page names for itself, for when its link is shared."""
    found: dict[str, str] = {}
    for tag in META.findall(text):
        values = {m[1].lower(): m[2] or m[3] or m[4] or "" for m in ATTRIBUTE.finditer(tag)}
        name = (values.get("property") or values.get("name") or "").lower()
        if name in WANTED and values.get("content"):
            found.setdefault(name, html.unescape(values["content"]).strip())
    for name in WANTED:
        if name in found:
            address = urljoin(base, found[name])
            if address.startswith(("http://", "https://")):
                return address
    return None


def label_of(job: Job) -> str:
    """The short word on a stand-in: the file's extension, or VIDEO or AUDIO for a page."""
    if job.kind in ("stream", "ytdlp") and not job.path:
        return "AUDIO" if job.max_height == 0 else "VIDEO"
    ext = os.path.splitext(joblist.name(job))[1].lstrip(".").upper()
    return ext if 1 < len(ext) <= 5 and ext.isalnum() else "FILE"


class Pictures(QObject):
    """Finds, keeps and hands out the pictures. `changed` tells which job has a new one."""

    changed = Signal(int)

    def __init__(self, folder: Path | None = None, *, network: bool | None = None):
        super().__init__()
        self.folder = folder or data_dir() / "pictures"
        # off: never ask a site for a picture
        self.network = not os.environ.get(OFF_SWITCH) if network is None else network
        self.held = False  # a metered connection is being waited out
        self._stopped = False
        self._large: OrderedDict[str, QImage] = OrderedDict()
        self._small: OrderedDict[str, QImage] = OrderedDict()
        self._missing: set[str] = set()  # looked for on the disk and not there
        self._tried: set[tuple[str, str]] = set()  # (job, source): each is asked once a session
        self._tasks: dict[str, asyncio.Task] = {}
        self._asking: set[str] = set()  # the lookups among them that talk to a site
        self._gate = asyncio.Semaphore(1)  # one at a time: a decoration waits its turn

    # --- handing out

    @staticmethod
    def key(job: Job) -> str:
        # Ids restart when a database is recreated; the creation time tells the two apart.
        return hashlib.sha1(f"{job.id}|{job.created_at}|{job.url}".encode()).hexdigest()[:24]

    def has(self, job: Job) -> bool:
        """Whether there is a real picture, not only a stand-in."""
        return self._find(job, small=True) is not None

    def large(self, job: Job) -> QImage:
        found = self._find(job, small=False)
        return found if found is not None else self.stand_in(job)

    def small(self, job: Job) -> QImage:
        found = self._find(job, small=True)
        return found if found is not None else self.stand_in(job, small=True)

    @staticmethod
    def stand_in(job: Job, *, small: bool = False) -> QImage:
        image = art.leader(joblist.site_of(job), label_of(job))
        return _small_leader(image) if small else image

    def _find(self, job: Job, *, small: bool) -> QImage | None:
        key, memory = self.key(job), self._small if small else self._large
        if key in memory:
            memory.move_to_end(key)
            return memory[key]
        if key in self._missing:
            return None
        image = QImage(str(self.folder / f"{key}.jpg"))
        if image.isNull():
            self._missing.add(key)
            return None
        return self._remember(key, image, small)

    def _remember(self, key: str, image: QImage, small: bool) -> QImage:
        memory, keep = (self._small, KEEP_SMALL) if small else (self._large, KEEP_LARGE)
        memory[key] = _fit(image, SMALL_W, SMALL_H) if small else image
        while len(memory) > keep:
            memory.popitem(last=False)
        return memory[key]

    # --- finding

    def want(self, job: Job) -> None:
        """Look for this job's picture in the background, if there is a way not tried yet."""
        key = self.key(job)
        if self._stopped or key in self._tasks or self.has(job):
            return
        source = self._source(job)
        if source is None or (key, source) in self._tried:
            return
        self._tried.add((key, source))
        try:
            task = asyncio.get_running_loop().create_task(self._look(job, key, source))
        except RuntimeError:  # no event loop: only stand-ins (for example in a test)
            return
        self._tasks[key] = task
        if source == "site":
            self._asking.add(key)
        task.add_done_callback(partial(self._finished, key))

    def _finished(self, key: str, task: asyncio.Task) -> None:
        if self._tasks.get(key) is task:
            del self._tasks[key]
            self._asking.discard(key)

    def _source(self, job: Job) -> str | None:
        if job.status == "done" and job.path:
            return "file"
        # Asked only while the job runs: the site is being talked to anyway, and a long queue
        # must not turn into hundreds of page visits.
        page = job.page_url or (job.url if job.kind == "ytdlp" else "")
        online = self.network and not self.held
        if online and job.status == "running" and page.startswith(("http://", "https://")):
            return "site"
        return None

    async def _look(self, job: Job, key: str, source: str) -> None:
        try:
            async with self._gate:
                image = await (self._frame(job.path) if source == "file" else self._ask(job))
        except (OSError, ValueError, httpx.HTTPError, httpx.InvalidURL) as error:
            log.debug("no picture for job %s: %s", job.id, type(error).__name__)
            return
        if image is None or image.isNull() or min(image.width(), image.height()) < 32:
            return
        self._store(key, _fit(image, MAX_W, MAX_H))
        self.changed.emit(job.id)

    def _store(self, key: str, image: QImage) -> None:
        self._missing.discard(key)
        self._remember(key, image, small=False)
        self._remember(key, image, small=True)
        try:
            self.folder.mkdir(mode=0o700, parents=True, exist_ok=True)
            image.save(str(self.folder / f"{key}.jpg"), "JPG", 86)
        except OSError:  # a full disk: it stays in memory
            log.debug("cannot keep a picture", exc_info=True)

    async def _ask(self, job: Job) -> QImage | None:
        """The site's own picture. No cookies are sent: a page that needs them has none for us."""
        page = job.page_url or job.url
        headers = {
            name: value for name, value in job.headers.items() if name.lower() == "user-agent"
        }
        async with httpx.AsyncClient(timeout=12, follow_redirects=True, headers=headers) as client:
            address = youtube_picture(page)
            if address is None:
                body, final, kind = await _read(client, page, PAGE_BYTES, whole=False)
                if "html" not in kind:
                    return None
                address = page_picture(body.decode("utf-8", "replace"), final)
            if address is None:
                return None
            client.headers["Referer"] = page
            body, _, kind = await _read(client, address, PICTURE_BYTES, whole=True)
        return QImage.fromData(body) if kind.startswith("image/") else None

    async def _frame(self, path: Path) -> QImage | None:
        """A frame of a finished video, or the cover inside a finished song."""
        if path.suffix.lower() in IMAGES:
            return QImage(str(path))
        ffmpeg = find_tool("ffmpeg")
        if not ffmpeg or joblist.category(path.name) not in ("Video", "Audio"):
            return None
        for start in ("12", "0"):  # past the opening black; short clips from the beginning
            command = [
                *(ffmpeg, "-nostdin", "-v", "error", "-ss", start, "-i", str(path)),
                *("-map", "0:v:0", "-frames:v", "1", "-vf", f"scale='min({MAX_W},iw)':-2"),
                *("-f", "image2pipe", "-c:v", "png", "-"),
            ]
            process = await asyncio.create_subprocess_exec(
                *command,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL,
                **own_session(),
            )
            try:
                output, _ = await asyncio.wait_for(process.communicate(), FRAME_SECONDS)
            except TimeoutError:
                return None
            finally:
                if process.returncode is None:
                    kill_group(process.pid)
                    await process.wait()
            if output:
                return QImage.fromData(output)
        return None

    # --- tidying

    def forget_except(self, jobs: list[Job]) -> None:
        """Delete the pictures of downloads that are no longer listed."""
        keys = {self.key(job) for job in jobs}
        for key, task in self._tasks.items():
            if key not in keys:
                task.cancel()
        keep = {f"{key}.jpg" for key in keys}
        try:
            for file in self.folder.glob("*.jpg"):
                if file.name not in keep:
                    file.unlink(missing_ok=True)
        except OSError:
            log.debug("cannot tidy the pictures", exc_info=True)

    def hold(self, held: bool) -> None:
        """While `held`, no site is asked; lookups under way are dropped and tried later."""
        if held == self.held:
            return
        self.held = held
        if held:
            for key in self._asking:
                self._tasks[key].cancel()
                self._tried.discard((key, "site"))

    def stop(self) -> None:
        """Start nothing more and drop what is under way: the app is quitting."""
        self._stopped = True
        for task in self._tasks.values():
            task.cancel()

    async def close(self) -> None:
        """Like `stop`, and wait until the lookups (and any ffmpeg they run) have ended."""
        tasks = list(self._tasks.values())
        self.stop()
        await asyncio.gather(*tasks, return_exceptions=True)


async def _read(
    client: httpx.AsyncClient, url: str, most: int, *, whole: bool
) -> tuple[bytes, str, str]:
    """Up to `most` bytes of an address, its final address and its type."""
    body = bytearray()
    async with client.stream("GET", url) as response:
        response.raise_for_status()
        async for chunk in response.aiter_bytes():
            body += chunk
            if len(body) > most:
                if whole:
                    raise ValueError("too big for a picture")
                break
        kind = response.headers.get("Content-Type", "").lower()
        return bytes(body), str(response.url), kind


def _fit(image: QImage, width: int, height: int) -> QImage:
    if image.width() <= width and image.height() <= height:
        return image
    return image.scaled(
        width,
        height,
        Qt.AspectRatioMode.KeepAspectRatio,
        Qt.TransformationMode.SmoothTransformation,
    )


_leaders: dict[int, QImage] = {}


def _small_leader(image: QImage) -> QImage:
    key = image.cacheKey()
    if key not in _leaders:
        _leaders[key] = _fit(image, SMALL_W, SMALL_H)
    return _leaders[key]


_shared: weakref.WeakKeyDictionary[object, Pictures] = weakref.WeakKeyDictionary()


def of(service) -> Pictures:
    """The pictures that every page of one window shares."""
    if service not in _shared:
        _shared[service] = Pictures()
    return _shared[service]
