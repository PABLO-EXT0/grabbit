"""Sites built on KVS (Kernel Video Sharing): the video's own MP4 links, and their listings.

A KVS video page holds a `flashvars` object for its `kt_player`. Its links are plain, or
scrambled with the site's licence code (`function/0/...`), which is only a lookup table and not
protection. The MP4 wants the page as Referer. Nothing is downloaded or listed beyond what the
user asked for, and a page that puts a browser check in the way is reported, never worked around.
"""

import asyncio
import json
import re
from collections import deque
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import PurePosixPath
from urllib.parse import parse_qsl, unquote, urldefrag, urlencode, urljoin, urlsplit

import httpx

from ..probe import fetch as open_page
from .base import StreamError

CHALLENGE = (
    "This site checks your browser first, so Grabbit can't read the page itself. Open the page"
    " in your browser and use the Grabbit browser extension's Download button there."
)
PREFIX = "function/0/"
MAX_BYTES = 5_000_000
MAX_PAGES = 100
PAUSE = 0.3  # seconds between listing pages
VIDEO_PATH = re.compile(r"^(?:/[a-z]{2})?/videos?/(\d+)(?:/|$)", re.IGNORECASE)
# /playlists/<id>/<slug>/ : its videos are the same path with ?video=<slug>
PLAYLIST_PATH = re.compile(r"^((?:/[a-z]{2})?/playlists/[^/]+/[^/]+)/?$", re.IGNORECASE)
LISTING_PATH = re.compile(
    r"^(?:/[a-z]{2})?/(?:onlyfans-creators|creators|models|pornstars|channels|members|users"
    r"|playlists|categories|tags|sites|search|latest-updates|most-popular|top-rated|new-videos)(?:/|$)",
    re.IGNORECASE,
)
# a video page addressed by its slug alone: /videos/<slug>/
SLUG_PATH = re.compile(r"^(?:/[a-z]{2})?/videos?/([^/]+)/?$", re.IGNORECASE)
RESERVED_SLUGS = {
    "page", "pages", "category", "categories", "tag", "tags", "popular", "latest", "new",
    "newest", "top", "best", "trending", "random", "upload", "search",
}  # fmt: skip
PAGE_IN_PATH = re.compile(r"/page/(\d+)/?$", re.IGNORECASE)
# what a listing page of a KVS site carries; without one of these it is not taken for KVS
FINGERPRINT = re.compile(
    r"data-block-id=|kernel-video-sharing|kt_player|list-videos|OpenPlayer", re.I
)
# well-known browser checks: enough on their own
CHALLENGE_MARKERS = re.compile(
    r"bunny[-_ ]?shield|shield-templates|cf-chl|cf_chl|challenge-platform|just a moment"
    r"|checking your browser|ddos-guard",
    re.I,
)
# generic words: only a blocked answer with a small body makes them a check
WEAK_MARKERS = re.compile(r"challenge|captcha|shield", re.I)
SMALL_BODY = 50_000
SCAN_BYTES = 100_000
BLOCKED = (403, 429, 503)
# links of a page's chrome that are never another page of the list
NOT_A_PAGE = re.compile(
    r"^(?:/[a-z]{2})?/(?:login-required|members|signup|login|register|logout)(?:/|$)", re.I
)
GENERIC_ALT = {"", "image", "img", "thumb", "thumbnail", "picture", "photo", "preview", "video"}
TITLE_CLASSES = {"card-title", "title"}
HEIGHT = re.compile(r"(\d{3,4})\s*p|\b(\d{3,4})\b", re.IGNORECASE)
URL_HEIGHT = re.compile(r"[_.-](\d{3,4})p?\.(?:mp4|webm|m4v)", re.IGNORECASE)
AGENT = "Mozilla/5.0 (compatible; Grabbit)"
PLAYER_COMPONENT = re.compile(r"OpenPlayer|VideoPlayer", re.I)
AD_HOST = re.compile(
    r"(^|\.)(vesexihutunujo\.com|magsrv\.com|pemsrv\.com|tsyndicate\.com|happyleafmotion\.com"
    r"|medfoodsafety\.com|doubleclick\.net|exoclick\.com|juicyads\.com|trafficjunky\.net"
    r"|popads\.net|adsterra\.com|video\.saawsedge\.com)$",
    re.I,
)
SECOND_LEVEL = {"co", "com", "org", "net", "gov", "edu", "ac"}


