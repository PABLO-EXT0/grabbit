"""HLS and DASH end to end: real Manager, real ffmpeg, local server; ffprobe checks outputs."""

import asyncio
import os
import shutil
import sqlite3
import sys
from contextlib import suppress
from pathlib import Path

import pytest

from grabbit.core.api import Manager, link_kind
from grabbit.core.osutil import WINDOWS
from grabbit.core.streams import DRM_MESSAGE, ytdlp
from tests import media
from tests.helpers import drain, until
from tests.test_firefox_cookies import firefox_folder, make


@pytest.fixture(scope="session")
def streams(tmp_path_factory):
    return media.build(tmp_path_factory.mktemp("media"))


@pytest.fixture
def server(make_server, streams):
    return make_server(streams)


@pytest.fixture
async def manager(tmp_path):
    async with Manager(tmp_path / "jobs.db", backoff=0.01, interval=0.05) as manager:
        yield manager


@pytest.fixture
def out(tmp_path):
    return str(tmp_path / "out") + "/"


async def fetch(manager, url, out, **options):
    job_id = manager.add(url, {}, out, **options)
    await drain(manager, 60)
    return manager.get(job_id)


def assert_video(job, *, streams=("audio", "video"), seconds=media.SECONDS):
    assert (job.status, job.error) == ("done", None)
    assert job.path.suffix == ".mp4"
    info = media.probe(job.path)
    assert "mp4" in info["format"]
    assert info["streams"] == sorted(streams)
    assert info["duration"] == pytest.approx(seconds, abs=0.3)
    assert media.decodes(job.path)
    # nothing but the finished file is left
    assert [p.name for p in job.path.parent.iterdir()] == [job.path.name]


def requested(server, suffix):
    return [path for method, path, _ in server.requests if path.endswith(suffix)]


def playlist(*lines):
    return "\n".join(["#EXTM3U", *lines, ""]).encode()


@pytest.mark.parametrize("name", ["plain", "aes", "iv", "fmp4", "ranged"])
async def test_hls(manager, server, out, name):
    job = await fetch(manager, server.url(f"{name}/index.m3u8"), out)
    assert_video(job)
    assert job.kind == "stream"
    assert job.path.name == "index.mp4"
    assert job.size == job.downloaded >= media.SECONDS  # segments, not bytes


async def test_aes_key_is_fetched_once_with_the_headers(manager, server, out):
    manager.add(server.url("aes/index.m3u8"), {"Cookie": "a=1", "Referer": "http://x/"}, out)
    await drain(manager, 60)
    keys = [h for _, path, h in server.requests if path == "/aes/key.bin"]
    assert len(keys) == 1
    assert (keys[0]["cookie"], keys[0]["referer"]) == ("a=1", "http://x/")


async def test_cookies_do_not_follow_segments_to_another_origin(manager, server, make_server, out):
    cdn = make_server(dict(server.files))
    lines = server.files["plain/index.m3u8"].decode().splitlines()
    lines = [cdn.url(f"plain/{x}") if x.endswith(".ts") else x for x in lines]
    server.files["page.m3u8"] = "\n".join(lines).encode()
    manager.add(server.url("page.m3u8"), {"Cookie": "a=1", "User-Agent": "B/1"}, out)
    await drain(manager, 60)
    assert manager.get(1).status == "done"
    assert cdn.requests and all("cookie" not in h for _, _, h in cdn.requests)
    assert all(h["user-agent"] == "B/1" for _, _, h in cdn.requests)


def master(server, *extra):
    server.files["master.m3u8"] = playlist(
        '#EXT-X-MEDIA:TYPE=AUDIO,GROUP-ID="a",NAME="en",DEFAULT=YES,URI="audio/index.m3u8"',
        *extra,
        '#EXT-X-STREAM-INF:BANDWIDTH=900000,RESOLUTION=160x120,AUDIO="a"',
        "video/index.m3u8",
    )
    return server.url("master.m3u8")


async def test_hls_separate_audio(manager, server, out):
    job = await fetch(manager, master(server), out)
    assert_video(job)
    assert job.path.name == "master.mp4"


