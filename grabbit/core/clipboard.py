"""Spot downloadable addresses in text, e.g. what was copied to the clipboard.

Core never reads the clipboard itself; the GUI passes the text in.
"""

from __future__ import annotations

import re
from urllib.parse import urlsplit

from .rules import host_matches

_URL = re.compile(r"https?://[^\s<>\"'`]+", re.IGNORECASE)
_TRAILING = ".,;:!?)]}>’”"
# Sites whose pages yt-dlp can download (a page address is "likely downloadable" there).
VIDEO_SITES = (
    "youtube.com",
    "youtu.be",
    "vimeo.com",
    "dailymotion.com",
    "twitch.tv",
    "twitter.com",
    "x.com",
    "facebook.com",
    "fb.watch",
    "instagram.com",
    "tiktok.com",
    "reddit.com",
    "soundcloud.com",
    "bilibili.com",
)


def extract_urls(text: str) -> list[str]:
    """Every http(s) address in `text`, in order, without duplicates."""
    found: list[str] = []
    for match in _URL.finditer(text or ""):
        url = match[0]
        while url and url[-1] in _TRAILING:
            if url[-1] == ")" and url.count("(") >= url.count(")"):
                break  # part of the address, as in wikipedia links
            url = url[:-1]
        try:
            ok = bool(urlsplit(url).hostname)
        except ValueError:
            ok = False
        if ok and url not in found:
            found.append(url)
    return found


def is_downloadable(url: str) -> bool:
    """Whether the address is a file, a stream manifest or a page of a video site."""
    from .api import link_kind  # late: api is the heavier module

    if link_kind(url) in ("file", "stream"):
        return True
    host = urlsplit(url).hostname or ""
    return any(host_matches(site, host) or host_matches(f"*.{site}", host) for site in VIDEO_SITES)


def downloadable_urls(text: str) -> list[str]:
    """`extract_urls`, keeping only the addresses worth offering to download."""
    return [url for url in extract_urls(text) if is_downloadable(url)]
