"""Firefox's normal-tab cookies, for yt-dlp.

Given only `firefox`, yt-dlp loads every row of cookies.sqlite, so the cookies of container tabs
and of embedded (partitioned) frames overwrite the normal ones of the same name, and sites then
call the sign-in invalid. It also copies only cookies.sqlite, not the -wal file with the newest
rows. So Grabbit makes its own copy, with the -wal merged in and only the rows of normal tabs,
in a private folder that lives as long as one yt-dlp run. The profile itself is never written.
Anything that goes wrong falls back to plain `firefox`.
"""

import asyncio
import glob
import os
import shutil
import sqlite3
import sys
import tempfile
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, closing


def _roots() -> list[str]:
    """Where yt-dlp looks for Firefox profiles on this system, in its order."""
    if sys.platform == "win32":
        return [
            os.path.expandvars(r"%APPDATA%\Mozilla\Firefox\Profiles"),
            os.path.expandvars(
                r"%LOCALAPPDATA%\Packages\Mozilla.Firefox_n80bbvh6b1yt2"
                r"\LocalCache\Roaming\Mozilla\Firefox\Profiles"
            ),
        ]
    if sys.platform == "darwin":
        return [os.path.expanduser("~/Library/Application Support/Firefox/Profiles")]
    config = os.environ.get("XDG_CONFIG_HOME", os.path.expanduser("~/.config"))
    return [
        os.path.join(config, "mozilla/firefox"),
        *map(
            os.path.expanduser,
            (
                "~/.mozilla/firefox",
                "~/.var/app/org.mozilla.firefox/config/mozilla/firefox",
                "~/.var/app/org.mozilla.firefox/.mozilla/firefox",
                "~/snap/firefox/common/.mozilla/firefox",
            ),
        ),
    ]


def profile_database() -> str | None:
    """The cookies.sqlite yt-dlp would pick: the most recently changed one."""
    found = []
    for root in map(os.path.abspath, _roots()):
        for pattern in ("", "*/", "Profiles/*/"):
            found += glob.iglob(os.path.join(root, pattern, "cookies.sqlite"))
    return max(found, key=lambda path: os.lstat(path).st_mtime, default=None)


def _copy_normal_cookies(source: str, folder: str) -> None:
    target = os.path.join(folder, "cookies.sqlite")
    shutil.copyfile(source, target)
    wal = source + "-wal"
    if os.path.isfile(wal) and os.path.getsize(wal):
        shutil.copyfile(wal, target + "-wal")  # opening the copy merges it in
    with closing(sqlite3.connect(target)) as connection:
        connection.execute("PRAGMA journal_mode=delete")
        connection.execute("DELETE FROM moz_cookies WHERE originAttributes<>''")
        connection.commit()


@asynccontextmanager
async def cookie_options(browser: str, cookies_file: str = "") -> AsyncIterator[list[str]]:
    """yt-dlp's options to use the sign-in of `browser`, else the cookies.txt `cookies_file`;
    none when both are off. Hold it for one yt-dlp run: the copies are deleted on leaving."""
    from .ytdlp import BROWSERS  # late: ytdlp imports this module

    if browser not in BROWSERS:
        if not cookies_file:
            yield []
            return
        # yt-dlp rewrites the file it is given, so it gets a private copy, never the user's file
        copy_folder = tempfile.mkdtemp(prefix="grabbit-cookies-")
        try:
            target = os.path.join(copy_folder, "cookies.txt")
            try:
                await asyncio.to_thread(shutil.copyfile, cookies_file, target)
                yield ["--cookies", target]
            except OSError:
                yield []
        finally:
            shutil.rmtree(copy_folder, ignore_errors=True)
        return
    folder = None
    try:
        if browser == "firefox" and (source := await asyncio.to_thread(profile_database)):
            # nothing may await between here and the try: the folder holds live sign-in cookies
            folder = tempfile.mkdtemp(prefix="grabbit-cookies-")  # private to the user
            try:
                _copy_normal_cookies(source, folder)  # milliseconds; not cancellable halfway
                browser = f"firefox:{folder}"
            except (OSError, sqlite3.Error):  # as before: yt-dlp reads the profile itself
                shutil.rmtree(folder, ignore_errors=True)
                folder = None
        yield ["--cookies-from-browser", browser]
    finally:
        if folder:
            shutil.rmtree(folder, ignore_errors=True)


def _host_matches(host: str, domain: str) -> bool:
    host = host.lstrip(".").lower()
    return host == domain or host.endswith("." + domain)


def _read_cookie_header(source: str, domain: str) -> str | None:
    with tempfile.TemporaryDirectory(prefix="grabbit-cookies-") as folder:  # private to the user
        _copy_normal_cookies(source, folder)
        with closing(sqlite3.connect(os.path.join(folder, "cookies.sqlite"))) as connection:
            rows = connection.execute(
                "SELECT host, name, value, isSecure, expiry FROM moz_cookies"
            ).fetchall()
    now = time.time()
    pairs = [
        f"{name}={value}"
        for host, name, value, _secure, expiry in rows
        # expiry is in seconds (older profiles: milliseconds); 0 is a session cookie
        if _host_matches(host, domain)
        and (not expiry or (expiry / 1000 if expiry > 1e11 else expiry) > now)
        and value.isascii()
        and not any(c in name + value for c in ";\r\n\0 ")
    ]
    return "; ".join(pairs) or None


async def site_cookie(browser: str, domain: str) -> str | None:
    """A `Cookie` header value with the normal-tab cookies Firefox holds for `domain` and its
    subdomains. None for any other browser (the others encrypt theirs: yt-dlp does that, Grabbit
    does not), when Firefox has none, or when anything goes wrong. The caller sends the value
    over https to that site only, and never logs it."""
    if browser != "firefox" or not (source := await asyncio.to_thread(profile_database)):
        return None
    try:
        return await asyncio.to_thread(_read_cookie_header, source, domain)
    except (OSError, sqlite3.Error):
        return None