async def test_hls_separate_audio_keeps_its_offset(manager, server, out, tmp_path):
    late = tmp_path / "late"
    media.hls(late, *media.AUDIO, *media.AAC, "-output_ts_offset", "1")
    server.files |= {f"audio/{p.name}": p.read_bytes() for p in late.iterdir()}
    job = await fetch(manager, master(server), out)
    assert job.status == "done", job.error
    starts = media.probe(job.path)["starts"]
    assert starts["audio"] - starts["video"] == pytest.approx(1, abs=0.15)


@pytest.mark.parametrize(("limit", "height"), [(None, 240), (200, 120), (10, 120)])
async def test_hls_variant_choice(manager, server, out, tmp_path, limit, height):
    big = tmp_path / "big"
    media.hls(big, "-f", "lavfi", "-i", f"testsrc=size=320x240:rate=10:duration={media.SECONDS}",
              *media.H264)  # fmt: skip
    server.files |= {f"big/{p.name}": p.read_bytes() for p in big.iterdir()}
    server.files["two.m3u8"] = playlist(
        "#EXT-X-STREAM-INF:BANDWIDTH=100000,RESOLUTION=160x120",
        "plain/index.m3u8",
        "#EXT-X-STREAM-INF:BANDWIDTH=900000,RESOLUTION=320x240",
        "big/index.m3u8",
    )
    job = await fetch(manager, server.url("two.m3u8"), out, max_height=limit)
    assert job.status == "done", job.error
    assert media.probe(job.path)["height"] == height


async def test_hls_discontinuity(manager, server, out):
    lines = server.files["plain/index.m3u8"].decode().splitlines()
    segments = [x for x in lines if x.endswith(".ts")]
    server.files["plain/twice.m3u8"] = playlist(
        "#EXT-X-TARGETDURATION:2",
        *[line for name in segments for line in ("#EXTINF:1,", name)],
        "#EXT-X-DISCONTINUITY",
        *[line for name in segments for line in ("#EXTINF:1,", name)],
        "#EXT-X-ENDLIST",
    )
    job = await fetch(manager, server.url("plain/twice.m3u8"), out)
    assert_video(job, seconds=2 * media.SECONDS)


@pytest.mark.parametrize("name", ["dash", "dashlist", "dashfile"])
async def test_dash(manager, server, out, name):
    job = await fetch(manager, server.url(f"{name}/manifest.mpd"), out)
    assert_video(job)
    assert job.path.name == "manifest.mp4"


async def test_the_content_decides_the_manifest_type_not_the_name(manager, server, out):
    server.files["dash/play"] = server.files["dash/manifest.mpd"]
    job = await fetch(manager, server.url("dash/play"), out, kind="stream")
    assert_video(job)


async def test_flaky_segments_are_retried(manager, server, out):
    url = server.url("plain/index.m3u8")
    server.errors = 1
    server.drops = 2
    assert_video(await fetch(manager, url, out))


async def test_resume_mid_stream(manager, server, out):
    held = {n: server.files.pop(n) for n in ["plain/index2.ts", "plain/index3.ts"]}
    url = server.url("plain/index.m3u8")
    manager.add(url, {}, out, segments=1)
    await drain(manager)
    job = manager.get(1)
    assert job.status == "failed" and "404" in job.error
    assert (job.downloaded, job.size) == (2, 4)

    server.files |= held
    server.requests.clear()
    manager.resume(1)
    await drain(manager)
    assert_video(manager.get(1))
    assert requested(server, ".ts") == ["/plain/index2.ts", "/plain/index3.ts"]


async def test_pause_resume_and_progress(manager, server, out):
    server.delay = 0.2
    events = manager.subscribe()
    manager.add(server.url("plain/index.m3u8"), {}, out, segments=1)
    await until(lambda: manager.get(1).downloaded >= 1)
    await manager.pause(1)
    job = manager.get(1)
    assert job.status == "paused" and 1 <= job.downloaded < job.size == 4
    server.delay = 0
    manager.resume(1)
    await drain(manager)
    assert_video(manager.get(1))
    seen = [events.get_nowait() for _ in range(events.qsize())]
    assert {e.kind for e in seen} == {"stream"}
    assert any(e.status == "running" and e.size == 4 for e in seen)


