"""Download a stream job: plan from the manifest, fetch the parts, mux them into .part.

Parts live in "<file>.parts/", each renamed into place only when complete (decrypted, and
recognised as media), so whatever is there can be skipped on resume. A DASH track that is one
large file is fetched as ranges of it, which are parts like any other.
"""

import asyncio
import filecmp
import hashlib
import json
import shutil
import sqlite3
from collections import deque
from contextlib import suppress
from dataclasses import replace as replace_part
from pathlib import Path
from xml.etree import ElementTree

import httpx
from cryptography.hazmat.primitives import padding
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

from ..db import Database, Job
from ..osutil import replace, sync_data
from ..probe import (
    TransientError,
    check_status,
    fetch,
    is_web_page,
    probe,
    scoped,
    web_page_error,
)
from ..ratelimit import TokenBucket, acquire_all
from ..segmenter import SPEED_WINDOW, part_path, parts_dir, reserve, retrying
from ..toolbox import toolbox
from . import dash, hls
from .base import DRM_MESSAGE, MAX_PARTS, Part, StreamError, Track, output_name
from .mux import _SAFE, _adts, _run, mux, tools

MAX_MANIFEST = 10 * 1024 * 1024
CHUNK = 4 * 1024 * 1024  # range size for a DASH track that is one file
HEAD = 512  # bytes looked at to recognise a part


class _BadPart(TransientError):
    """A successful answer that isn't the media asked for."""


class _WebPage(_BadPart):
    pass


async def download_stream(
    db: Database,
    job: Job,
    client: httpx.AsyncClient,
    *,
    retries: int,
    backoff: float,
    interval: float,
    report,
    limiters: tuple[TokenBucket, ...] = (),
) -> None:
    """Every bucket in `limiters` caps the speed of all transfers that share it."""
    await toolbox.ensure("ffmpeg")
    tools()  # say that ffmpeg is missing before downloading anything
    stream = _Stream(db, job, client, retries, backoff, limiters)
    tracks = await stream.plan()  # every DRM signal in the manifests is checked here
    path = reserve(db, job, output_name(job.url), suffix=".mp4")
    work = parts_dir(path)
    if stream.dash:
        await stream.split_files(tracks, work)
    files = [
        [[work / f"{t}-{g}-{i}" for i in range(len(group))] for g, group in enumerate(track)]
        for t, track in enumerate(tracks)
    ]
    items = [
        (part, file)
        for track, track_files in zip(tracks, files, strict=True)
        for group, group_files in zip(track, track_files, strict=True)
        for part, file in zip(group, group_files, strict=True)
    ]
    await stream.prepare(work, tracks, items)
    await stream.fetch_parts(items, files, interval, report)
    await mux(files, work, part_path(path))
    await _check_length(tracks, part_path(path), stream.dash)


async def _check_length(tracks: list[Track], out: Path, dash_stream: bool) -> None:
    """The video must be about as long as the manifest says."""
    lengths = [sum(p.duration for group in track for p in group) for track in tracks]
    expected = max(lengths)
    if not expected:
        return
    slack = max(2.0, expected * 0.05)
    if dash_stream:  # a numbered template rounds the last segment up
        slack += max(track[-1][-1].duration for track in tracks)
    command = [tools()[1], "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0"]
    out = out.absolute()  # noqa: ASYNC240 - no I/O
    found = await _run([*command, *_SAFE, "-f", "mov", f"file:{out}"])
    try:
        length = float(found)
    except ValueError:
        length = 0.0
    if length < expected - slack:
        raise StreamError(
            f"The video came out incomplete: {length:.0f} s of {expected:.0f} s. "
            "The downloaded parts are kept."
        )


