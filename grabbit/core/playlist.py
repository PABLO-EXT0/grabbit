"""What videos a page lists, according to yt-dlp. Nothing is downloaded here.

Everything yt-dlp reports comes from the page: only http(s) addresses are taken from it, titles
only ever become single file names, and yt-dlp gets no cookies. DRM-protected entries are left out.
"""

import asyncio
import html
import json
import re
from dataclasses import dataclass, replace
from pathlib import PurePosixPath
from urllib.parse import unquote

import httpx

from . import pagelinks
from .api import _web_url
from .cookiefile import CookieJar
from .osutil import find_tool, kill_group, own_session
from .pagelinks import MANIFEST_SUFFIXES, MEDIA_SUFFIXES
from .probe import filename_from, safe_name
from .streams import kvs
from .streams.base import DRM_MESSAGE, StreamError, best
from .streams.facebook import LOGIN_REQUIRED, is_login_error, resolve
from .streams.firefox import site_cookie
from .streams.ytdlp import SIGN_IN, cookie_options
from .toolbox import toolbox

LIMIT = 200  # listed unless the user asks for more
LIMITS = (LIMIT, 500, 1000, 5000)
NOTHING = "No playlist or video was found on this page."
# address parts that say what kind of page it is, not whose
GENERIC = set(
    """videos video upload uploads uploaded model models pornstar pornstars channel channels
    user users profile profiles playlist playlists c u list feed public shorts streams all
    page""".split()
)
LOGIN = r"private (video|playlist)|sign.?in\b|\blog.?in\b|registered users|members.only|--cookies"


PREFETCH_BYTES = 2_000_000
_BLOCKED = re.compile(
    r"\b(?:403|429|503)\b|forbidden|too many requests|unable to download|blocked|cloudflare"
    r"|challenge|nothing readable",
    re.I,
)


class PlaylistError(ValueError):
    """The page can't be listed; the message is for the user."""


class _Unlisted(PlaylistError):
    """yt-dlp does not read this page, or saw no videos on it."""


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
    digits: int = 2  # how wide the number is written, so names sort in a long list
    size_bytes: int | None = None  # optional extractor-reported size


@dataclass(frozen=True)
class Playlist:
    title: str
    entries: list[Entry]
    more: bool  # there are more than were asked for
    single: bool = False  # the page is one video, not a list
    guessed: bool = False  # read from the page's links, not by yt-dlp
    note: str = ""  # why the list may be incomplete


def parse(data: dict, url: str, max_height: int | None = None, limit: int = LIMIT) -> Playlist:
    """Read the output of `yt-dlp --flat-playlist -J` for the page `url`."""
    single = data.get("_type") != "playlist"
    found = [(data, set())] if single else list(_flatten(data, {url}))
    entries = []
    protected = False
    for number, (info, pages) in enumerate(found[:limit], 1):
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
            address = info.get("url")
            entry = _link(address if _usable(address) else info.get("webpage_url"), info, number)
        elif (own := info.get("webpage_url")) and own not in pages:
            entry = _link(own, info, number)
        else:  # several videos on one page: that page's address would not tell them apart
            entry = _media(info, clean if formats else [info], number, max_height)
        if entry:
            entries.append(entry)
    if not entries:
        if protected:
            raise PlaylistError(DRM_MESSAGE)
        raise _Unlisted("No videos were found on this page.")
    digits = max(2, len(str(entries[-1].number)))
    entries = [replace(entry, digits=digits) for entry in entries]
    title = _title(data.get("title"))
    if not single:
        title = title or _name_from(url) or _title(data.get("id"))
    return Playlist(title, entries, len(found) > limit, single)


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
    prefix = f"{entry.number:0{entry.digits}} - " if numbered else ""
    return safe_name(prefix + (title or "video") + entry.ext)


def folder_name(title: str) -> str:
    return safe_name(_clean(title)) or "Playlist"


async def list_playlist(
    url: str,
    limit: int = LIMIT,
    *,
    timeout: float | None = None,  # noqa: ASYNC109
    browser: str = "",
    cookies_file: str = "",
) -> Playlist:
    """The videos of a playlist, channel or profile page: the first `limit` of them."""
    if _web_url(url) is None:
        raise PlaylistError("Only http and https pages can be listed.")
    # a long list takes many requests
    timeout = timeout or 120 + max(0, limit - LIMIT) / 5
    # YouTube needs it; the first start may still be fetching it, which is not the listing's time
    await toolbox.ensure("Deno")
    try:
        async with asyncio.timeout(timeout):
            blocked = None
            try:
                if found := await _kvs(url, limit, browser, cookies_file):
                    return found
            except kvs.Challenge as error:
                blocked = error  # yt-dlp may still get through; if not, say why
            try:
                try:
                    return parse(
                        await _ask_ytdlp(url, limit, browser, cookies_file), url, limit=limit
                    )
                except _Unlisted as unlisted:
                    return await _read_links(url, limit, str(unlisted))
            except PlaylistError as error:
                # only a failure that looks like being blocked is put down to the browser check;
                # yt-dlp's own sign-in, DRM or unsupported-site message stays
                if blocked and _BLOCKED.search(str(error)):
                    raise PlaylistError(pagelinks.BLOCKED_MESSAGE) from None
                raise
    except TimeoutError:
        raise PlaylistError("Listing this page took too long.") from None