class Challenge(StreamError):
    """The site wants a browser check first."""


@dataclass(frozen=True)
class Video:
    url: str  # the page
    title: str
    variants: tuple  # (height, url, ext), worst first


# --- the link scrambling ----------------------------------------------------------------------


def license_token(license_code: str) -> list[int]:
    license_code = license_code.replace("$", "")
    values = [int(c) for c in license_code]
    mod = license_code.replace("0", "1")
    center = len(mod) // 2
    front = int(mod[: center + 1])
    back = int(mod[center:])
    mod = str(4 * abs(front - back))[: center + 1]
    return [(values[i + off] + cur) % 10 for i, cur in enumerate(map(int, mod)) for off in range(4)]


def real_url(video_url: str, license_code: str) -> str:
    """The address behind a `function/0/` link; other links come back unchanged."""
    if not video_url.startswith(PREFIX):
        return video_url
    parsed = urlsplit(video_url[len(PREFIX) :])
    token = license_token(license_code)
    parts = parsed.path.split("/")
    size = 32
    head = parts[3][:size]
    order = list(range(size))
    total = 0
    for src in reversed(range(size)):
        total += token[src]
        dest = (src + total) % size
        order[src], order[dest] = order[dest], order[src]
    parts[3] = "".join(head[i] for i in order) + parts[3][size:]
    return parsed._replace(path="/".join(parts)).geturl()


# --- a video page -------------------------------------------------------------------------------


def _flashvars_start(html: str) -> re.Match | None:
    """Where the player's settings object starts. Its variable name is random on real sites:
    the last argument of the `kt_player(` call names it, `flashvars` is the usual fallback, and
    last of all any object literal that holds a `video_url`."""
    call = re.search(r"\bkt_player\s*\(([^)]*)\)", html)
    names = []
    if call and (last := call[1].split(",")[-1].strip()).isidentifier():
        names.append(last)
    names.append("flashvars")
    for name in names:
        if start := re.search(rf"\b{re.escape(name)}\s*=\s*\{{", html):
            return start
    for start in re.finditer(r"=\s*\{", html):
        if re.search(r"\bvideo_url['\"]?\s*:", html[start.end() : start.end() + 20000]):
            return start
    return None


def parse_flashvars(html: str) -> dict[str, str]:
    """The string values of the page's player settings object."""
    start = _flashvars_start(html)
    if not start:
        return {}
    block = html[start.end() :].split("</script", 1)[0]
    block = re.split(r"\}\s*;", block, maxsplit=1)[0]
    found: dict[str, str] = {}
    for match in re.finditer(r"""['"]?(\w+)['"]?\s*:\s*(['"])((?:\\.|(?!\2).)*)\2""", block, re.S):
        found.setdefault(
            match[1], match[3].replace("\\/", "/").replace("\\'", "'").replace('\\"', '"')
        )
    return found


def is_video_page(html: str, flashvars: dict[str, str] | None = None) -> bool:
    flashvars = parse_flashvars(html) if flashvars is None else flashvars
    return bool(flashvars.get("video_url")) and ("kt_player" in html or "license_code" in flashvars)


def _height(text: str | None, url: str) -> int:
    if text and (found := HEIGHT.search(text)):
        return int(found[1] or found[2])
    found = URL_HEIGHT.search(urlsplit(url).path.rstrip("/"))
    return int(found[1]) if found else 0


def variants(flashvars: dict[str, str], base: str) -> tuple:
    """(height, url, ext) of each MP4 the page offers, worst first."""
    license_code = flashvars.get("license_code", "")
    names = [k for k in flashvars if re.fullmatch(r"video_(alt_)?url\d*", k)]
    found = []
    for name in sorted(names, key=lambda k: (k != "video_url", k)):
        try:
            url = real_url(flashvars[name].strip(), license_code)
        except (ValueError, IndexError):
            continue
        url = urljoin(base, url)
        if urlsplit(url).scheme not in ("http", "https") or any(url == f[1] for f in found):
            continue
        suffix = PurePosixPath(urlsplit(url).path.rstrip("/")).suffix.lower()
        found.append((_height(flashvars.get(name + "_text"), url), url, suffix or ".mp4"))
    return tuple(sorted(found, key=lambda v: v[0]))


# --- Astro "OpenPlayer" pages (the playlist site) ---


