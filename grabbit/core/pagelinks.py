"""The videos a listing page links to, for sites whose lists yt-dlp can't read.

A guess from the page's shape (thumbnail links to video-like addresses, rel="next"), so the user
always picks from the result. No cookies; a page that refuses us is reported, not worked around.
"""

import asyncio
import re
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import PurePosixPath
from urllib.parse import urldefrag, urljoin, urlsplit

import httpx

from .. import __version__
from .pacing import jittered
from .probe import parse_retry_after

MEDIA_SUFFIXES = frozenset(
    ".mp4 .m4v .webm .mkv .mov .ogv .mp3 .m4a .aac .ogg .opus .flac .wav".split()
)
MANIFEST_SUFFIXES = frozenset({".m3u8", ".mpd"})
DIRECT_SUFFIXES = MEDIA_SUFFIXES | MANIFEST_SUFFIXES
PAGES = 200  # never follow more "next" links than this
LIMIT_TRIES = 4  # a page answered 429 this many times in a row: give up
LIMIT_PAUSE = 2.0  # seconds before the first retry, doubling
LIMIT_PAUSE_MAX = 60.0
LIMITED_MESSAGE = "The site is limiting requests. Wait a while and try again."
PAUSE = 0.5  # seconds between pages, so a long list does not hammer the site
MAX_BYTES = 5_000_000
AGENT = f"Mozilla/5.0 (compatible; Grabbit/{__version__})"
# What follows the first word must hold an id: a digit, or mixed case as in "aljEWQsYgEq".
# shortcut: addresses like /12345/slug are not recognised; widen when a site needs it
VIDEO_PATH = re.compile(
    r"^(/[a-z]{2})?/(videos?|watch|v|view_video(\.php)?|hd-porn|clips?|movies?)(?=[-/_.?]).*(\d|(?-i:[a-z][A-Z]))",
    re.IGNORECASE,
)


BLOCKED_MESSAGE = (
    "This site blocks apps with a browser check. Open the page in your browser and use the"
    " GrabBit extension's \u201cDownload all videos\u201d button (no login needed)."
)
LOGIN_MESSAGE = "The site refused this page. It may need a login or block apps."


class PageError(Exception):
    """The page can't be read; the message is for the user."""


@dataclass
class Links:
    title: str = ""
    videos: dict = field(default_factory=dict)  # address -> title, in page order
    note: str = ""  # why the list may be incomplete


class _Reader(HTMLParser):
    def __init__(self):
        super().__init__()
        self.title = ""
        self.next = ""
        self.anchors: dict[str, dict] = {}  # href -> what the links to it say and show
        self.href = ""
        self.player = None
        self.in_title = False

    def handle_starttag(self, tag, attrs):
        attrs = {name: value or "" for name, value in attrs}
        if tag in ("a", "link") and "next" in attrs.get("rel", "").lower().split():
            self.next = self.next or attrs.get("href", "")
        if tag == "a":
            self.href = attrs.get("href", "")
            if self.href:
                found = self.anchors.setdefault(
                    self.href, {"title": "", "text": "", "alt": "", "image": False}
                )
                found["title"] = found["title"] or attrs.get("title", "").strip()
        elif tag in ("video", "audio"):
            self.player = {"title": attrs.get("title", "").strip(), "added": False}
            self._source(attrs.get("src", ""))
        elif tag == "source" and self.player is not None:
            self._source(attrs.get("src", ""))
        elif tag == "img" and self.href:
            found = self.anchors[self.href]
            found["image"] = True
            found["alt"] = found["alt"] or attrs.get("alt", "").strip()
        elif tag == "title" and not self.title:
            self.in_title = True

    def _source(self, src):
        # Multiple <source> tags are alternatives for one player, not separate episodes.
        if self.player["added"] or not src:
            return
        try:
            direct = PurePosixPath(urlsplit(src).path).suffix.lower() in DIRECT_SUFFIXES
        except ValueError:
            return
        if direct:
            self.player["added"] = True
            self.anchors.setdefault(
                src, {"title": self.player["title"], "text": "", "alt": "", "image": False}
            )

    def handle_endtag(self, tag):
        if tag == "a":
            self.href = ""
        elif tag in ("video", "audio"):
            self.player = None
        elif tag == "title":
            self.in_title = False

    def handle_data(self, data):
        if self.in_title:
            self.title += data
        elif self.href and len(text := " ".join(data.split())) > len(
            self.anchors[self.href]["text"]
        ):
            self.anchors[self.href]["text"] = text


