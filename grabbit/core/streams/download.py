"""Download a stream job: plan from the manifest, fetch the parts, mux them into .part.

Parts live in "<file>.parts/", each renamed into place only when complete (and decrypted),
so whatever is there can be skipped on resume.
"""

import asyncio
import hashlib
import json
import os
import shutil
import sqlite3
from collections import deque
from contextlib import suppress
from pathlib import Path
from xml.etree import ElementTree

import httpx
from cryptography.hazmat.primitives import padding
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

from ..db import Database, Job
from ..osutil import sync_data
from ..probe import check_status, fetch, scoped
from ..segmenter import SPEED_WINDOW, part_path, parts_dir, reserve, retrying
from . import dash, hls
from .base import DRM_MESSAGE, Part, StreamError, Track, output_name
from .mux import mux, tools

MAX_MANIFEST = 10 * 1024 * 1024


async def download_stream(
    db: Database,
    job: Job,
    client: httpx.AsyncClient,
    *,
    retries: int,
    backoff: float,
    interval: float,
    report,
) -> None:
    tools()  # say that ffmpeg is missing before downloading anything
    stream = _Stream(db, job, client, retries, backoff)
    tracks = await stream.plan()  # every DRM signal in the manifests is checked here
    path = reserve(db, job, output_name(job.url), suffix=".mp4")
    work = parts_dir(path)
    _prepare(work, _fingerprint(tracks))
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
    await stream.fetch_parts(items, files, interval, report)
    await mux(files, work, part_path(path))


class _Stream:
    def __init__(self, db, job: Job, client, retries: int, backoff: float):
        self.db, self.job, self.client = db, job, client
        self.retries, self.backoff = retries, backoff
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
            return bytes(body), str(response.url)

    def _headers(self, url: str) -> dict[str, str]:
        """Cookies and credentials only go where the manifest URL would have sent them."""
        return scoped(self.job.headers, httpx.URL(self.job.url), httpx.URL(url))

    async def _retry(self, attempt):
        return await retrying(attempt, lambda: 0, self.retries, self.backoff)

    # --- parts

    async def fetch_parts(self, items, files, interval: float, report) -> None:
        total = len(items)
        missing = [item for item in items if not item[1].exists()]
        self.done = total - len(missing)
        self.db.update(self.job.id, size=total, downloaded=self.done)
        ticker = asyncio.create_task(self._tick(total, interval, report))
        try:
            for url in dict.fromkeys(part.key[0] for part, _ in missing if part.key):
                self.keys[url], _ = await self._retry(lambda u=url: self._read(u, 1024))
                if len(self.keys[url]) != 16:
                    raise StreamError("Could not decrypt: the key is not 16 bytes long")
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
                await self._retry(lambda p=part, f=file: self._part(p, f))
                self.done += 1
                with suppress(sqlite3.OperationalError):  # the next part records it
                    self.db.update(self.job.id, downloaded=self.done)

        try:
            async with asyncio.TaskGroup() as group:
                for _ in range(min(self.job.segments, len(items))):
                    group.create_task(worker())
        except BaseExceptionGroup as errors:
            raise errors.exceptions[0] from None

    async def _part(self, part: Part, file: Path) -> None:
        temporary = file.with_name(file.name + ".tmp")
        extra = {}
        if part.byterange:
            start, length = part.byterange
            extra["Range"] = f"bytes={start}-{start + length - 1}"
        headers = self._headers(part.url)
        async with fetch(self.client, "GET", part.url, headers, extra) as (response, _):
            check_status(response)
            if part.byterange:
                got = response.headers.get("Content-Range", "")
                if response.status_code != 206 or not got.startswith(
                    f"bytes {start}-{start + length - 1}/"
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
        if part.byterange and written != length:
            raise httpx.RemoteProtocolError("connection closed early")
        await asyncio.to_thread(self._seal, part, temporary, file)

    def _seal(self, part: Part, temporary: Path, file: Path) -> None:
        """Decrypt if needed, get the data onto the disk, then give it its final name."""
        if part.key:
            url, iv = part.key
            temporary.write_bytes(_decrypt(temporary.read_bytes(), self.keys[url], iv))
        with open(temporary, "rb+") as handle:
            sync_data(handle.fileno())
        os.replace(temporary, file)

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


def _decrypt(data: bytes, key: bytes, iv: bytes) -> bytes:
    """AES-128-CBC with PKCS7 padding, as HLS defines it."""
    try:
        decryptor = Cipher(algorithms.AES(key), modes.CBC(iv)).decryptor()
        plain = decryptor.update(data) + decryptor.finalize()
        unpadder = padding.PKCS7(128).unpadder()
        return unpadder.update(plain) + unpadder.finalize()
    except ValueError:
        raise StreamError("Could not decrypt a segment: wrong key or damaged data") from None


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


def _prepare(work: Path, fingerprint: str) -> None:
    marker = work / "plan"
    if marker.exists() and marker.read_text() == fingerprint:
        return
    if work.exists():
        shutil.rmtree(work)
    work.mkdir()
    marker.write_text(fingerprint)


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