def site_of(url: str) -> str:
    """Roughly the registrable domain: the last two host labels (three under co.uk and the like)."""
    labels = (urlsplit(url).hostname or "").lower().split(".")
    three = len(labels) > 2 and len(labels[-1]) == 2 and labels[-2] in SECOND_LEVEL
    return ".".join(labels[-3 if three else -2 :])


def is_ad_host(url: str) -> bool:
    return bool(AD_HOST.search(urlsplit(url).hostname or ""))


def _astro(value):
    """Astro's serialized props: [0, v] is a value (objects hold tuples), [1, [...]] an array."""
    if isinstance(value, list):
        if len(value) == 2 and isinstance(value[0], int) and not isinstance(value[0], bool):
            kind, inner = value
            if kind == 1 and isinstance(inner, list):
                return [_astro(x) for x in inner]
            if kind == 0 and isinstance(inner, dict):
                return _astro(inner)
            return inner
        return [_astro(x) for x in value]
    if isinstance(value, dict):
        return {k: _astro(v) for k, v in value.items()}
    return value


class _Players(HTMLParser):
    """The decoded props of OpenPlayer astro-islands, and the page's <video>/<source> files."""

    def __init__(self, html: str):
        super().__init__()
        self.props: list[dict] = []
        self.files: list[tuple[bool, str, str]] = []  # (is #videoplayer, src, label)
        self.title = ""
        self._in_title = False
        self.feed(html)
        self.close()

    def handle_starttag(self, tag, attrs):
        attrs = {name: value or "" for name, value in attrs}
        if tag == "astro-island":
            if PLAYER_COMPONENT.search(
                attrs.get("component-url", "") + " " + attrs.get("opts", "")
            ):
                try:
                    props = _astro(json.loads(attrs.get("props", "")))
                except ValueError:
                    return
                if isinstance(props, dict):
                    self.props.append(props)
        elif tag in ("video", "source") and attrs.get("src", "").strip():
            label = attrs.get("title") or attrs.get("label") or ""
            self.files.append((attrs.get("id") == "videoplayer", attrs["src"].strip(), label))
        elif tag == "meta" and attrs.get("property") == "og:title" and not self.title:
            self.title = attrs.get("content", "")
        elif tag == "title" and not self.title:
            self._in_title = True

    def handle_endtag(self, tag):
        if tag == "title":
            self._in_title = False

    def handle_data(self, data):
        if self._in_title:
            self.title += data


def _media(src, base: str) -> str:
    if not isinstance(src, str) or not src.strip():
        return ""
    url = urljoin(base, src.strip())
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or is_ad_host(url):
        return ""
    return url


def _same_site_first(found: list, base: str) -> list:
    same = [v for v in found if base and site_of(v[1]) == site_of(base)]
    return same or found


def open_player_sources(html: str, base: str = "") -> tuple:
    """(height, url, ext) of each quality an OpenPlayer (Astro) page offers, worst first.

    From props.sources, else props.initialSource; never the ad (vast) link."""
    found: list = []
    seen: set = set()

    def add(src, label=""):
        url = _media(src, base or "https://x.invalid/")
        if url and url not in seen:
            seen.add(url)
            suffix = PurePosixPath(urlsplit(url).path.rstrip("/")).suffix.lower()
            found.append((_height(str(label or ""), url), url, suffix or ".mp4"))

    def entry(item):
        if isinstance(item, str):
            add(item)
        elif isinstance(item, dict):
            add(
                item.get("src") or item.get("url"),
                item.get("name") or item.get("label") or item.get("quality") or "",
            )

    for props in _Players(html).props:
        for item in props.get("sources") or []:
            entry(item)
        if not found:
            entry(props.get("initialSource"))
    return tuple(sorted(_same_site_first(found, base), key=lambda v: v[0]))


def video_tag_sources(html: str, base: str = "") -> tuple:
    """(height, url, ext) of the page's own <video id=videoplayer>/<source> files, worst first."""
    found = []
    for _, src, label in sorted(_Players(html).files, key=lambda f: not f[0]):
        url = _media(src, base or "https://x.invalid/")
        if not url or (base and site_of(url) != site_of(base)):
            continue
        if not re.search(r"/get_(video|file)/|\.mp4/?$", urlsplit(url).path, re.I):
            continue
        if all(url != f[1] for f in found):
            suffix = PurePosixPath(urlsplit(url).path.rstrip("/")).suffix.lower()
            found.append((_height(label, url), url, suffix or ".mp4"))
    return tuple(sorted(found, key=lambda v: v[0]))


