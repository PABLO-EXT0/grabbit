"""What videos a page lists, according to yt-dlp. Nothing is downloaded here.

Everything yt-dlp reports comes from the page: only http(s) addresses are taken from it, titles
only ever become single file names, and yt-dlp gets no cookies. DRM-protected entries are left out.
"""

import asyncio
import json
import re
from dataclasses import dataclass
from pathlib import PurePosixPath

from .api import _web_url
from .osutil import find_tool, kill_group, own_session
from .probe import filename_from, safe_name
from .streams.base import DRM_MESSAGE, best

LIMIT = 200
MEDIA_SUFFIXES = set(".mp4 .m4v .webm .mkv .mov .ogv .mp3 .m4a .aac .ogg .opus .flac .wav".split())
MANIFEST_SUFFIXES = {".m3u8", ".mpd"}
LOGIN = r"private (video|playlist)|sign.?in\b|\blog.?in\b|registered users|members.only|--cookies"


class PlaylistError(ValueError):
    """The page can't be listed; the message is for the user."""


@dataclass(frozen=True)
class Entry:
    url: str
    kind: str  # "file", "stream" or "ytdlp", as Manager.add takes it
    title: str
    number: int  # place in the playlist, from 1
    duration: float | None
    ext: str
    referer: str | None = None
    variants: tuple = ()  # (height, url, ext) of whole files to choose from, worst first


@dataclass(frozen=True)
class Playlist:
    title: str
    entries: list[Entry]
    more: bool  # there are more than LIMIT
    single: bool = False  # the page is one video, not a list


def parse(data: dict, url: str, max_height: int | None = None) -> Playlist:
    """Read the output of `yt-dlp --flat-playlist -J` for the page `url`."""
    single = data.get("_type") != "playlist"
    found = [(data, set())] if single else list(_flatten(data, {url}))
    entries = []
    protected = False
    for number, (info, pages) in enumerate(found[:LIMIT], 1):
        if not isinstance(info, dict):
            continue
        formats = [f for f in info.get("formats") or [] if isinstance(f, dict)]
        clean = [f for f in formats if not f.get("has_drm")]
        if not clean and (formats or info.get("_has_drm")):
            protected = True
            continue
        if single:
            entry = _link(info.get("webpage_url") or url, info, number)
        elif info.get("_type") in ("url", "url_transparent"):
            # shortcut: an entry that is itself a playlist fails as a job; list those too if asked
            entry = _link(info.get("url"), info, number)
        elif (own := info.get("webpage_url")) and own not in pages:
            entry = _link(own, info, number)
        else:  # several videos on one page: that page's address would not tell them apart
            entry = _media(info, clean if formats else [info], number, max_height)
        if entry:
            entries.append(entry)
    if not entries:
        raise PlaylistError(DRM_MESSAGE if protected else "No videos were found on this page.")
    return Playlist(_text(data.get("title")), entries, len(found) > LIMIT, single)


def choose(entry: Entry, max_height: int | None) -> tuple[str, str]:
    """The address and extension to download for the wanted quality."""
    if not entry.variants:
        return entry.url, entry.ext
    index = best(
        range(len(entry.variants)),
        max_height,
        lambda i: entry.variants[i][0],
        lambda i: i,  # yt-dlp lists formats from worst to best
    )
    return entry.variants[index][1:]


def file_name(entry: Entry, numbered: bool) -> str:
    title = _clean(entry.title) or _clean(PurePosixPath(filename_from(None, entry.url)).stem)
    if title.lower().endswith(entry.ext):
        title = title[: -len(entry.ext)]
    prefix = f"{entry.number:02} - " if numbered else ""
    return safe_name(prefix + (title or "video") + entry.ext)


def folder_name(title: str) -> str:
    return safe_name(_clean(title)) or "Playlist"


async def list_playlist(url: str, *, timeout: float = 120) -> Playlist:  # noqa: ASYNC109
    if _web_url(url) is None:
        raise PlaylistError("Only http and https pages can be listed.")
    options = ["--ignore-config", "--no-allow-unplayable-formats", "--flat-playlist", "-J"]
    process = await asyncio.create_subprocess_exec(
        *_command(),
        *options,
        *("--playlist-end", str(LIMIT + 1), "--", url),
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        **own_session(),
    )
    try:
        async with asyncio.timeout(timeout):
            output, errors = await process.communicate()
    except TimeoutError:
        raise PlaylistError("Listing this page took too long.") from None
    finally:
        if process.returncode is None:
            kill_group(process.pid)
            await process.wait()
    if process.returncode:
        raise PlaylistError(_explain(errors.decode(errors="replace"), process.returncode))
    try:
        data = json.loads(output)
    except ValueError:
        data = None
    if not isinstance(data, dict):
        raise PlaylistError("yt-dlp returned nothing readable for this page.")
    return parse(data, url)


