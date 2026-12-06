"""Firefox cookies for yt-dlp: made-up databases only, in an empty home."""

# ruff: noqa: ASYNC240, ASYNC110 - tiny local files, and a wait for a task to start

import asyncio
import json
import os
import shutil
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

import pytest

from grabbit.core import playlist
from grabbit.core.streams import firefox

ROWS = [  # host, name, value, originAttributes
    (".youtube.com", "SID", "normal", ""),
    (".youtube.com", "SID", "container", "^userContextId=2"),
    (".youtube.com", "SAPISID", "framed", "^partitionKey=%28https%2Cexample.com%29"),
    (".youtube.com", "PRIVATE", "private", "^privateBrowsingId=1"),
]


def make(path: Path, rows=ROWS, wal_rows=()):
    """A cookies.sqlite in WAL mode; `wal_rows` stay in the -wal file, as with a running Firefox."""
    path.parent.mkdir(parents=True, exist_ok=True)
    keep = sqlite3.connect(path)
    keep.execute("PRAGMA journal_mode=wal")
    keep.execute("PRAGMA wal_autocheckpoint=0")
    keep.execute(
        "CREATE TABLE moz_cookies (host TEXT, name TEXT, value TEXT, path TEXT DEFAULT '/',"
        " expiry INTEGER DEFAULT 4102444800, isSecure INTEGER DEFAULT 1,"
        " originAttributes TEXT NOT NULL DEFAULT '')"
    )
    keep.executemany(
        "INSERT INTO moz_cookies (host, name, value, originAttributes) VALUES (?,?,?,?)", rows
    )
    keep.commit()
    keep.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    keep.executemany(
        "INSERT INTO moz_cookies (host, name, value, originAttributes) VALUES (?,?,?,?)", wal_rows
    )
    keep.commit()
    return keep  # open: closing it would merge the -wal file


def firefox_folder(home: Path) -> Path:
    """Where this system's Firefox keeps profiles, under the test's empty home."""
    return home / ("Mozilla/Firefox/Profiles" if sys.platform == "win32" else ".mozilla/firefox")


@pytest.fixture
def profile(home):
    return firefox_folder(home) / "abc.default"


def read(folder):
    # closed at once: Windows can't delete a folder with an open file in it
    with closing(sqlite3.connect(Path(folder) / "cookies.sqlite")) as db:
        return sorted(db.execute("SELECT name, value FROM moz_cookies"))


def snapshot(folder):
    return {p.name: p.read_bytes() for p in folder.iterdir()}


async def test_only_normal_tab_cookies_are_kept_and_the_profile_is_untouched(profile):
    keep = make(profile / "cookies.sqlite", wal_rows=[(".youtube.com", "NEW", "wal", "")])
    assert (profile / "cookies.sqlite-wal").stat().st_size
    before = snapshot(profile)
    async with firefox.cookie_options("firefox") as options:
        assert options[0] == "--cookies-from-browser"
        name, _, folder = options[1].partition(":")
        assert name == "firefox" and Path(folder).is_dir()
        assert read(folder) == [("NEW", "wal"), ("SID", "normal")]
        if os.name == "posix":
            assert Path(folder).stat().st_mode & 0o077 == 0
    assert not Path(folder).exists()
    assert snapshot(profile) == before
    keep.close()


async def test_the_folder_is_gone_after_failure_and_cancel(profile):
    make(profile / "cookies.sqlite").close()
    folders = []
    for error in (RuntimeError, KeyboardInterrupt):
        with pytest.raises(error):
            async with firefox.cookie_options("firefox") as options:
                folders.append(options[1].partition(":")[2])
                raise error
    import asyncio

    async def run():
        async with firefox.cookie_options("firefox") as options:
            folders.append(options[1].partition(":")[2])
            await asyncio.sleep(30)

    task = asyncio.create_task(run())
    while len(folders) < 3:
        await asyncio.sleep(0.01)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert len(folders) == 3 and not any(Path(f).exists() for f in folders)