def parse_video(html: str, url: str) -> Video | None:
    flashvars = parse_flashvars(html)
    found = variants(flashvars, url) if is_video_page(html, flashvars) else ()
    title = flashvars.get("video_title", "").strip() if found else ""
    if not found:
        # no kt_player: an OpenPlayer (Astro) island, then the page's own <video> tag
        players = _Players(html)
        found = open_player_sources(html, url) or video_tag_sources(html, url)
        if not found:
            return None
        title = next(
            (
                p[k].strip()
                for p in players.props
                for k in ("title", "videoTitle", "name")
                if isinstance(p.get(k), str) and p[k].strip()
            ),
            "",
        )
    if not title:
        title = _Links(html).title
    return Video(urldefrag(url).url, " ".join(title.split()), found)


# --- listings -----------------------------------------------------------------------------------


class _Links(HTMLParser):
    """Video links, pager links and ajax pager elements of a page."""

    def __init__(self, html: str = ""):
        super().__init__()
        self.title = ""
        self.anchors: dict[str, dict] = {}
        self.pages: list[str] = []  # rel=next first, then pagination links
        self.ajax: list[tuple[int, str, str]] = []  # (from, block id, parameters)
        self.numbered: list[tuple[int, str]] = []  # "Go to page N" links
        self.plain: list[str] = []  # every link (for ?page=N and /page/N/ pagers)
        self.marked = bool(FINGERPRINT.search(html))
        self._href = ""
        self._in_title = False
        self._pager = ""
        self._depth = 0
        self._caption = ""  # the tag of a title element inside the current link
        if html:
            self.feed(html)
            self.close()

    def handle_starttag(self, tag, attrs):
        attrs = {name: value or "" for name, value in attrs}
        classes = attrs.get("class", "").lower().split()
        if self._depth:
            self._depth += tag == self._pager
        elif any(c in ("pagination", "pager", "paging") for c in classes):
            self._pager, self._depth = tag, 1
        block, params = attrs.get("data-block-id"), attrs.get("data-parameters")
        ajax = "ajax" in attrs.get("data-action", "")
        if ajax and block and params:
            number = _from(params)
            if number is not None:
                self.ajax.append((number, block, params))
        if tag == "a" and attrs.get("href", "").strip():
            self.plain.append(attrs["href"].strip())
            label = re.fullmatch(r"\s*go to page\s+(\d+)\s*", attrs.get("aria-label", ""), re.I)
            if label:
                self.numbered.append((int(label[1]), attrs["href"].strip()))
        if tag in ("a", "link"):
            href = attrs.get("href", "").strip()
            usable = href and not href.startswith(("#", "javascript:"))
            if {"prev", "previous", "first"} & (
                set(classes) | set(attrs.get("rel", "").lower().split())
            ):
                usable = False  # the crawl only goes forward
            if "next" in attrs.get("rel", "").lower().split() and usable:
                self.pages.insert(0, href)
            elif tag == "a" and usable and not ajax and (self._depth or "next" in classes):
                self.pages.append(href)
        if tag == "a":
            self._href = attrs.get("href", "").strip()
            if self._href:
                found = self.anchors.setdefault(
                    self._href, {"title": "", "card": "", "text": "", "alt": "", "image": False}
                )
                found["title"] = found["title"] or attrs.get("title", "").strip()
        elif tag == "img" and self._href:
            found = self.anchors[self._href]
            found["image"] = True
            found["alt"] = found["alt"] or attrs.get("alt", "").strip()
        elif tag == "title" and not self.title:
            self._in_title = True
        elif (
            self._href
            and not self._caption
            and (TITLE_CLASSES & set(classes) or any("_title_" in c for c in classes))
        ):
            self._caption = tag

    def handle_endtag(self, tag):
        if self._depth and tag == self._pager:
            self._depth -= 1
        if tag == "a":
            self._href = self._caption = ""
        elif tag == self._caption:
            self._caption = ""
        elif tag == "title":
            self._in_title = False

    def handle_data(self, data):
        if self._in_title:
            self.title += data
        elif self._href and self._caption:
            card = self.anchors[self._href]
            card["card"] = " ".join((card["card"] + " " + data).split())
        elif self._href and len(text := " ".join(data.split())) > len(
            self.anchors[self._href]["text"]
        ):
            self.anchors[self._href]["text"] = text