class _Stream:
    def __init__(self, db, job: Job, client, retries: int, backoff: float, limiters=()):
        self.db, self.job, self.client = db, job, client
        self.retries, self.backoff, self.limiters = retries, backoff, limiters
        self.dash = False
        self.keys: dict[str, bytes] = {}
        self.received = self.done = 0

    # --- manifests

    async def plan(self) -> list[Track]:
        try:
            text, url = await self._text(self.job.url)
            if text.lstrip().startswith("#EXTM3U"):
                if not hls.is_master(text):
                    return [hls.parse_media(text, url)]
                chosen = hls.choose(text, url, self.job.max_height)
                return [hls.parse_media(*await self._text(u)) for u in chosen]
            if text.lstrip().startswith("<"):
                self.dash = True
                return dash.parse(text, url, self.job.max_height)
            raise StreamError("Could not read the stream manifest: not an HLS or DASH manifest")
        except (ValueError, KeyError, IndexError, OverflowError, ElementTree.ParseError,
                httpx.InvalidURL) as error:  # fmt: skip
            raise StreamError(f"Could not read the stream manifest: {error}") from None

    async def _text(self, url: str) -> tuple[str, str]:
        """The manifest at `url` and the address it was finally served from."""
        body, final = await self._retry(lambda: self._read(url, MAX_MANIFEST))
        return body.decode("utf-8-sig"), final

    async def _read(self, url: str, limit: int) -> tuple[bytes, str]:
        async with fetch(self.client, "GET", url, self._headers(url)) as (response, _):
            check_status(response)
            body = bytearray()
            async for chunk in response.aiter_bytes():
                body += chunk
                if len(body) > limit:
                    raise StreamError("The server sent far more data than expected")
            head = bytes(body[:2000]).removeprefix(b"\xef\xbb\xbf").lstrip()
            manifest = head.startswith(b"#EXTM3U") or b"<MPD" in head
            key = limit == 1024
            page = _html(head) or (is_web_page(response) and not manifest)
            if key:
                page = page and len(body) != 16
            # A first look at a typed address is left to the parser ("not a manifest").
            if page and (key or self.job.path or self.job.link_state):
                raise web_page_error()
            return bytes(body), str(response.url)

    def _headers(self, url: str) -> dict[str, str]:
        """Cookies and credentials only go where the manifest URL would have sent them."""
        return scoped(self.job.headers, httpx.URL(self.job.url), httpx.URL(url))

    async def _retry(self, attempt):
        return await retrying(attempt, lambda: 0, self.retries, self.backoff)

    # --- parts

    async def split_files(self, tracks: list[Track], work: Path) -> None:
        """Turn each one-file group into ranges of that file, where the server allows it."""
        chunked = _marker(work).get("chunked", False)
        for track in tracks:
            for g, group in enumerate(track):
                if len(group) != 1 or group[0].byterange or group[0].key:
                    continue
                part = group[0]

                async def look(part=part):
                    info = await probe(self.client, part.url, self._headers(part.url))
                    if info.web_page:
                        raise web_page_error()
                    if chunked and not (info.accept_ranges and info.size):
                        raise TransientError(
                            "The server can't resume this download right now; "
                            "the part already downloaded is kept"
                        )
                    return info

                info = await self._retry(look)
                size = info.size or 0
                if not info.accept_ranges or not 0 < size <= CHUNK * MAX_PARTS:
                    continue
                if size <= CHUNK and not chunked:
                    continue
                etag = info.etag if info.etag and not info.etag.startswith("W/") else None
                track[g] = [
                    replace_part(
                        part,
                        byterange=(start, min(CHUNK, size - start)),
                        continues=start > 0,
                        total=size,
                        validator=etag or info.last_modified,
                    )
                    for start in range(0, size, CHUNK)
                ]

    async def prepare(self, work: Path, tracks: list[Track], items) -> None:
        """Keep the parts in `work` if they belong to this plan, else start it afresh."""
        new = {
            "fingerprint": _fingerprint(tracks),
            "shape": _shape(tracks),
            "chunked": any(part.total for part, _ in items),
        }
        old = _marker(work)
        if old.get("fingerprint") != new["fingerprint"]:
            # A refreshed link may carry a new token in the path: compare the data itself.
            if old.get("shape") != new["shape"] or not await self._same_data(work, items):
                _empty(work)
        (work / "plan").write_text(json.dumps(new))

    async def _same_data(self, work: Path, items) -> bool:
        have = [(part, file) for part, file in items if file.exists()]
        have = [(p, f) for p, f in have if p.duration or p.total] or have
        if not have:
            return False
        check = work / "check"
        for part, file in dict.fromkeys((have[0], have[-1])):
            await self._load_keys([(part, file)])
            await self._fetch_part(part, check)
            same = filecmp.cmp(check, file, shallow=False)
            check.unlink()
            if not same:
                return False
        return True

    async def _load_keys(self, items) -> None:
        for url in dict.fromkeys(part.key[0] for part, _ in items if part.key):
            if url not in self.keys:
                key, _ = await self._retry(lambda u=url: self._read(u, 1024))
                if len(key) != 16:
                    raise StreamError("Could not decrypt: the key is not 16 bytes long")
                self.keys[url] = key

    async def fetch_parts(self, items, files, interval: float, report) -> None:
        total = len(items)
        # A bad part saved by an older version is fetched again.
        missing = [
            (part, file)
            for part, file in items
            if not file.exists() or not (part.continues or _media(_head(file)))
        ]
        self.done = total - len(missing)
        self.db.update(self.job.id, size=total, downloaded=self.done)
        ticker = asyncio.create_task(self._tick(total, interval, report))
        try:
            await self._load_keys(missing)
            # The first part of every group describes its codecs: check those before the rest.
            firsts = {group[0] for track in files for group in track}
            await self._parallel([item for item in missing if item[1] in firsts])
            if any(_encrypted_mp4(file) for file in firsts):
                raise StreamError(DRM_MESSAGE)
            await self._parallel([item for item in missing if item[1] not in firsts])
        finally:
            ticker.cancel()

    async def _parallel(self, items) -> None:
        pending = iter(items)

        async def worker():
            for part, file in pending:
                await self._fetch_part(part, file)
                self.done += 1
                with suppress(sqlite3.OperationalError):  # the next part records it
                    self.db.update(self.job.id, downloaded=self.done)

        try:
            async with asyncio.TaskGroup() as group:
                for _ in range(min(self.job.segments, len(items))):
                    group.create_task(worker())
        except BaseExceptionGroup as errors:
            raise errors.exceptions[0] from None

    async def _fetch_part(self, part: Part, file: Path) -> None:
        try:
            await self._retry(lambda: self._part(part, file))
        except _WebPage:  # every try: the link has most likely expired
            raise web_page_error() from None

    async def _part(self, part: Part, file: Path) -> None:
        temporary = file.with_name(file.name + ".tmp")
        extra = {}
        if part.byterange:
            start, length = part.byterange
            extra["Range"] = f"bytes={start}-{start + length - 1}"
            if part.validator:
                extra["If-Range"] = part.validator
        headers = self._headers(part.url)
        async with fetch(self.client, "GET", part.url, headers, extra) as (response, _):
            check_status(response)
            page = is_web_page(response)
            if part.byterange:
                got = response.headers.get("Content-Range", "")
                if page and response.status_code == 200:
                    raise _WebPage("The server answered with a web page instead of a segment")
                if (
                    response.status_code != 206
                    or not got.startswith(f"bytes {start}-{start + length - 1}/")
                    or (part.total and not got.endswith(f"/{part.total}"))
                ):
                    raise StreamError("The server ignored a byte range request")
            elif response.status_code != 200:
                raise StreamError(f"unexpected HTTP {response.status_code}")
            written = 0
            with open(temporary, "wb") as sink:  # noqa: ASYNC230 - small local writes
                async for chunk in response.aiter_bytes():
                    sink.write(chunk)
                    written += len(chunk)
                    self.received += len(chunk)
                    await acquire_all(self.limiters, len(chunk))
        if part.byterange and written != length:
            raise httpx.RemoteProtocolError("connection closed early")
        if not part.continues:
            head = _head(temporary)
            text = head.lstrip()
            if _html(text) or (page and (text.startswith(b"<") if part.key else not _media(head))):
                raise _WebPage("The server answered with a web page instead of a segment")
        await _to_the_end(self._seal, part, temporary, file)

    def _seal(self, part: Part, temporary: Path, file: Path) -> None:
        """Decrypt if needed, get the data onto the disk, then give it its final name."""
        if part.key:
            url, iv = part.key
            temporary.write_bytes(_decrypt(temporary.read_bytes(), self.keys[url], iv))
        if not part.continues and not _media(_head(temporary)):
            # A wrong key usually fails the padding check, but valid-looking padding can
            # still pass it and leave junk here: for an encrypted segment, say so.
            raise _BadPart(
                "Could not decrypt a segment: wrong key or damaged data"
                if part.key
                else "Unsupported segment format: not video or audio"
            )
        with open(temporary, "rb+") as handle:
            sync_data(handle.fileno())
        replace(temporary, file)

    async def _tick(self, total: int, interval: float, report) -> None:
        loop = asyncio.get_running_loop()
        samples = deque([(loop.time(), self.received, self.done)])
        while True:
            await asyncio.sleep(interval)
            now = loop.time()
            samples.append((now, self.received, self.done))
            while len(samples) > 2 and now - samples[0][0] > SPEED_WINDOW:
                samples.popleft()
            then, received, done = samples[0]
            speed = (self.received - received) / (now - then)
            rate = (self.done - done) / (now - then)
            eta = (total - self.done) / rate if rate else None
            report(self.done, total, speed, eta)