def parse(html: str, url: str) -> tuple[str, dict, str]:
    """A page's title, its videos (address to title) and the address of the next page."""
    reader = _Reader()
    reader.feed(html)
    videos = {}
    for href, found in reader.anchors.items():
        address = _join(url, href)
        if not (address and _same_site(address, url)):
            continue
        parts = urlsplit(address)
        path = parts.path + (f"?{parts.query}" if parts.query else "")
        direct = PurePosixPath(parts.path).suffix.lower() in DIRECT_SUFFIXES
        if address != urldefrag(url).url and (
            direct or (found["image"] and VIDEO_PATH.match(path))
        ):
            # A text link to the same video often carries the title the thumbnail lacks.
            videos[address] = found["title"] or found["text"] or found["alt"] or _slug(parts.path)
    following = _join(url, reader.next) if reader.next else None
    if not (following and _same_site(following, url)):
        following = ""
    return " ".join(reader.title.split()), videos, following


async def read(url: str, limit: int, *, client: httpx.AsyncClient | None = None) -> Links:
    """Collect up to `limit` + 1 videos from `url` and the pages after it."""
    if client is None:
        async with httpx.AsyncClient(
            follow_redirects=True, timeout=30, headers={"User-Agent": AGENT}
        ) as client:
            return await read(url, limit, client=client)
    result = Links()
    seen = set()
    pages = 0
    while url and url not in seen and len(result.videos) <= limit:
        if pages == PAGES:
            result.note = f"The list may be incomplete: stopped after {PAGES} pages."
            break
        if pages:
            await asyncio.sleep(jittered(PAUSE))
        pages += 1
        seen.add(url)
        try:
            html, url = await _fetch(client, url)
        except PageError as error:
            if not result.videos:
                raise
            result.note = f"The list may be incomplete: {error}"
            break
        title, videos, following = parse(html, url)
        seen.add(url)
        result.title = result.title or title
        before = len(result.videos)
        for address, name in videos.items():
            result.videos.setdefault(address, name)
        if len(result.videos) == before:  # a "next" that leads nowhere new
            break
        url = following
    return result


async def _fetch(client: httpx.AsyncClient, url: str) -> tuple[str, str]:
    """A page's text and its address after redirects. A 429 is waited out (Retry-After, else a
    growing pause with jitter) a few times before the site is reported as limiting us."""
    for attempt in range(LIMIT_TRIES):
        try:
            return await _fetch_once(client, url)
        except _Limited as limited:
            if attempt == LIMIT_TRIES - 1:
                raise PageError(LIMITED_MESSAGE) from None
            if limited.retry_after:  # the site's own word, as given
                wait = min(limited.retry_after, LIMIT_PAUSE_MAX)
            else:
                wait = jittered(min(LIMIT_PAUSE * 2**attempt, LIMIT_PAUSE_MAX))
            await asyncio.sleep(wait)
    raise PageError(LIMITED_MESSAGE)  # unreachable


class _Limited(Exception):
    def __init__(self, retry_after: float | None):
        self.retry_after = retry_after


async def _fetch_once(client: httpx.AsyncClient, url: str) -> tuple[str, str]:
    try:
        async with client.stream("GET", url) as response:
            final = str(response.url)
            if response.status_code == 429:
                raise _Limited(parse_retry_after(response.headers.get("retry-after")))
            if response.status_code in (401, 403) or re.search(
                r"/(log|sign)[-_]?in\b", response.url.path, re.IGNORECASE
            ):
                raise PageError(BLOCKED_MESSAGE if response.status_code == 403 else LOGIN_MESSAGE)
            if response.status_code >= 400:
                raise PageError(f"The page answered with error {response.status_code}.")
            if "html" not in response.headers.get("content-type", ""):
                return "", final
            body = bytearray()
            async for chunk in response.aiter_bytes():
                body += chunk
                if len(body) > MAX_BYTES:
                    break
            encoding = response.charset_encoding or "utf-8"
    except (httpx.HTTPError, httpx.InvalidURL) as error:
        raise PageError(f"Could not read the page: {error or type(error).__name__}") from None
    try:
        return body.decode(encoding, errors="replace"), final
    except LookupError:  # the page named an encoding nobody knows
        return body.decode(errors="replace"), final


def _join(base: str, href: str) -> str | None:
    try:
        address = urldefrag(urljoin(base, href.strip())).url
        parts = urlsplit(address)
        return address if parts.scheme in ("http", "https") and parts.hostname else None
    except ValueError:
        return None


def _same_site(one: str, other: str) -> bool:
    hosts = [(urlsplit(u).hostname or "").removeprefix("www.") for u in (one, other)]
    return hosts[0] == hosts[1]


def _slug(path: str) -> str:
    parts = [p for p in path.split("/") if p]
    return parts[-1].replace("-", " ").replace("_", " ") if parts else ""
