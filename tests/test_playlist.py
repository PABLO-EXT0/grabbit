"""Playlist listing: fake yt-dlp output only."""

import asyncio
import json
import os
import sys

import pytest

from grabbit.app.service import AppService, Settings
from grabbit.core import pagelinks, playlist
from grabbit.core.api import Manager
from grabbit.core.playlist import PlaylistError, file_name, folder_name, parse
from grabbit.core.streams import DRM_MESSAGE
from tests.helpers import until

PAGE = "http://site.test/list"


def flat(url, title="T", **more):
    return {"_type": "url", "url": url, "title": title, **more}


def listing(*entries, title="My list"):
    return {"_type": "playlist", "title": title, "entries": list(entries)}


def shared(*formats, title="Clip", **more):
    """An entry of a page holding several videos, as yt-dlp's generic extractor returns it."""
    return {
        "title": title,
        "webpage_url": PAGE,
        "url": formats[-1]["url"],
        "formats": list(formats),
        **more,
    }


def fmt(url, **more):
    headers = {"Referer": PAGE, "User-Agent": "x", "Cookie": "no"}
    return {"url": url, "protocol": "http", "http_headers": headers, **more}


def test_flat_entries_are_pages_unless_they_are_media():
    result = parse(
        listing(
            flat("https://site.test/watch?v=1", "One", duration=61),
            flat("https://cdn.test/two.mp3", "Two"),
            flat("https://cdn.test/three.m3u8", "Three"),
        ),
        PAGE,
    )
    assert (result.title, result.more, result.single) == ("My list", False, False)
    assert [(e.kind, e.number, e.ext) for e in result.entries] == [
        ("ytdlp", 1, ".mp4"),
        ("file", 2, ".mp3"),
        ("stream", 3, ".mp4"),
    ]
    assert result.entries[0].duration == 61
    assert all(e.referer is None for e in result.entries)


def test_videos_sharing_a_page_use_their_own_media_address():
    result = parse(
        listing(
            shared(fmt("http://cdn.test/a.webm", ext="webm"), fmt("http://cdn.test/a.mp4")),
            shared(
                fmt(
                    "http://cdn.test/v/low.m3u8",
                    protocol="m3u8_native",
                    manifest_url="http://cdn.test/v/master.m3u8",
                )
            ),
            shared(fmt("http://cdn.test/get?id=2", ext="mp4")),
        ),
        PAGE,
    )
    assert [(e.url, e.kind, e.ext) for e in result.entries] == [
        ("http://cdn.test/a.mp4", "file", ".mp4"),
        ("http://cdn.test/v/master.m3u8", "stream", ".mp4"),
        ("http://cdn.test/get?id=2", "file", ".mp4"),
    ]
    assert all(e.referer == PAGE for e in result.entries)
    assert PAGE not in [e.url for e in result.entries]


def test_the_quality_limit_picks_among_whole_files():
    formats = [fmt(f"http://cdn.test/{h}.mp4", height=h) for h in (360, 720, 1080)]
    formats.append(fmt("http://cdn.test/silent.mp4", height=2000, acodec="none"))
    data = listing(shared(*formats))
    assert parse(data, PAGE).entries[0].url.endswith("/1080.mp4")
    assert parse(data, PAGE, 720).entries[0].url.endswith("/720.mp4")
    assert parse(data, PAGE, 100).entries[0].url.endswith("/360.mp4")


def test_a_resolved_entry_with_its_own_page_goes_to_ytdlp():
    entry = shared(fmt("http://cdn.test/a.mp4")) | {"webpage_url": "http://site.test/v/9"}
    [found] = parse(listing(entry), PAGE).entries
    assert (found.url, found.kind, found.referer) == ("http://site.test/v/9", "ytdlp", None)


def test_a_single_video_is_not_a_playlist():
    result = parse({"title": "One", "webpage_url": PAGE, "formats": []}, PAGE)
    assert result.single and [(e.url, e.kind) for e in result.entries] == [(PAGE, "ytdlp")]
    media = "http://cdn.test/a.mp4"
    result = parse({"title": "a", "webpage_url": media, "url": media, "direct": True}, media)
    assert [(e.url, e.kind) for e in result.entries] == [(media, "file")]


def test_nested_playlists_are_flattened():
    data = listing(
        listing(flat("http://s.test/1"), flat("http://s.test/2")), flat("http://s.test/3")
    )
    assert [(e.url[-1], e.number) for e in parse(data, PAGE).entries] == [
        ("1", 1),
        ("2", 2),
        ("3", 3),
    ]


