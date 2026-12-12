"""Facebook share links, which yt-dlp does not know: find the page they lead to.

`facebook.com/share/v/ID`, `/share/r/ID`, `/share/p/ID` and `fb.watch/ID` only redirect to the
real video page (`/watch/?v=ID`, `/reel/ID`, ...). Without a sign-in Facebook sends the
redirect on to its login page: that is reported here, with advice, instead of as an
unsupported address. The Cookie header of the job, if it has one, is sent to Facebook hosts only.
"""

import re
from urllib.parse import urljoin, urlsplit

import httpx

from .base import StreamError
from .firefox import site_cookie

HOPS = 8
TIMEOUT = 10.0
USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko)"
    " Chrome/131.0.0.0 Safari/537.36"
)
LOGIN_REQUIRED = (
    "Facebook needs you to be logged in: enable browser cookies in settings and retry."
    " Sign in to Facebook in that browser first (in Firefox, in a normal tab)."
)
LOGIN_VIA_PAGE = (
    "Facebook needs you to be logged in, and Grabbit can't read that browser's sign-in."
    " Open the video on facebook.com while signed in and use the Download button there."
)
HOSTS = re.compile(r"^((www|m|web)\.)?facebook\.com$")
SHARE = re.compile(r"^/share/(v|r|p)/", re.IGNORECASE)
# What yt-dlp's Facebook extractor says when the page wants a sign-in.
LOGIN_ERRORS = (
    "registered users",
    "log in to continue",
    "login required",
    "requires authentication",
    "no video found",
    "check if this post is accessible",
)


def is_share_link(url: str) -> bool:
    """Whether `url` is a Facebook link that only redirects to the video page."""
    try:
        parts = urlsplit(url)
    except ValueError:
        return False
    host = (parts.hostname or "").lower()
    if parts.scheme not in ("http", "https"):
        return False
    return host == "fb.watch" or bool(HOSTS.match(host) and SHARE.match(parts.path))


def is_login_error(reason: str) -> bool:
    """Whether a yt-dlp error line is Facebook asking for a sign-in."""
    low = reason.lower()
    return "[facebook" in low and any(text in low for text in LOGIN_ERRORS)


def _is_facebook(host: str) -> bool:
    return (
        host in ("fb.watch", "mbasic.facebook.com")
        or bool(HOSTS.match(host))
        or host.endswith(".facebook.com")
    )


def _allowed(url: str, trusted: frozenset[str]) -> bool:
    """Whether `url` may be requested: https to a Facebook host (`trusted` hosts, for tests
    with a local server, may also use http)."""
    try:
        parts = urlsplit(url)
        host = (parts.hostname or "").lower()
    except ValueError:
        return False
    if host in trusted:
        return parts.scheme in ("http", "https")
    return parts.scheme == "https" and _is_facebook(host)


def _is_login_page(url: str) -> bool:
    parts = urlsplit(url)
    return bool(re.match(r"^/(login|checkpoint)(/|\.php|$)", parts.path, re.IGNORECASE))


async def follow(
    url: str,
    cookie: str | None = None,
    client=None,
    trusted: frozenset[str] = frozenset(),
) -> str:
    """The address `url` redirects to, by hand, so that each hop is checked before it is
    requested: https and a Facebook host only (`trusted` extra hosts are for tests). A hop that
    fails the check, network trouble or too many hops leave the original `url`.
    Raises StreamError for a login page."""
    original = url
    own = client is None
    client = client or httpx.AsyncClient(timeout=TIMEOUT)
    try:
        for _ in range(HOPS):
            if not _allowed(url, trusted):
                return original
            headers = {"User-Agent": USER_AGENT, "Accept-Language": "en-US,en;q=0.9"}
            if cookie:
                headers["Cookie"] = cookie
            try:
                async with client.stream("GET", url, headers=headers) as response:
                    target = response.headers.get("location")
                    redirect = response.is_redirect and target
                if not redirect:
                    return url
                url = urljoin(url, target)
            except (httpx.HTTPError, httpx.InvalidURL, ValueError):
                return original  # let yt-dlp try the address it was given
            if _allowed(url, trusted) and _is_login_page(url):
                raise StreamError(LOGIN_REQUIRED)
        return original
    finally:
        if own:
            await client.aclose()


async def resolve(
    url: str,
    headers: dict | None = None,
    client=None,
    trusted: frozenset[str] = frozenset(),
    browser: str = "",
) -> str:
    """`url` itself, or for a Facebook share link the page it leads to.

    Without a Cookie in `headers`, the sign-in of `browser` (the cookie setting) is used, if
    Grabbit can read it: Firefox only. The cookies go to Facebook hosts over https only."""
    if not is_share_link(url):
        return url
    cookie = next((v for k, v in (headers or {}).items() if k.lower() == "cookie"), None)
    if not cookie and browser:
        cookie = await site_cookie(browser, "facebook.com")
    try:
        return await follow(url, cookie, client, trusted)
    except StreamError:
        if cookie or browser in ("", "firefox"):
            raise
        raise StreamError(LOGIN_VIA_PAGE) from None  # a Chrome-family browser: no cookies
