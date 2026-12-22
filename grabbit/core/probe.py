"""Find out what a URL points at: size, Range support, file name, validators."""

import re
import time
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import PurePosixPath
from urllib.parse import unquote

import httpx

from .osutil import portable_name

SECRET_HEADERS = {"cookie", "authorization", "proxy-authorization"}
MAX_REDIRECTS = 10
MAX_NAME_BYTES = 200  # leaves room under the usual 255 for " (n)" and ".part"
PAGE_TYPES = {"text/html", "application/xhtml+xml"}
# for a link whose path has no extension
TYPE_SUFFIXES = {
    "video/mp4": ".mp4",
    "video/webm": ".webm",
    "video/x-matroska": ".mkv",
    "video/quicktime": ".mov",
    "video/x-msvideo": ".avi",
    "video/mp2t": ".ts",
    "video/x-flv": ".flv",
    "audio/mpeg": ".mp3",
    "audio/mp4": ".m4a",
    "audio/aac": ".aac",
    "audio/ogg": ".ogg",
    "audio/wav": ".wav",
    "audio/flac": ".flac",
    "audio/webm": ".weba",
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/gif": ".gif",
    "image/webp": ".webp",
    "application/pdf": ".pdf",
    "application/zip": ".zip",
    "application/gzip": ".gz",
    "application/x-7z-compressed": ".7z",
    "text/plain": ".txt",
    "text/html": ".html",
}


class FetchError(Exception):
    def __init__(
        self,
        message: str,
        status: int | None = None,
        retry_after: float | None = None,
        challenge: bool = False,
    ):
        super().__init__(message)
        self.status = status
        self.retry_after = retry_after  # seconds the server asked us to wait, if it said
        self.challenge = challenge  # a 403 that looks like a limit or bot check, not a bad link

    @property
    def retryable(self) -> bool:
        return self.status is not None and (self.status in (408, 429) or self.status >= 500)


class TransientError(FetchError):
    """A bad answer that may well be good the next time."""

    @property
    def retryable(self) -> bool:
        return True


def web_page_error() -> FetchError:
    """A web page where a file should be: almost always an expired link, so it counts as one."""
    return FetchError("The server answered with a web page instead of the file", 410)


def is_web_page(response: httpx.Response) -> bool:
    """An HTML answer that isn't offered as a file to save."""
    mime = response.headers.get("Content-Type", "").partition(";")[0].strip().lower()
    return mime in PAGE_TYPES and "Content-Disposition" not in response.headers


@dataclass
class Info:
    url: str  # after redirects
    headers: dict[str, str]  # the custom headers that may be sent to `url`
    size: int | None
    accept_ranges: bool
    filename: str
    content_type: str | None
    etag: str | None
    last_modified: str | None
    web_page: bool = False  # see is_web_page


@asynccontextmanager
async def fetch(
    client: httpx.AsyncClient,
    method: str,
    url: str,
    headers: dict[str, str],
    extra: dict[str, str] | None = None,
):
    """Streamed request yielding (response, custom headers sent on the last hop).

    Redirects are followed here so Cookie and Authorization stay with the origin they
    were captured for (httpx would drop Cookie even on a same-origin redirect).
    """
    origin = current = httpx.URL(url)
    for _ in range(MAX_REDIRECTS + 1):
        sent = scoped(headers, origin, current)
        request = client.build_request(
            method, current, headers={**sent, "Accept-Encoding": "identity", **(extra or {})}
        )
        response = await client.send(request, stream=True)
        if not response.has_redirect_location:
            try:
                yield response, sent
            finally:
                await response.aclose()
            return
        await response.aclose()
        current = current.join(response.headers["Location"])
        if current.scheme not in ("http", "https"):
            raise FetchError(f"redirect to unsupported scheme {current.scheme!r}")
    raise FetchError("too many redirects")


def scoped(headers: dict[str, str], origin: httpx.URL, target: httpx.URL) -> dict[str, str]:
    """The headers captured for `origin` that may be sent to `target`."""
    if _may_share_secrets(origin, target):
        return headers
    return {k: v for k, v in headers.items() if k.lower() not in SECRET_HEADERS}


def _may_share_secrets(origin: httpx.URL, target: httpx.URL) -> bool:
    if origin.host != target.host:
        return False
    same = (origin.scheme, origin.port) == (target.scheme, target.port)
    upgrade = (origin.scheme, target.scheme) == ("http", "https") and (
        origin.port is None and target.port is None
    )
    return same or upgrade


def check_status(response: httpx.Response) -> None:
    if not response.is_success:
        status = response.status_code
        raise FetchError(
            f"HTTP {status} {response.reason_phrase}",
            status,
            parse_retry_after(response.headers.get("retry-after")),
            looks_like_challenge(response),
        )