def _words(text: str) -> str:
    """The text of a link, or nothing if it is only a duration or a count."""
    return "" if re.fullmatch(r"[\d:.,%\sKMkm]*", text) else text


def _from(parameters: str) -> int | None:
    for part in re.split(r"[;+]", parameters):
        key, _, value = part.partition(":")
        if key.strip().startswith("from") and value.strip().isdigit():
            return int(value)
    return None


def _same_site(one: str, other: str) -> bool:
    hosts = [(urlsplit(u).hostname or "").removeprefix("www.") for u in (one, other)]
    return hosts[0] == hosts[1]


def _join(base: str, href: str) -> str | None:
    try:
        address = urldefrag(urljoin(base, href.strip())).url
        parts = urlsplit(address)
    except ValueError:
        return None
    return address if parts.scheme in ("http", "https") and parts.hostname else None


def video_id(url: str) -> str | None:
    found = VIDEO_PATH.match(urlsplit(url).path)
    return found[1] if found else None


def _playlist_key(path: str) -> str:
    return re.sub(r"^/[a-z]{2}(?=/playlists/)", "", path.lower())


def playlist_video(url: str, base: str | None = None) -> str:
    """The `video=<slug>` of a playlist page address ("" if none, or not on `base`'s playlist)."""
    parts = urlsplit(url)
    here = PLAYLIST_PATH.match(parts.path)
    if not here:
        return ""
    if base is not None:
        there = PLAYLIST_PATH.match(urlsplit(base).path)
        if not there or _playlist_key(there[1]) != _playlist_key(here[1]):
            return ""
    return dict(parse_qsl(parts.query)).get("video", "").strip()


def video_links(html: str, base: str) -> list[tuple[str, str]]:
    """(page address, title) of each video the page links to, once, in page order."""
    return _videos(_Links(html), base)


def _videos(links: _Links, base: str) -> list[tuple[str, str]]:
    found: dict[str, list] = {}
    for href, info in links.anchors.items():
        address = _join(base, href)
        if not (address and _same_site(address, base)):
            continue
        number = video_id(address)
        path = urlsplit(address).path
        on_video = bool(SLUG_PATH.match(urlsplit(base).path) or video_id(base))
        slug_only = (
            SLUG_PATH.match(path)
            if not number and not on_video and (links.marked or is_listing_url(base))
            else None
        )
        if slug_only:
            chosen = unquote(slug_only[1]).lower()
            if chosen in RESERVED_SLUGS:
                continue
            number = f"slug:{chosen}"
            address = urldefrag(address).url
            slug = re.sub(r"[-_]+", " ", chosen).strip()
        elif number:
            slug = (path.rstrip("/").rpartition("/")[2] or "").replace("-", " ")
        elif chosen := playlist_video(address, base):
            number = f"pl:{chosen}"
            parts = urlsplit(address)
            address = parts._replace(query=urlencode({"video": chosen}), fragment="").geturl()
            slug = re.sub(r"[-_]+", " ", chosen).strip()
        else:
            continue
        alt = "" if info["alt"].strip().lower() in GENERIC_ALT else info["alt"]
        title = info["title"] or info["card"] or _words(info["text"]) or alt
        if number in found:
            found[number][1] = found[number][1] or title
        else:
            found[number] = [address, title or (slug if not slug.isdigit() else "")]
    return [(address, title) for address, title in found.values()]


AJAX_KEYS = {"mode", "function", "block_id"}


def _page_number(query: str) -> int:
    """The `from` (or `from_xxx`, or `page`) page number of a query; 1 if it has none."""
    for key, value in parse_qsl(query, keep_blank_values=True):
        if (key.startswith("from") or key == "page") and value.strip().isdigit():
            return int(value)
    return 1


def _current(url: str) -> int:
    """The page number an address stands for: ?page=N, from=N or /page/N/."""
    parts = urlsplit(url)
    in_path = PAGE_IN_PATH.search(parts.path)
    return max(_page_number(parts.query), int(in_path[1]) if in_path else 1)


def _strip_page(path: str) -> str:
    return PAGE_IN_PATH.sub("/", path).rstrip("/").lower()