async def test_changed_playlist_starts_over(manager, server, out):
    held = server.files.pop("plain/index3.ts")
    manager.add(server.url("plain/index.m3u8"), {}, out, segments=1)
    await drain(manager)
    server.files["plain/index3.ts"] = held
    text = server.files["plain/index.m3u8"]
    server.files["plain/index.m3u8"] = text.replace(b"#EXTINF:1.0", b"#EXTINF:1.1", 1)
    server.requests.clear()
    manager.resume(1)
    await drain(manager)
    assert manager.get(1).status == "done"
    assert len(requested(server, ".ts")) == 4


async def test_cancel_removes_partial_data(manager, server, out, tmp_path):
    server.delay = 0.2
    manager.add(server.url("plain/index.m3u8"), {}, out, segments=1)
    await until(lambda: manager.get(1).downloaded >= 1)
    await manager.cancel(1)
    assert list((tmp_path / "out").iterdir()) == []


async def test_nothing_on_disk_is_overwritten(manager, server, tmp_path):
    folder = tmp_path / "out"
    (folder / "index.mp4.parts").mkdir(parents=True)
    (folder / "index.mp4.parts" / "mine").write_text("keep")
    job = await fetch(manager, server.url("plain/index.m3u8"), f"{folder}/")
    assert job.path.name == "index (1).mp4"
    assert (folder / "index.mp4.parts" / "mine").read_text() == "keep"


@pytest.mark.parametrize(
    ("dest", "name"),
    [("My film.mp4", "My film.mp4"), ("My film", "My film.mp4"), ("v1.2", "v1.2.mp4")],
)
async def test_output_is_always_named_mp4(manager, server, tmp_path, dest, name):
    job = await fetch(manager, server.url("plain/index.m3u8"), tmp_path / "out" / dest)
    assert job.path.name == name and job.status == "done"


DRM_HLS = {
    "sample-aes": '#EXT-X-KEY:METHOD=SAMPLE-AES,URI="key.bin"',
    "sample-aes-ctr": '#EXT-X-KEY:METHOD=SAMPLE-AES-CTR,URI="data:text/plain;base64,AAAA"',
    "fairplay": '#EXT-X-KEY:METHOD=SAMPLE-AES,URI="skd://k",KEYFORMAT="com.apple.streamingkeydelivery"',
    "skd": '#EXT-X-KEY:METHOD=AES-128,URI="skd://k"',
    "keyformat": '#EXT-X-KEY:METHOD=AES-128,URI="key.bin",KEYFORMAT="com.microsoft.playready"',
}


def mpd(protection="", mpd_attributes='type="static"', body=None):
    body = body or (
        '<Representation id="v" bandwidth="1"><BaseURL>video.mp4</BaseURL></Representation>'
    )
    return (
        f'<?xml version="1.0"?><MPD xmlns="urn:mpeg:dash:schema:mpd:2011" {mpd_attributes} '
        'mediaPresentationDuration="PT4S"><Period><AdaptationSet mimeType="video/mp4">'
        f"{protection}{body}</AdaptationSet></Period></MPD>"
    ).encode()


DRM_DASH = {
    "widevine": '<ContentProtection schemeIdUri="urn:uuid:edef8ba9-79d6-4ace-a3c8-27dcd51d21ed"/>',
    "playready": '<ContentProtection schemeIdUri="urn:uuid:9a04f079-9840-4286-ab92-e65be0885f95"/>',
    "cenc": '<ContentProtection schemeIdUri="urn:mpeg:dash:mp4protection:2011" value="cenc"/>',
}


async def assert_refused(manager, server, out, name, message=DRM_MESSAGE):
    job = await fetch(manager, server.url(name), out)
    assert (job.status, job.error) == ("failed", message)
    # nothing but the manifests was ever asked for
    assert all(path.endswith((".m3u8", ".mpd")) for _, path, _ in server.requests)


