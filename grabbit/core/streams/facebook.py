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
    return host == "fb.watch" or bool(HOSTS.match(host)) or host.endswith(".facebook.com")


def _is_login_page(url: str) -> bool:
    parts = urlsplit(url)
    return bool(re.match(r"^/(login|checkpoint)(/|\.php|$)", parts.path, re.IGNORECASE))


async def follow(url: str, cookie: str | None = None, client=None) -> str:
    """The address `url` redirects to, by hand, so that each hop can be checked.
    Raises StreamError for a login page. Network trouble leaves `url` as it is."""
    own = client is None
    client = client or httpx.AsyncClient(timeout=TIMEOUT)
    try:
        for _ in range(HOPS):
            headers = {"User-Agent": USER_AGENT, "Accept-Language": "en-US,en;q=0.9"}
            if cookie and _is_facebook((urlsplit(url).hostname or "").lower()):
                headers["Cookie"] = cookie
            try:
                async with client.stream("GET", url, headers=headers) as response:
                    target = response.headers.get("location")
                    redirect = response.is_redirect and target
            except httpx.HTTPError:
                return url  # let yt-dlp try the address it was given
            if not redirect:
                break
            url = urljoin(url, target)
            if _is_login_page(url):
                raise StreamError(LOGIN_REQUIRED)
        return url
    finally:
        if own:
            await client.aclose()


async def resolve(url: str, headers: dict | None = None, client=None) -> str:
    """`url` itself, or for a Facebook share link the page it leads to."""
    if not is_share_link(url):
        return url
    cookie = next((v for k, v in (headers or {}).items() if k.lower() == "cookie"), None)
    return await follow(url, cookie, client)