def test_only_the_first_200_are_listed():
    data = listing(*(flat(f"http://s.test/{n}") for n in range(201)))
    result = parse(data, PAGE)
    assert (len(result.entries), result.more) == (200, True)
    assert not parse(listing(*data["entries"][:200]), PAGE).more


def test_only_web_addresses_are_accepted():
    bad = ["file:///etc/passwd", "--exec=rm", "dQw4w9WgXcQ", "rtmp://x/y", "", None, 5]
    data = listing(*(flat(url) for url in bad), None, "junk", flat("http://s.test/ok"))
    assert [(e.url, e.number) for e in parse(data, PAGE).entries] == [("http://s.test/ok", 10)]
    with pytest.raises(PlaylistError, match="No videos"):
        parse(listing(flat("file:///etc/passwd")), PAGE)


def test_protected_entries_are_left_out():
    open_one = flat("http://s.test/ok")
    locked = shared(fmt("http://cdn.test/a.mp4", has_drm=True))
    assert len(parse(listing(locked, open_one), PAGE).entries) == 1
    for data in (listing(locked), listing(flat("http://s.test/x", _has_drm=True))):
        with pytest.raises(PlaylistError) as error:
            parse(data, PAGE)
        assert str(error.value) == DRM_MESSAGE


@pytest.mark.parametrize(
    "title",
    ["../../etc/passwd", "a\\..\\b", "\x00\x1b[2J", "-o /tmp/x", "x" * 500, "Mr. Smith", "", None],
)
def test_titles_become_one_safe_name(title):
    [entry] = parse(listing(flat("http://s.test/1", title)), PAGE).entries
    name = file_name(entry, numbered=True)
    assert name.startswith("01 - ") and name.endswith(".mp4")
    assert os.path.basename(name) == name and "\\" not in name and "\x00" not in name
    assert len(name.encode()) <= 255
    folder = folder_name(title or "")
    assert folder and folder not in (".", "..") and os.path.basename(folder) == folder


def test_names_without_a_number():
    [entry] = parse(listing(flat("http://s.test/a.mp3", "Song.mp3")), PAGE).entries
    assert file_name(entry, numbered=False) == "Song.mp3"


def test_a_list_without_a_title_is_named_after_its_address():
    one = listing(flat("http://s.test/1", "Say &quot;hi&quot; &amp; go"), title=None)
    for url, name in [
        ("http://de.site.test/model/some-one/videos", "some-one"),
        ("http://site.test/pornstar/other-one/videos/upload?page=2", "other-one"),
        ("http://site.test/@Some%20One/videos/", "@Some One"),
        ("http://site.test/videos", ""),
    ]:
        assert parse(one, url).title == name
    assert parse(one | {"id": "abc"}, "http://site.test/videos").title == "abc"
    assert parse(one, PAGE).entries[0].title == 'Say "hi" & go'


def test_a_closing_site_name_is_left_off_a_page_title():
    page = "https://www.mytube.test/list"
    assert playlist._without_site("A - B - MyTube: videos", page) == "A - B"
    for title in ("A - B", "MyTube"):
        assert playlist._without_site(title, page) == title


def test_numbers_are_padded_to_the_length_of_the_list():
    data = listing(*(flat(f"http://s.test/{n}") for n in range(1200)))
    result = parse(data, PAGE, limit=5000)
    assert not result.more
    assert file_name(result.entries[0], numbered=True).startswith("0001 - ")


# --- running yt-dlp


@pytest.fixture
def fake(tmp_path, monkeypatch):
    """Stand a Python script in for yt-dlp; returns a function that writes it."""

    def write(body: str):
        script = tmp_path / "yt-dlp.py"
        script.write_text(body, encoding="utf-8")
        monkeypatch.setattr(playlist, "_command", lambda: [sys.executable, str(script)])
        return tmp_path

    return write


async def test_ytdlp_is_run_without_cookies_and_its_output_read(fake):
    data = json.dumps(listing(flat("http://s.test/1")))
    folder = fake(
        "import sys, json, pathlib\n"
        "pathlib.Path(__file__).with_name('args').write_text(json.dumps(sys.argv[1:]))\n"
        f"print({data!r})\n"
    )
    result = await playlist.list_playlist("http://s.test/list")
    assert len(result.entries) == 1
    assert json.loads((folder / "args").read_text()) == [
        "--ignore-config",
        "--no-allow-unplayable-formats",
        "--flat-playlist",
        "-J",
        "--playlist-end",
        "201",
        "--",
        "http://s.test/list",
    ]