@pytest.mark.parametrize("tag", DRM_HLS.values(), ids=DRM_HLS)
async def test_hls_drm_is_refused(manager, server, out, tag):
    server.files["drm.m3u8"] = playlist(tag, "#EXTINF:1,", "plain/index0.ts", "#EXT-X-ENDLIST")
    await assert_refused(manager, server, out, "drm.m3u8")


async def test_hls_drm_session_key_in_the_master_is_refused(manager, server, out):
    url = master(server, '#EXT-X-SESSION-KEY:METHOD=SAMPLE-AES,URI="skd://k"')
    await assert_refused(manager, server, out, url.rsplit("/", 1)[1])


@pytest.mark.parametrize("protection", DRM_DASH.values(), ids=DRM_DASH)
async def test_dash_drm_is_refused(manager, server, out, protection):
    server.files["drm.mpd"] = mpd(protection)
    await assert_refused(manager, server, out, "drm.mpd")


async def test_encrypted_init_segment_is_refused_without_manifest_signal(manager, server, out):
    data = bytearray(server.files["fmp4/init.mp4"])
    at = data.index(b"avc1", data.index(b"stsd"))
    data[at : at + 4] = b"encv"
    server.files["fmp4/init.mp4"] = bytes(data)
    job = await fetch(manager, server.url("fmp4/index.m3u8"), out)
    assert (job.status, job.error) == ("failed", DRM_MESSAGE)


@pytest.mark.parametrize(
    ("name", "content", "message"),
    [
        ("live.m3u8", playlist("#EXTINF:1,", "plain/index0.ts"), "Live streams"),
        ("live.mpd", mpd(mpd_attributes='type="dynamic"'), "Live streams"),
        ("page.m3u8", b"<html>log in</html>", "manifest"),
        ("empty.m3u8", playlist("#EXT-X-ENDLIST"), "no segments"),
        ("bad.mpd", b"<MPD><Period></MPD>", "manifest"),
        ("bomb.mpd", b'<!DOCTYPE x [<!ENTITY a "a">]><MPD/>', "manifest"),
        ("odd.m3u8", playlist("#EXTINF:1,", "odd.m3u8", "#EXT-X-ENDLIST"), "format"),
        ("file.m3u8", playlist("#EXTINF:1,", "file:///etc/passwd", "#EXT-X-ENDLIST"), "http"),
    ],
)
async def test_unusable_manifest_fails_clearly(manager, server, out, name, content, message):
    server.files[name] = content
    job = await fetch(manager, server.url(name), out)
    assert job.status == "failed" and message in job.error


async def test_wrong_key_fails(manager, server, out):
    server.files["aes/key.bin"] = bytes(16)
    job = await fetch(manager, server.url("aes/index.m3u8"), out)
    assert job.status == "failed" and "decrypt" in job.error


async def test_missing_ffmpeg_is_said_before_downloading(manager, server, out, monkeypatch):
    real = shutil.which
    monkeypatch.setattr(shutil, "which", lambda n, *a: None if n == "ffmpeg" else real(n, *a))
    job = await fetch(manager, server.url("plain/index.m3u8"), out)
    assert job.status == "failed" and "ffmpeg is not installed" in job.error
    assert requested(server, ".ts") == []


async def test_a_plain_file_is_still_a_file_job(manager, server, out):
    job = await fetch(manager, server.url("plain/index0.ts"), out)
    assert (job.kind, job.status, job.path.name) == ("file", "done", "index0.ts")


@pytest.mark.parametrize("options", [{"kind": "exe"}, {"max_height": -1}])
def test_bad_options_are_rejected(tmp_path, options):
    with pytest.raises(ValueError):
        Manager(tmp_path / "jobs.db").add("http://x/a.m3u8", **options)


# --- the yt-dlp fallback


@pytest.fixture
def page(server):
    server.files["watch.html"] = b'<html><video src="clip.mp4"></video></html>'
    server.files["broken.m3u8"] = b"<html>no</html>"
    server.types |= {"watch.html": "text/html", "clip.mp4": "video/mp4"}
    return server.url("watch.html")