async def _to_the_end(call, *args) -> None:
    """Run `call` in a thread and, even when cancelled, only return once it has finished: a
    job that reads as failed or paused must have nothing still writing into its parts."""
    running = asyncio.ensure_future(asyncio.to_thread(call, *args))
    try:
        await asyncio.shield(running)
    except asyncio.CancelledError:
        while not running.done():
            with suppress(asyncio.CancelledError):
                await asyncio.wait([running])
        running.exception()  # looked at: the cancellation is what gets reported
        raise


def _decrypt(data: bytes, key: bytes, iv: bytes) -> bytes:
    """AES-128-CBC with PKCS7 padding, as HLS defines it."""
    try:
        decryptor = Cipher(algorithms.AES(key), modes.CBC(iv)).decryptor()
        plain = decryptor.update(data) + decryptor.finalize()
        unpadder = padding.PKCS7(128).unpadder()
        return unpadder.update(plain) + unpadder.finalize()
    except ValueError:
        raise _BadPart("Could not decrypt a segment: wrong key or damaged data") from None


def _fingerprint(tracks: list[Track]) -> str:
    """Identifies the plan, so parts from a different version of the stream aren't reused."""
    urls = {part.url for track in tracks for group in track for part in group}
    # Signed URLs change between visits: ignore host and query if paths alone are unique.
    paths = {url: httpx.URL(url).path for url in urls}
    names = paths if len(set(paths.values())) == len(urls) else {url: url for url in urls}
    plan = [
        [
            [
                (names[p.url], p.byterange, p.key[1].hex() if p.key else None, p.duration)
                for p in group
            ]
            for group in track
        ]
        for track in tracks
    ]
    return hashlib.sha256(json.dumps(plan).encode()).hexdigest()