def next_pages(html: str, base: str, listing: str) -> list[str]:
    """Where the page says more of the list is: rel=next and pager links, then ajax pages."""
    return _pages(_Links(html), base, listing)


def _pages(links: _Links, base: str, listing: str, current: int | None = None) -> list[str]:
    """Pager addresses further on than page `current` (the `from` of `listing` if not given).
    An https list only continues over https: the site's cookie goes with the request."""
    parts = urlsplit(listing)
    if current is None:
        current = _page_number(parts.query)
        if in_path := PAGE_IN_PATH.search(parts.path):
            current = max(current, int(in_path[1]))
    found = []
    for href in links.pages:
        address = _join(base, href)
        if not (address and _same_site(address, base)) or playlist_video(address):
            continue
        path = urlsplit(address).path
        if NOT_A_PAGE.match(path) and not NOT_A_PAGE.match(parts.path):
            continue
        found.append(address)
    # plain pagers of the listing itself: ?page=N or /page/N/ on the same path
    here = _strip_page(parts.path)
    numbers = list(links.numbered)
    for href in links.plain:
        address = _join(base, href)
        if not (address and _same_site(address, base)) or playlist_video(address):
            continue
        target = urlsplit(address)
        if _strip_page(target.path) != here or "video" in dict(parse_qsl(target.query)):
            continue
        in_path = PAGE_IN_PATH.search(target.path)
        number = int(in_path[1]) if in_path else _page_number(target.query)
        if number > 1 and not any(href == h for _, h in numbers):
            numbers.append((number, href))
    # "Go to page N" links: forward only, other parameters kept, the ?video= dropped
    for number, href in sorted(set(numbers)):
        address = _join(base, href)
        if number <= current or not (address and _same_site(address, base)):
            continue
        query = [
            (k, v)
            for k, v in parse_qsl(urlsplit(address).query, keep_blank_values=True)
            if k != "video"
        ]
        if not any(k == "page" for k, _ in query) and not PAGE_IN_PATH.search(
            urlsplit(address).path
        ):
            query.append(("page", str(number)))
        address = urlsplit(address)._replace(query=urlencode(query), fragment="").geturl()
        if address not in found:
            found.append(address)
    secure = urlsplit(listing).scheme == "https" or urlsplit(base).scheme == "https"
    plain = [
        (k, v)
        for k, v in parse_qsl(parts.query, keep_blank_values=True)
        if k not in AJAX_KEYS and k != "video" and not k.startswith("from")
    ]
    seen = set()
    for number, block, parameters in sorted(set(links.ajax)):
        if number <= current:
            continue
        given = {}
        for part in re.split(r"[;+]", parameters):
            key, _, value = part.partition(":")
            if key.strip():
                given[key.strip()] = str(int(value)) if value.strip().isdigit() else value.strip()
        query = [(k, v) for k, v in plain if k not in given]
        query += [("mode", "async"), ("function", "get_block"), ("block_id", block)]
        query += list(given.items())
        address = parts._replace(query=urlencode(query), fragment="").geturl()
        if address not in seen:
            seen.add(address)
            found.append(address)
    if secure:
        found = [a for a in found if urlsplit(a).scheme == "https"]
    return found


def worth_trying(url: str) -> bool:
    """Whether the address looks like one of a KVS video or list: the page is then read."""
    path = urlsplit(url).path
    return bool(VIDEO_PATH.match(path) or LISTING_PATH.match(path))


def cookie_domain(url: str) -> str:
    """The site whose browser cookies a page of `url` gets: its host without `www.`."""
    return (urlsplit(url).hostname or "").removeprefix("www.")


def is_listing_url(url: str) -> bool:
    return bool(LISTING_PATH.match(urlsplit(url).path))


# --- reading pages ------------------------------------------------------------------------------


def is_challenge(status: int, html: str) -> bool:
    """A page with nothing to download that looks like a browser check."""
    if parse_flashvars(html).get("video_url") or video_links(html, "http://x.test/"):
        return False
    if open_player_sources(html):
        return False
    head = html[:SCAN_BYTES]
    if CHALLENGE_MARKERS.search(head):
        return True
    if status not in BLOCKED or len(html) >= SMALL_BODY:
        return False  # a bare 403/429 or the word "challenge" alone is not a browser check
    tiny = len(re.sub(r"<[^>]+>", "", html).strip()) < 400
    return bool(WEAK_MARKERS.search(head)) or ("<noscript" in html.lower() and tiny)