async def test_a_failed_stream_can_be_handed_to_ytdlp(manager, server, out, page):
    headers = {"Cookie": "secret=1", "User-Agent": "Browser/1"}
    manager.add(server.url("broken.m3u8"), headers, out + "Film.mp4", page_url=page)
    await drain(manager, 60)
    assert manager.can_use_ytdlp(manager.get(1))
    server.requests.clear()
    manager.use_ytdlp(1)
    await drain(manager, 60)
    job = manager.get(1)
    assert_video(job)
    assert (job.kind, job.path.name) == ("ytdlp", "Film.mp4")
    assert job.size == job.downloaded > 1000  # bytes again
    assert requested(server, "watch.html")
    assert all(h["user-agent"] == "Browser/1" for _, _, h in server.requests)


@pytest.mark.parametrize("name", ["drm.m3u8", "drm.mpd"])
async def test_ytdlp_is_never_offered_for_drm(manager, server, out, page, name):
    server.files["drm.m3u8"] = playlist(DRM_HLS["sample-aes"], "#EXT-X-ENDLIST")
    server.files["drm.mpd"] = mpd(DRM_DASH["widevine"])
    job = await fetch(manager, server.url(name), out, page_url=page)
    assert not manager.can_use_ytdlp(job)
    with pytest.raises(ValueError):
        manager.use_ytdlp(job.id)
    assert manager.get(job.id).status == "failed"


@pytest.mark.parametrize("page_url", [None, "file:///etc/passwd", "-x"])
async def test_ytdlp_needs_a_web_page(manager, server, out, page, page_url):
    job = await fetch(manager, server.url("broken.m3u8"), out, page_url=page_url)
    assert not manager.can_use_ytdlp(job)


async def test_ytdlp_is_not_offered_when_missing(manager, server, out, page, monkeypatch):
    job = await fetch(manager, server.url("broken.m3u8"), out, page_url=page)
    real = shutil.which
    monkeypatch.setattr(shutil, "which", lambda n, *a: None if n == "yt-dlp" else real(n, *a))
    assert not manager.can_use_ytdlp(job)


async def test_ytdlp_failure_is_reported_and_cancel_cleans_up(manager, server, out, page, tmp_path):
    del server.files["clip.mp4"]
    manager.add(server.url("broken.m3u8"), {}, out, page_url=page)
    await drain(manager, 60)
    manager.use_ytdlp(1)
    await drain(manager, 60)
    job = manager.get(1)
    assert job.status == "failed" and "yt-dlp" in job.error
    await manager.cancel(1)
    assert list((tmp_path / "out").iterdir()) == []


async def test_pausing_stops_ytdlp_and_resume_finishes(manager, server, out, page):
    manager.add(server.url("broken.m3u8"), {}, out, page_url=page)
    await drain(manager, 60)
    server.delay = 8.0  # keeps yt-dlp waiting, for the page and then for the video
    manager.use_ytdlp(1)
    await until(lambda: requested(server, "clip.mp4"))
    async with asyncio.timeout(5):  # stopping must not wait for yt-dlp to finish
        await manager.pause(1)
    assert manager.get(1).status == "paused"
    assert not running_in(manager.get(1).path.parent)
    server.delay = 0.0
    manager.resume(1)
    await drain(manager, 60)
    assert_video(manager.get(1))


async def test_a_page_download_is_named_after_its_title(manager, server, out, page):
    server.files["watch.html"] = (
        b'<html><title>My: Trip/Home</title><video src="clip.mp4"></video></html>'
    )
    manager.add(page, {}, out, kind="ytdlp")
    await drain(manager, 60)
    job = manager.get(1)
    assert_video(job)
    assert job.path.name.startswith("My") and "Home" in job.path.name
    assert sorted(job.path.parent.iterdir()) == [job.path]  # no .part, no working folder