async def test_listing_waits_for_deno(fake, monkeypatch):
    fake(f"print({json.dumps(listing(flat('http://s.test/1')))!r})\n")
    asked = []

    async def ensure(*names):
        asked.append(names)

    monkeypatch.setattr(playlist.toolbox, "ensure", ensure)
    await playlist.list_playlist("http://s.test/list")
    assert asked == [("Deno",)]


@pytest.mark.parametrize(
    "line, message",
    [
        ("ERROR: Unsupported URL: http://s.test/", "No playlist or video was found"),
        ("ERROR: [x] Private video. Sign in if you have access", "needs a login"),
        ("ERROR: [x] This video is only available for registered users", "needs a login"),
        ("ERROR: [x] This video is DRM protected", DRM_MESSAGE),
        ("ERROR: [facebook] 1: No video found. Check if this post is accessible", "logged in"),
        ("ERROR: something odd", "something odd"),
        ("ERROR: [x] HTTP Error 429: Too Many Requests", "limiting requests"),
    ],
)
async def test_failures_are_explained(fake, monkeypatch, line, message):
    async def nothing(url, limit):
        return pagelinks.Links()

    monkeypatch.setattr(pagelinks, "read", nothing)
    fake(f"import sys\nprint({line!r}, file=sys.stderr)\nsys.exit(1)\n")
    with pytest.raises(PlaylistError, match=message.replace("(", r"\(").replace(")", r"\)")):
        await playlist.list_playlist(PAGE)


@pytest.mark.parametrize("output", ["", "null", "not json", "[1]"])
async def test_useless_output_is_an_error(fake, output):
    fake(f"print({output!r})\n")
    with pytest.raises(PlaylistError):
        await playlist.list_playlist(PAGE)


async def test_more_can_be_asked_for(fake):
    folder = fake(
        "import sys, json, pathlib\n"
        "pathlib.Path(__file__).with_name('args').write_text(json.dumps(sys.argv[1:]))\n"
        f"print({json.dumps(listing(flat('http://s.test/1')))!r})\n"
    )
    await playlist.list_playlist(PAGE, 1000)
    args = json.loads((folder / "args").read_text())
    assert args[args.index("--playlist-end") + 1] == "1001"


UNSUPPORTED = "import sys\nprint('ERROR: Unsupported URL: x', file=sys.stderr)\nsys.exit(1)\n"


def page(*numbers, following=None):
    cards = "".join(
        f'<a href="/video-{n}/clip-{n}/"><img src="t.jpg"></a>'
        f'<p><a href="/video-{n}/clip-{n}/">Clip &amp; {n}</a></p>'
        for n in numbers
    )
    more = f'<link rel="next" href="{following}">' if following else ""
    return f"<title>My picks - 127.0 Tube</title>{more}{cards}".encode()


@pytest.mark.parametrize("ytdlp", [UNSUPPORTED, f"print({json.dumps(listing())!r})\n"])
async def test_a_page_ytdlp_cannot_list_is_read_for_its_links(
    fake, file_server, monkeypatch, ytdlp
):
    monkeypatch.setattr(pagelinks, "PAUSE", 0)
    file_server.files = {"list/": page(1, 2, following="/list/2/"), "list/2/": page(3)}
    file_server.types = dict.fromkeys(file_server.files, "text/html; charset=utf-8")
    fake(ytdlp)
    result = await playlist.list_playlist(file_server.url("list/"))
    assert (result.title, result.guessed, result.more) == ("My picks - 127.0 Tube", True, False)
    assert [(e.url, e.kind, e.title) for e in result.entries] == [
        (file_server.url(f"video-{n}/clip-{n}/"), "ytdlp", f"Clip & {n}") for n in (1, 2, 3)
    ]
    assert not any("cookie" in headers for _, _, headers in file_server.requests)
    short = await playlist.list_playlist(file_server.url("list/"), 1)
    assert (len(short.entries), short.more) == (1, True)


async def test_ytdlp_missing(monkeypatch):
    monkeypatch.setattr(playlist, "find_tool", lambda name: None)
    with pytest.raises(PlaylistError, match="yt-dlp is not installed"):
        await playlist.list_playlist(PAGE)