async def test_the_newest_profile_is_taken(home):
    first, *_, last = map(Path, firefox._roots())  # two different places it searches
    make(first / "old/cookies.sqlite", [("a", "OLD", "1", "")]).close()
    make(last / "new/cookies.sqlite", [("a", "NEW", "1", "")]).close()
    os.utime(first / "old/cookies.sqlite", (1, 1))
    async with firefox.cookie_options("firefox") as options:
        assert read(options[1].partition(":")[2]) == [("NEW", "1")]


@pytest.mark.parametrize("damage", ["none", "garbage"])
async def test_without_a_usable_profile_it_is_plain_firefox(home, profile, damage):
    if damage == "garbage":
        profile.mkdir(parents=True)
        (profile / "cookies.sqlite").write_bytes(b"not a database" * 100)
    async with firefox.cookie_options("firefox") as options:
        assert options == ["--cookies-from-browser", "firefox"]
    assert not list(Path(firefox.tempfile.gettempdir()).glob("grabbit-cookies-*"))


async def test_other_browsers_are_left_alone(profile):
    make(profile / "cookies.sqlite").close()
    async with firefox.cookie_options("chrome") as options:
        assert options == ["--cookies-from-browser", "chrome"]


async def test_the_playlist_gets_the_filtered_folder(profile, tmp_path, monkeypatch):
    make(profile / "cookies.sqlite").close()
    script = tmp_path / "yt-dlp.py"
    script.write_text(
        "import sys, json, pathlib, sqlite3\n"
        "arg = sys.argv[sys.argv.index('--cookies-from-browser') + 1]\n"
        "db = pathlib.Path(arg.partition(':')[2]) / 'cookies.sqlite'\n"
        "names = sqlite3.connect(db).execute('SELECT value FROM moz_cookies').fetchall()\n"
        "pathlib.Path(__file__).with_name('seen').write_text(json.dumps([arg, names]))\n"
        "print(json.dumps({'_type': 'video', 'id': '1', 'title': 't', 'url': 'http://s.test/1'}))\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(playlist, "_command", lambda: [sys.executable, str(script)])
    await playlist.list_playlist("http://s.test/list", browser="firefox")
    arg, names = json.loads((tmp_path / "seen").read_text())
    assert names == [["normal"]]
    assert not Path(arg.partition(":")[2]).exists()


@pytest.mark.skipif(not shutil.which("yt-dlp"), reason="yt-dlp is not installed")
async def test_the_installed_ytdlp_reads_the_filtered_cookies(profile, tmp_path):
    """yt-dlp's own loader, offline: the page is made up, only the saved cookie jar matters."""
    make(profile / "cookies.sqlite").close()
    jar = tmp_path / "jar.txt"
    import asyncio

    async with firefox.cookie_options("firefox") as options:
        process = await asyncio.create_subprocess_exec(
            shutil.which("yt-dlp"), "--ignore-config", *options, "--cookies", str(jar),
            "--skip-download", "--simulate", "--", "http://127.0.0.1:9/x",
            stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL,
        )  # fmt: skip
        await process.wait()
    text = jar.read_text() if jar.exists() else ""
    assert "normal" in text and "container" not in text and "framed" not in text


@pytest.mark.parametrize("error", [RuntimeError, asyncio.CancelledError])
async def test_no_folder_is_left_when_the_copy_is_interrupted(profile, monkeypatch, error):
    make(profile / "cookies.sqlite").close()
    copy, folders = firefox._copy_normal_cookies, []

    def interrupted(source, folder):
        copy(source, folder)  # the live cookies are on disk by now
        folders.append(folder)
        raise error

    monkeypatch.setattr(firefox, "_copy_normal_cookies", interrupted)
    with pytest.raises(error):
        async with firefox.cookie_options("firefox"):
            pass
    assert len(folders) == 1 and not Path(folders[0]).exists()