async def test_audio_only_saves_an_m4a(manager, server, out, page):
    manager.add(page, {}, out + "Song", kind="ytdlp", max_height=0)
    await drain(manager, 60)
    job = manager.get(1)
    assert (job.status, job.path.name) == ("done", "Song.m4a"), job.error
    assert media.probe(job.path)["streams"] == ["audio"]
    assert media.decodes(job.path)
    assert sorted(job.path.parent.iterdir()) == [job.path]


def test_audio_only_goes_to_ytdlp_unless_it_is_audio_already(tmp_path):
    manager = Manager(tmp_path / "jobs.db")
    for url in ("http://x/watch", "http://x/film.mp4", "http://x/a.m3u8", "http://x/song.mp3"):
        manager.add(url, max_height=0)
    assert [(j.kind, j.page_url) for j in manager.list()] == [
        ("ytdlp", "http://x/watch"),
        ("ytdlp", "http://x/film.mp4"),
        ("ytdlp", "http://x/a.m3u8"),
        ("file", None),
    ]


@pytest.mark.parametrize(
    ("url", "kind"),
    [
        ("http://x/a.zip?k=1", "file"),
        ("http://x/setup.AppImage", "file"),
        ("http://x/live.mpd", "stream"),
        ("http://x/watch?v=1", "link"),
        ("http://x/page.html", "link"),
        ("http://x/", "link"),
    ],
)
def test_the_kind_of_a_typed_address(url, kind):
    assert link_kind(url) == kind


async def test_a_link_to_a_web_page_goes_to_ytdlp(manager, server, out, page):
    manager.add(page, {}, out, kind="link")
    await drain(manager, 60)
    job = manager.get(1)
    assert_video(job)
    assert (job.kind, job.page_url) == ("ytdlp", page)


async def test_a_link_to_a_file_is_downloaded_as_one(manager, server, out):
    server.files["get"] = bytes(1000)
    manager.add(server.url("get"), {}, out, kind="link")
    await drain(manager)
    job = manager.get(1)
    assert (job.kind, job.status, job.path.read_bytes()) == ("file", "done", bytes(1000))


@pytest.mark.parametrize(("refusals", "status"), [(2, "done"), (99, "failed")])
async def test_expired_links_are_asked_for_again(
    manager, server, out, page, monkeypatch, refusals, status
):
    monkeypatch.setattr(ytdlp, "GONE_WAIT", 0.05)
    server.gone["clip.mp4"] = refusals
    manager.add(page, {}, out, kind="ytdlp")
    await drain(manager, 90)
    job = manager.get(1)
    assert job.status == status, job.error
    if status == "failed":
        assert "410" in job.error
        assert len([p for m, p, _ in server.requests if p == "/watch.html" and m == "GET"]) == 3


def running_in(folder) -> list[int]:
    """Processes whose working directory is inside `folder`."""
    if WINDOWS:  # no /proc, but a folder that is some process's working directory can't move
        busy = []
        for sub in (p for p in folder.iterdir() if p.is_dir()):
            try:
                sub.rename(sub.with_name("moved")).rename(sub)
            except PermissionError:
                busy.append(sub)
        return busy
    found = []
    for process in Path("/proc").glob("[0-9]*"):
        with suppress(OSError):
            if Path(os.readlink(process / "cwd")).is_relative_to(folder):
                found.append(int(process.name))
    return found


async def test_jobs_from_an_older_database_still_work(tmp_path, server):
    path = tmp_path / "old.db"
    with sqlite3.connect(path) as old:
        old.executescript(
            "CREATE TABLE jobs (id INTEGER PRIMARY KEY AUTOINCREMENT, url TEXT NOT NULL,"
            " headers TEXT NOT NULL, dest TEXT NOT NULL, segments INTEGER NOT NULL,"
            " status TEXT NOT NULL DEFAULT 'queued', path TEXT, size INTEGER,"
            " downloaded INTEGER NOT NULL DEFAULT 0, etag TEXT, last_modified TEXT,"
            " error TEXT, created_at TEXT NOT NULL DEFAULT '2026');"
        )
        old.execute(
            "INSERT INTO jobs (url, headers, dest, segments) VALUES (?, '{}', ?, 4)",
            (server.url("clip.mp4"), f"{tmp_path}/"),
        )
    old.close()
    async with Manager(path) as manager:
        await drain(manager)
        job = manager.get(1)
        assert (job.kind, job.status) == ("file", "done")