def classify(status: int, html: str, url: str) -> str | None:
    """ "video", "listing", "challenge" or None for a page that is not a KVS page."""
    if is_video_page(html):
        return "video"
    if (playlist_video(url) or not is_listing_url(url)) and open_player_sources(html, url):
        return "video"
    if video_id(url) and "kt_player" in html:
        return None  # a video page whose player settings we can't read is not a listing
    if video_links(html, url) and (FINGERPRINT.search(html) or is_listing_url(url)):
        return "listing"
    return "challenge" if is_challenge(status, html) else None


async def load(
    client: httpx.AsyncClient, url: str, headers: dict | None = None, limit: int = MAX_BYTES
):
    """(status, text, final address) of a page. Cookies stay with the page's own host."""
    sent = {k: v for k, v in (headers or {}).items() if k.lower() not in ("range", "host")}
    if not any(k.lower() == "user-agent" for k in sent):
        sent["User-Agent"] = AGENT
    sent.setdefault("Accept", "text/html,application/xhtml+xml,*/*;q=0.8")
    try:
        async with open_page(client, "GET", url, sent) as (response, _):
            body = bytearray()
            async for chunk in response.aiter_bytes():
                body += chunk
                if len(body) > limit:
                    break
            encoding = response.charset_encoding or "utf-8"
            status, final = response.status_code, str(response.url)
    except (httpx.HTTPError, httpx.InvalidURL, StreamError, ValueError) as error:
        raise StreamError(f"Could not read the page: {error or type(error).__name__}") from None
    try:
        return status, body.decode(encoding, errors="replace"), final
    except LookupError:
        return status, body.decode(errors="replace"), final


async def resolve(url: str, client: httpx.AsyncClient, headers: dict | None = None) -> Video | None:
    """The MP4 links of the video page `url`; None if it is not a KVS video page.

    Raises Challenge if the site wants a browser check."""
    status, html, final = await load(client, url, headers)
    if video := parse_video(html, final):
        return video
    if classify(status, html, final) == "challenge":
        raise Challenge(CHALLENGE)
    return None


async def list_listing(
    url: str,
    limit: int,
    client: httpx.AsyncClient,
    headers: dict | None = None,
    first: tuple | None = None,
):
    """The videos of a listing page and the pages after it, up to `limit` (+1 to tell more)."""
    from .. import playlist  # imported late: playlist reads KVS pages through this module

    status, html, final = first or await load(client, url, headers)
    if first is None and classify(status, html, final) == "challenge":
        raise Challenge(CHALLENGE)
    videos: dict[str, tuple[str, str]] = {}
    seen = {urldefrag(url).url, urldefrag(final).url}
    title = _Links(html).title
    queue: deque[str] = deque()
    note = ""
    pages = 0
    current = _current(url)
    while True:
        links = _Links(html)
        before = len(videos)
        for address, name in _videos(links, final):
            videos.setdefault(video_id(address) or address, (address, name))
        if len(videos) == before or len(videos) > limit:
            break
        queue.extend(a for a in _pages(links, final, url, current) if a not in queue)
        while queue and queue[0] in seen:
            queue.popleft()
        if not queue:
            break
        if (pages := pages + 1) >= MAX_PAGES:
            note = f"The list may be incomplete: stopped after {MAX_PAGES} pages."
            break
        await asyncio.sleep(PAUSE)
        target = queue.popleft()
        seen.add(target)
        current = _current(target)
        try:
            status, html, address = await load(client, target, headers)
        except StreamError as error:
            note = f"The list may be incomplete: {error}"
            break
        if status >= 400:
            note = f"The list may be incomplete: a page answered with error {status}."
            break
        seen.add(address)
        final = url if "mode=async" in target else address
    found = list(videos.values())
    digits = max(2, len(str(min(len(found), limit))))
    entries = [
        playlist.Entry(
            address,
            "ytdlp",
            playlist._title(name),
            number,
            None,
            ".mp4",
            url,
            digits=digits,
        )
        for number, (address, name) in enumerate(found[:limit], 1)
    ]
    heading = playlist._without_site(playlist._title(" ".join(title.split())), url)
    return playlist.Playlist(
        heading or playlist._name_from(url), entries, len(found) > limit, note=note
    )