def parse_retry_after(value: str | None) -> float | None:
    """Seconds from a Retry-After header (a number, or an HTTP date); None if absent or bad."""
    if not value:
        return None
    value = value.strip()
    try:
        return max(0.0, float(value))
    except ValueError:
        pass
    try:
        from email.utils import parsedate_to_datetime

        when = parsedate_to_datetime(value)
        return max(0.0, when.timestamp() - time.time())
    except (TypeError, ValueError):
        return None


def looks_like_challenge(response: httpx.Response) -> bool:
    """A 403 that is a rate limit or bot check (Retry-After, or a challenge header)."""
    if response.status_code != 403:
        return False
    headers = response.headers
    return bool(
        headers.get("retry-after")
        or headers.get("cf-mitigated")
        or headers.get("x-ratelimit-remaining") == "0"
    )


async def probe(client: httpx.AsyncClient, url: str, headers: dict[str, str]) -> Info:
    """HEAD, falling back to a one-byte ranged GET when HEAD fails or says too little."""
    async with fetch(client, "HEAD", url, headers) as (response, sent):
        if response.status_code == 200 and not is_web_page(response):  # HEAD may err; ask again
            info = _info(response, sent, _length(response), _accepts_bytes(response))
            if info.size is not None and info.accept_ranges:
                return info
    async with fetch(client, "GET", url, headers, {"Range": "bytes=0-0"}) as (response, sent):
        total = re.search(r"/(\d+)$", response.headers.get("Content-Range", ""))
        if response.status_code == 206:
            return _info(response, sent, int(total[1]) if total else None, True)
        if response.status_code == 416 and total and int(total[1]) == 0:
            return _info(response, sent, 0, False)
        check_status(response)
        return _info(response, sent, _length(response), False)


def _info(response: httpx.Response, sent: dict, size: int | None, ranges: bool) -> Info:
    # A compressed body can't be split or size-checked: stream it whole and let httpx decode.
    if response.headers.get("Content-Encoding", "identity").lower() != "identity":
        size, ranges = None, False
    url = str(response.url)
    disposition = response.headers.get("Content-Disposition")
    name = filename_from(disposition, url)
    mime = response.headers.get("Content-Type", "").partition(";")[0].strip().lower()
    named = "filename" in (disposition or "").lower()
    if not named and not PurePosixPath(name).suffix and mime in TYPE_SUFFIXES:
        name = safe_name(name + TYPE_SUFFIXES[mime])
    return Info(
        url=url,
        headers=sent,
        size=size,
        accept_ranges=ranges,
        filename=name,
        content_type=response.headers.get("Content-Type"),
        etag=response.headers.get("ETag"),
        last_modified=response.headers.get("Last-Modified"),
        web_page=is_web_page(response),
    )


def _length(response: httpx.Response) -> int | None:
    value = response.headers.get("Content-Length", "")
    return int(value) if value.isdigit() else None


def _accepts_bytes(response: httpx.Response) -> bool:
    return response.headers.get("Accept-Ranges", "").lower() == "bytes"


def filename_from(disposition: str | None, url: str) -> str:
    """Safe file name from Content-Disposition, else from the URL path."""
    candidates = []
    if disposition:
        if match := re.search(r"filename\*\s*=\s*([\w-]*)'[^']*'([^;]+)", disposition, re.I):
            try:
                candidates.append(unquote(match[2].strip(), match[1] or "utf-8"))
            except LookupError:  # unknown charset
                pass
        pattern = r'(?<![\w*])filename\s*=\s*(?:"((?:\\.|[^"\\])*)"|([^;]+))'
        if match := re.search(pattern, disposition, re.I):
            quoted = match[1]
            candidates.append(re.sub(r"\\(.)", r"\1", quoted) if quoted is not None else match[2])
    candidates.append(httpx.URL(url).path)
    return next(filter(None, map(safe_name, candidates)), "download")


def safe_name(name: str) -> str:
    """Last path component without control characters or leading dots. May be empty."""
    name = re.split(r"[/\\]", name)[-1]
    name = re.sub(r"[\x00-\x1f\x7f-\x9f]", "", name).strip().lstrip(".").strip()
    if len(name.encode(errors="replace")) <= MAX_NAME_BYTES:
        return portable_name(name)
    stem, dot, suffix = name.rpartition(".")
    if not dot or len(suffix.encode()) > 16:
        stem, dot, suffix = name, "", ""
    room = MAX_NAME_BYTES - len((dot + suffix).encode())
    return portable_name(stem.encode()[:room].decode(errors="ignore") + dot + suffix)
