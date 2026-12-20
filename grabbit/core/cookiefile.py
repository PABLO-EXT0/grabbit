"""Login cookies from a cookies.txt file (the Netscape format browsers' export add-ons write).

Only the cookies that match a request's host, path and scheme are put in its Cookie header, and
only for that host: this module never logs a cookie's name or value.
"""

import os
import time
from dataclasses import dataclass
from urllib.parse import urlsplit

HTTPONLY = "#HttpOnly_"


@dataclass(frozen=True)
class Cookie:
    domain: str  # lower case, no leading dot
    subdomains: bool
    path: str
    secure: bool
    expires: int  # 0: a session cookie
    name: str
    value: str


def parse(text: str) -> list[Cookie]:
    """The cookies in a cookies.txt; comments, blank and malformed lines are skipped."""
    cookies = []
    for line in text.splitlines():
        line = line.strip("\r\n")
        if line.startswith(HTTPONLY):
            line = line[len(HTTPONLY) :]
        elif not line.strip() or line.startswith("#"):
            continue
        fields = line.split("\t")
        if len(fields) != 7:
            continue
        domain, flag, path, secure, expires, name, value = fields
        try:
            stamp = int(float(expires or 0))
        except ValueError:
            continue
        domain = domain.strip().lstrip(".").lower()
        if not domain or not name or any(c in name + value for c in ";\r\n\0"):
            continue
        cookies.append(
            Cookie(
                domain,
                (flag.upper() == "TRUE" or fields[0].startswith(".")),
                path or "/",
                secure.upper() == "TRUE",
                stamp,
                name,
                value,
            )
        )
    return cookies


def _matches(cookie: Cookie, host: str, path: str, https: bool, now: float) -> bool:
    if cookie.secure and not https:
        return False
    if cookie.expires and cookie.expires <= now:
        return False
    if host != cookie.domain and not (cookie.subdomains and host.endswith("." + cookie.domain)):
        return False
    prefix = cookie.path.rstrip("/")
    return path == cookie.path or path.startswith(prefix + "/") or cookie.path == "/"


def header_for(cookies: list[Cookie], url: str, now: float | None = None) -> str | None:
    """The `Cookie` header value for `url`, or None when no cookie applies."""
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    if not host or parts.scheme not in ("http", "https"):
        return None
    when = time.time() if now is None else now
    chosen = [
        c for c in cookies if _matches(c, host, parts.path or "/", parts.scheme == "https", when)
    ]
    chosen.sort(key=lambda c: -len(c.path))  # most specific path first
    return "; ".join(f"{c.name}={c.value}" for c in chosen) or None


class CookieJar:
    """A cookies.txt re-read whenever the file changes. An unset, missing or bad file is empty."""

    def __init__(self) -> None:
        self._path = ""
        self._stamp: tuple[float, int] | None = None
        self._cookies: list[Cookie] = []

    def load(self, path: str) -> list[Cookie]:
        if not path:
            self._path, self._stamp, self._cookies = "", None, []
            return self._cookies
        try:
            info = os.stat(path)
            stamp = (info.st_mtime, info.st_size)
            if path != self._path or stamp != self._stamp:
                with open(path, encoding="utf-8", errors="replace") as handle:
                    self._cookies = parse(handle.read())
                self._path, self._stamp = path, stamp
        except OSError:
            self._path, self._stamp, self._cookies = path, None, []
        return self._cookies

    def header(self, path: str, url: str) -> str | None:
        return header_for(self.load(path), url)