def _command() -> list[str]:
    if program := find_tool("yt-dlp"):
        return [program]
    raise PlaylistError("yt-dlp is not installed. Install it to download playlists.")


def _explain(errors: str, code: int) -> str:
    lines = [line.strip() for line in errors.splitlines() if line.strip()]
    reason = next((e for e in reversed(lines) if e.startswith("ERROR")), None)
    reason = reason or (lines[-1] if lines else f"exit code {code}")
    low = reason.lower()
    if "drm" in low:
        return DRM_MESSAGE
    if "unsupported url" in low:
        return "No playlist or video was found on this page."
    if re.search(LOGIN, low):
        return "This page needs a login or is private, which Grabbit doesn't support."
    return f"yt-dlp: {reason[:300]}"


def _flatten(data: dict, pages: set):
    """Every entry of a playlist and of the playlists inside it, with the pages listing it."""
    pages = pages | {data.get("webpage_url")} - {None}
    for info in data.get("entries") or []:
        if isinstance(info, dict) and info.get("_type") == "playlist":
            yield from _flatten(info, pages)
        else:
            yield info, pages


def _link(url, info: dict, number: int) -> Entry | None:
    """An entry known by an address: the media itself, or a page for yt-dlp."""
    if not _usable(url):
        return None
    suffix = _suffix(url)
    if suffix in MEDIA_SUFFIXES:
        return _entry(url, "file", suffix, info, number)
    kind = "stream" if suffix in MANIFEST_SUFFIXES else "ytdlp"
    return _entry(url, kind, ".mp4", info, number)


def _media(info: dict, formats: list, number: int, max_height: int | None) -> Entry | None:
    """An entry downloaded from the media address yt-dlp found: a whole file, else a manifest."""
    formats = [f for f in formats if _usable(f.get("url"))]
    files = [
        f
        for f in formats
        if f.get("protocol") in (None, "http", "https")
        and _suffix(f["url"]) not in MANIFEST_SUFFIXES
    ]
    for codec in ("vcodec", "acodec"):  # leave out half of a video that comes in two halves
        if any(f.get(codec) != "none" for f in formats):
            files = [f for f in files if f.get(codec) != "none"]
    if files:
        variants = tuple((_height(f), f["url"], _extension(f)) for f in files)
        entry = _entry("", "file", "", info, number, files[-1], variants)
        url, ext = choose(entry, max_height)
        return _entry(url, "file", ext, info, number, files[-1], variants)
    for f in reversed(formats):
        protocol = str(f.get("protocol"))
        url = f.get("manifest_url") or f["url"]
        if _usable(url) and (
            protocol.startswith(("m3u8", "http_dash")) or _suffix(url) in MANIFEST_SUFFIXES
        ):
            return _entry(url, "stream", ".mp4", info, number, f)
    return None


def _entry(url, kind, ext, info, number, source=None, variants=()) -> Entry:
    headers = (source or {}).get("http_headers") or {}
    referer = headers.get("Referer")
    duration = info.get("duration")
    return Entry(
        url,
        kind,
        _text(info.get("title")),
        number,
        duration if isinstance(duration, int | float) else None,
        ext,
        referer if _usable(referer) else None,
        variants,
    )


def _usable(url) -> bool:
    return isinstance(url, str) and _web_url(url) is not None


def _suffix(url: str) -> str:
    return PurePosixPath(_web_url(url).path).suffix.lower()


def _extension(f: dict) -> str:
    for suffix in (_suffix(f["url"]), f".{f.get('ext')}".lower()):
        if suffix in MEDIA_SUFFIXES:
            return suffix
    return ".mp4"


def _height(f: dict) -> int:
    height = f.get("height")
    return int(height) if isinstance(height, int | float) else 0


def _text(value) -> str:
    # a page can put half a surrogate pair in a title, which nothing downstream can encode
    return value.encode(errors="replace").decode() if isinstance(value, str) else ""


def _clean(title: str) -> str:
    """A title as text that can only ever be one name, not a path or a hidden file."""
    return re.sub(r"[/\\\x00-\x1f\x7f-\x9f]", "_", _text(title)).strip().lstrip(". ")