async def _kvs(url: str, limit: int, browser: str = "", cookies_file: str = "") -> Playlist | None:
    """The page as a KVS video or listing; None if it is anything else or can't be read."""
    if not kvs.worth_trying(url):
        return None
    headers = {}
    if cookie := await site_cookie(browser, kvs.cookie_domain(url)):
        headers["Cookie"] = cookie  # sent to this site only, as the yt-dlp path does
    elif cookies_file and (cookie := CookieJar().header(cookies_file, url)):
        headers["Cookie"] = cookie  # from the user's cookies.txt, for this site only
    async with httpx.AsyncClient(timeout=30) as client:
        try:
            status, html, final = await kvs.load(client, url, headers, PREFETCH_BYTES)
        except StreamError:
            return None  # the old path asks again
        kind = kvs.classify(status, html, final)
        if kind == "challenge":
            raise kvs.Challenge(kvs.CHALLENGE)
        if kind == "video" and (video := kvs.parse_video(html, final)):
            entry = Entry(
                "", "file", _title(video.title), 1, None, "", final, variants=video.variants
            )
            address, ext = choose(entry, None)
            entry = replace(entry, url=address, ext=ext)
            return Playlist(entry.title, [entry], False, single=True)
        if kind == "listing":
            found = await kvs.list_listing(url, limit, client, headers, first=(status, html, final))
            return found if found.entries else None
    return None


async def _read_links(url: str, limit: int, otherwise: str) -> Playlist:
    """What the page itself links to; `otherwise` is the message if that is nothing."""
    try:
        links = await pagelinks.read(url, limit)
    except pagelinks.PageError as error:
        raise PlaylistError(str(error)) from None
    if not links.videos:
        raise PlaylistError(otherwise)
    found = list(links.videos.items())
    digits = max(2, len(str(min(len(found), limit))))
    entries = [
        replace(entry, digits=digits)
        for number, (address, title) in enumerate(found[:limit], 1)
        if (entry := _link(address, {"title": title}, number)) is not None
    ]
    title = _without_site(_title(links.title), url) or _name_from(url)
    return Playlist(title, entries, len(found) > limit, guessed=True, note=links.note)


async def _ask_ytdlp(url: str, limit: int, browser: str = "", cookies_file: str = "") -> dict:
    options = ["--ignore-config", "--no-allow-unplayable-formats", "--flat-playlist", "-J"]
    try:
        url = await resolve(url)  # Facebook share links redirect to the real page
    except StreamError as error:
        raise PlaylistError(str(error)) from error
    async with cookie_options(browser, cookies_file) as cookies:
        process = await asyncio.create_subprocess_exec(
            *_command(),
            *options,
            *cookies,
            *("--playlist-end", str(limit + 1), "--", url),
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            **own_session(),
        )
        try:
            output, errors = await process.communicate()
        finally:
            if process.returncode is None:
                kill_group(process.pid)
                await process.wait()
    if process.returncode:
        message = _explain(errors.decode(errors="replace"), process.returncode)
        raise (_Unlisted if message == NOTHING else PlaylistError)(message)
    try:
        data = json.loads(output)
    except ValueError:
        data = None
    if not isinstance(data, dict):
        raise PlaylistError("yt-dlp returned nothing readable for this page.")
    if data.get("_type") == "playlist" and not data.get("entries"):
        raise _Unlisted("No videos were found on this page.")
    return data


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
        return NOTHING
    if "429" in low or "too many requests" in low:
        return "The site is limiting requests. Wait a while and try again."
    if "not a bot" in low:
        return SIGN_IN
    if is_login_error(reason):
        return LOGIN_REQUIRED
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
    size_bytes = _positive_size(info.get("filesize")) or _positive_size(info.get("filesize_approx"))
    return Entry(
        url,
        kind,
        _title(info.get("title")),
        number,
        duration if isinstance(duration, int | float) else None,
        ext,
        referer if _usable(referer) else None,
        variants,
        size_bytes=size_bytes,
    )


def _positive_size(value) -> int | None:
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if not number > 0 or not number < float("inf"):
        return None
    return int(number) if number >= 1 else None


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


def _title(value) -> str:
    return _text(html.unescape(_text(value)))  # some extractors leave "&quot;" in titles


def _name_from(url: str) -> str:
    """Whose page this is, going by its address: /model/some-one/videos is "some-one"."""
    parts = [unquote(p) for p in _web_url(url).raw_path.decode().partition("?")[0].split("/")]
    names = [p for p in parts if p and p.lower() not in GENERIC]
    return _text(names[-1]) if names else ""


def _without_site(title: str, url: str) -> str:
    """A page title without a closing "- Site Name"."""
    head, dash, tail = title.rpartition(" - ")
    labels = _web_url(url).host.split(".")
    site = labels[-2] if len(labels) > 1 else labels[0]
    named = len(site) > 2 and site in tail.casefold().replace(" ", "")
    return head.strip() if dash and named else title


def _clean(title: str) -> str:
    """A title as text that can only ever be one name, not a path or a hidden file."""
    return re.sub(r"[/\\\x00-\x1f\x7f-\x9f]", "_", _text(title)).strip().lstrip(". ")