async def test_ytdlp_uses_a_browser_sign_in_only_when_chosen():
    for off in ("", "../evil"):
        async with ytdlp.cookie_options(off) as options:
            assert options == []
    async with ytdlp.cookie_options("chrome") as options:
        assert options == ["--cookies-from-browser", "chrome"]


async def test_the_ytdlp_download_gets_the_filtered_folder(
    manager, server, out, home, tmp_path, monkeypatch
):
    profile = firefox_folder(home) / "abc.default"
    make(profile / "cookies.sqlite").close()
    seen = tmp_path / "seen"
    script = tmp_path / "yt-dlp"
    script.write_text(
        "import sys, pathlib\n"
        "arg = sys.argv[sys.argv.index('--cookies-from-browser') + 1]\n"
        f"pathlib.Path({str(seen)!r}).write_text(arg)\n"
        "print('ERROR: nope', file=sys.stderr); sys.exit(1)\n"
    )
    run = ytdlp._run  # Windows can't start a script by itself, so Python is put in front of it
    monkeypatch.setattr(ytdlp, "_run", lambda command, *a: run([sys.executable, *command], *a))
    real = shutil.which
    monkeypatch.setattr(
        shutil, "which", lambda n, *a: str(script) if n == "yt-dlp" else real(n, *a)
    )
    manager.cookies_from_browser = "firefox"
    manager.add(
        "http://example.test/watch", {}, out, kind="ytdlp", page_url="http://example.test/watch"
    )
    await drain(manager, 60)
    arg = seen.read_text()
    assert arg.startswith("firefox:")
    assert not Path(arg.partition(":")[2]).exists()  # noqa: ASYNC240


def test_a_bot_check_gets_a_next_step():
    refused = "ERROR: [youtube] x: Sign in to confirm you’re not a bot. Use --cookies"
    assert ytdlp.explain(refused) == ytdlp.SIGN_IN
    assert "restrict" in ytdlp.SIGN_IN
    assert ytdlp.explain("ERROR: gone") == "yt-dlp: ERROR: gone"


def test_the_browser_choice_is_stored_and_checked(manager):
    assert manager.cookies_from_browser == ""
    manager.cookies_from_browser = "firefox"
    assert manager.cookies_from_browser == "firefox"
    with pytest.raises(ValueError):
        manager.cookies_from_browser = "netscape"


def test_title_name_is_safe_and_short():
    from grabbit.core.streams.base import output_name, title_name

    assert title_name("A/B\\C: \x00d\n e").replace(":", "_") == "A_B_C_ _d_ e"
    assert len(title_name("x" * 500)) == 100
    assert "/" not in title_name("../..")
    assert output_name("https://www.facebook.com/reel/1/", "My Reel") == "My Reel.mp4"
    assert output_name("https://site.test/a/clip.mp4", "My Reel") == "clip.mp4"
    assert output_name("https://site.test/", None) == "download.mp4"


async def test_the_page_title_names_a_page_download_when_ytdlp_has_none(manager, out, tmp_path):
    from grabbit.core.streams.ytdlp import _titled

    manager.add("https://site.test/reel/1/", {}, out, kind="ytdlp", title="Our Trip")
    job = manager.get(1)
    note = tmp_path / "title.txt"
    first = tmp_path / "out" / "x.mp4"
    for text in ("NA", ""):
        note.write_text(text)
        assert _titled(manager._db, job, first, note).name == "Our Trip.mp4"
    note.write_text("Real Title")
    assert _titled(manager._db, job, first, note).name == "Real Title.mp4"
    manager.add("https://site.test/reel/2/", {}, out, kind="ytdlp")
    note.write_text("NA")
    assert _titled(manager._db, manager.get(2), first, note) == first