@pytest.mark.parametrize("url", ["file:///etc/passwd", "--version", "not a url"])
async def test_only_web_pages_are_listed(url):
    with pytest.raises(PlaylistError, match="http"):
        await playlist.list_playlist(url)


SLOW = (
    "import pathlib, time\n"
    "me = pathlib.Path(__file__)\n"
    "me.with_name('started').touch()\n"
    "time.sleep(2)\n"
    "me.with_name('survived').touch()\n"
)


async def test_a_slow_listing_times_out_and_is_killed(fake):
    folder = fake(SLOW)
    with pytest.raises(PlaylistError, match="too long"):
        await playlist.list_playlist(PAGE, timeout=1)
    await asyncio.sleep(2)
    assert not (folder / "survived").exists()


async def test_cancelling_kills_ytdlp(fake):
    folder = fake(SLOW)
    task = asyncio.create_task(playlist.list_playlist(PAGE))
    await until((folder / "started").exists)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    await asyncio.sleep(2.5)
    assert not (folder / "survived").exists()


async def test_a_facebook_login_redirect_is_explained(fake, monkeypatch):
    from grabbit.core.streams import StreamError

    async def refused(url, headers=None, client=None):
        raise StreamError("Facebook needs you to be logged in: enable browser cookies")

    monkeypatch.setattr(playlist, "resolve", refused)
    fake("print('{}')\n")
    with pytest.raises(PlaylistError, match="logged in"):
        await playlist.list_playlist("https://www.facebook.com/share/v/1")


def test_bundled_ytdlp_is_found_without_path(monkeypatch):
    """yt-dlp is a dependency, so it is found beside the interpreter even when PATH has none."""
    from pathlib import Path

    from grabbit.core import osutil

    monkeypatch.setattr(osutil.shutil, "which", lambda *a, **k: None)
    program = osutil.find_tool("yt-dlp")
    assert program and Path(program).stem == "yt-dlp" and Path(program).is_file()


async def test_fallback_routes_public_files_manifests_and_pages_separately(fake, file_server):
    fake(UNSUPPORTED)
    file_server.files = {
        "list/": b'<a href="/clip.webm?download=1">File</a>'
        b'<a href="/video.m3u8">HLS</a>'
        b'<a href="/video.mpd">DASH</a>'
        b'<video title="Player"><source src="/player.mp4"><source src="/alternate.webm"></video>'
        b'<a href="/watch?v=7"><img src="t.jpg">Page</a>',
    }
    file_server.types = {"list/": "text/html"}
    result = await playlist.list_playlist(file_server.url("list/"))
    assert [(e.kind, e.ext, e.title) for e in result.entries] == [
        ("file", ".webm", "File"),
        ("stream", ".mp4", "HLS"),
        ("stream", ".mp4", "DASH"),
        ("file", ".mp4", "Player"),
        ("ytdlp", ".mp4", "Page"),
    ]
    assert result.entries[0].url.endswith("/clip.webm?download=1")


async def test_unusable_flat_entries_fall_back_to_public_page_links(fake, file_server):
    fake(f"print({json.dumps(listing(flat('a-bare-id')))!r})\n")
    file_server.files = {"list/": b'<a href="/clip.mp4">Clip</a>'}
    file_server.types = {"list/": "text/html"}
    result = await playlist.list_playlist(file_server.url("list/"))
    assert result.guessed and result.entries[0].kind == "file"


@pytest.mark.parametrize("route", ["de/playlists/123/weekly/", "de/creators/studio/videos/"])
async def test_public_fallback_playlist_downloads_through_the_queue(
    fake, file_server, tmp_path, route
):
    fake(UNSUPPORTED)
    payload = b"media payload from the local test server" * 100
    file_server.files = {
        route: b'<title>Weekly clips</title><video title="Demo" src="/demo.webm"></video>',
        "demo.webm": payload,
    }
    file_server.types = {route: "text/html", "demo.webm": "video/webm"}
    settings = Settings(tmp_path / "playlist.ini")
    folder = tmp_path / "downloads"
    result = await playlist.list_playlist(file_server.url(route))
    async with Manager(tmp_path / "jobs.db", interval=0.05) as manager:
        service = AppService(manager, settings)
        job_id = service.add_entry(result.entries[0], result.title, folder, None)
        await asyncio.wait_for(manager.wait_idle(), timeout=10)
        job = manager.get(job_id)
    assert job.status == "done", job.error
    assert job.path.name == "01 - Demo.webm"
    assert job.path.read_bytes() == payload
