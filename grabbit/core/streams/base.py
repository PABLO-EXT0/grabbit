"""What the HLS and DASH parsers share."""

import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import PurePosixPath

import httpx

from ..probe import FetchError, filename_from, safe_name

DRM_MESSAGE = "Protected (DRM) content can't be downloaded"
LIVE_MESSAGE = "Live streams aren't supported"
MAX_PARTS = 100_000


class StreamError(FetchError):
    """The stream can't be downloaded; trying again won't help."""


@dataclass(frozen=True)
class Part:
    url: str
    byterange: tuple[int, int] | None = None  # start, length
    key: tuple[str, bytes] | None = None  # AES-128 key URL, IV
    duration: float = 0
    # one piece of a single large file, fetched by range so that it can be resumed:
    continues: bool = False  # not the first piece, so it has no header of its own
    total: int | None = None  # the whole file's size
    validator: str | None = None  # its ETag or date, sent as If-Range


# A track is a list of groups; a group is an optional init part followed by media parts that
# can be joined byte for byte. A new group starts wherever that stops being true.
Track = list[list[Part]]


def resolve(base: str, reference: str) -> str:
    url = httpx.URL(base).join(reference.strip())
    if url.scheme not in ("http", "https"):
        raise StreamError("Only http and https stream addresses can be downloaded")
    return str(url)


def best[T](
    items: list[T],
    max_height: int | None,
    height: Callable[[T], int],
    bandwidth: Callable[[T], int],
) -> T:
    """Highest bandwidth; with `max_height`, the best that fits, else the smallest."""
    if max_height is None:
        return max(items, key=bandwidth)
    items = [item for item in items if height(item)] or items  # skip audio-only if possible
    if fitting := [item for item in items if height(item) <= max_height]:
        return max(fitting, key=bandwidth)
    return min(items, key=lambda item: (height(item), bandwidth(item)))


def title_name(text: str, limit: int = 100) -> str:
    """A page title as a safe, short file name stem. May be empty."""
    text = text.encode(errors="replace").decode()  # lone surrogates can't be stored
    text = re.sub(r"[/\\\x00-\x1f\x7f-\x9f]", "_", text)
    text = re.sub(r"\s+", " ", text)[:limit]
    return safe_name(text).rstrip(" .")


def output_name(url: str, title: str | None = None) -> str:
    """The first name for a download of `url`; `title` stands in when the URL path has none."""
    if title and not safe_name(httpx.URL(url).path) and (stem := title_name(title)):
        return safe_name(stem + ".mp4")
    return safe_name(PurePosixPath(filename_from(None, url)).stem + ".mp4")