def _shape(tracks: list[Track]) -> str:
    """The plan without its addresses."""
    plan = [
        [
            [
                (p.byterange, p.key[1].hex() if p.key else None, p.duration, p.total, p.validator)
                for p in group
            ]
            for group in track
        ]
        for track in tracks
    ]
    return hashlib.sha256(json.dumps(plan).encode()).hexdigest()


def _marker(work: Path) -> dict:
    """What the parts folder says about its plan."""
    try:
        text = (work / "plan").read_text()
    except FileNotFoundError:
        return {}
    try:
        found = json.loads(text)
    except ValueError:
        found = None
    return found if isinstance(found, dict) else {"fingerprint": text}  # up to 1.6.3


def _empty(work: Path) -> None:
    if work.exists():
        shutil.rmtree(work)
    work.mkdir()


def _head(file: Path) -> bytes:
    with open(file, "rb") as source:
        return source.read(HEAD)


def _html(text: bytes) -> bool:
    return text[:14].lower().startswith((b"<!doctype html", b"<html"))


def _media(head: bytes) -> bool:
    """Whether these first bytes are of a container that a segment can be."""
    if head[:1] == b"\x47":  # MPEG-TS: 188-byte packets
        return len(head) == 188 or (len(head) > 188 and head[188] == 0x47)
    boxes = (b"ftyp", b"styp", b"moof", b"moov", b"sidx", b"emsg", b"prft", b"free", b"skip")
    return (
        head[:3] == b"ID3"
        or head[4:8] in (*boxes, b"mdat", b"uuid")
        or head[:4] in (b"\x1a\x45\xdf\xa3", b"\x1f\x43\xb6\x75")  # WebM header, cluster
        or head[:2] == b"\x0b\x77"  # AC-3
        or _adts(head)
        or (len(head) > 1 and head[0] == 0xFF and head[1] & 0xE0 == 0xE0)  # MP3
    )


def _encrypted_mp4(file: Path) -> bool:
    """Whether an mp4 file declares encrypted tracks (a second line of DRM detection)."""
    size = file.stat().st_size
    with open(file, "rb") as source:
        position = 0
        while position + 8 <= size:
            source.seek(position)
            header = source.read(16)
            length, kind, skip = int.from_bytes(header[:4]), header[4:8], 8
            if length == 1:
                length, skip = int.from_bytes(header[8:16]), 16
            elif length == 0:
                length = size - position
            if length < skip:
                return False
            if kind == b"moov":
                source.seek(position + skip)
                return _encrypted_boxes(source.read(min(length - skip, MAX_MANIFEST)))
            position += length
    return False


def _encrypted_boxes(data: bytes) -> bool:
    position = 0
    while position + 8 <= len(data):
        length, kind = (
            int.from_bytes(data[position : position + 4]),
            data[position + 4 : position + 8],
        )
        if length < 8:
            return False
        body = data[position + 8 : position + length]
        if kind in (b"encv", b"enca"):
            return True
        if kind in (b"trak", b"mdia", b"minf", b"stbl") and _encrypted_boxes(body):
            return True
        if kind == b"stsd" and _encrypted_boxes(body[8:]):
            return True
        position += length
    return False
