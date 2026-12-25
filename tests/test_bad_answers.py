"""A web page, a short answer or a new address must never cost downloaded data or pass as done."""

import asyncio
import os
import threading
import time

import httpx
import pytest

from grabbit.core.api import Manager
from grabbit.core.db import Database
from grabbit.core.probe import probe
from grabbit.core.ratelimit import TokenBucket
from grabbit.core.streams import download as stream_download
from tests import media
from tests.conftest import _Handler
from tests.helpers import drain, until

LOGIN = b"<!DOCTYPE html><html>Please log in</html>"


@pytest.fixture(scope="module")
def streams(tmp_path_factory):
    return media.build(tmp_path_factory.mktemp("media"))


@pytest.fixture
def server(make_server, streams):
    return make_server(streams)


@pytest.fixture
async def manager(tmp_path):
    async with Manager(tmp_path / "jobs.db", backoff=0.01, interval=0.05, site_gap=0) as manager:
        yield manager


@pytest.fixture
def out(tmp_path):
    return str(tmp_path / "out") + "/"


async def fetch(manager, url, out, **options):
    job_id = manager.add(url, {}, out, **options)
    if "page_url" in options:  # it goes back to waiting for the browser, so never drains
        await until(lambda: manager.get(job_id).link_state == "need")
    else:
        await drain(manager, 60)
    return manager.get(job_id)


async def again(manager, job):
    manager.resume(job.id)
    await drain(manager, 60)
    return manager.get(job.id)


def web_page(server, name):
    server.files[name] = LOGIN
    server.types[name] = "text/html"


def count(server, path):
    return sum(1 for method, p, _ in server.requests if method == "GET" and p == f"/{path}")


# --- D1, D2: files


@pytest.mark.parametrize("head", [True, False])
async def test_a_web_page_is_not_a_video(manager, server, out, head):
    web_page(server, "login")
    server.redirects["v.mp4"] = "/login"
    server.head = head
    job = await fetch(manager, server.url("v.mp4"), out, dedupe=True, page_url=server.url("w"))
    # the browser is asked for a new link, as for any expired one
    assert (job.status, job.link_state, job.link_tries) == ("queued", "need", 1)
    assert not job.path


async def test_a_web_page_reads_as_an_expired_link(manager, server, out):
    web_page(server, "v.mp4")
    job = await fetch(manager, server.url("v.mp4"), out)
    assert job.status == "failed" and "web page" in job.error and "Link expired" in job.error


async def test_a_web_page_can_still_be_downloaded(manager, server, out):
    web_page(server, "about.html")
    job = await fetch(manager, server.url("about.html"), out)
    assert job.status == "done" and job.path.read_bytes() == LOGIN


@pytest.mark.parametrize("answer", ["page", "page without ranges", "no ranges"])
async def test_a_bad_answer_on_resume_keeps_the_partial_file(manager, server, out, answer):
    # Big enough that the pause lands long before the end, even on a slow runner.
    data = os.urandom(8 << 20)
    server.files["v.mp4"] = data
    server.delay = 0.1
    job_id = manager.add(server.url("v.mp4"), {}, out)
    await until(lambda: manager.get(job_id).path and manager._db.segments(job_id))
    await until(lambda: sum(s.done for s in manager._db.segments(job_id)) > 100_000)
    await manager.pause(job_id)
    assert manager.get(job_id).status == "paused"  # the case needs a partial file
    part = manager.get(job_id).path.with_name("v.mp4.part")
    kept = part.read_bytes()
    done = sum(s.done for s in manager._db.segments(job_id))
    server.delay = 0.0
    if answer.startswith("page"):
        web_page(server, "v.mp4")
    if answer != "page":
        server.ranges = False
    job = await again(manager, manager.get(job_id))
    assert job.status == "failed"
    assert part.read_bytes() == kept
    assert sum(s.done for s in manager._db.segments(job_id)) == done

    server.files["v.mp4"], server.types, server.ranges = data, {}, True
    before = len(server.requests)
    job = await again(manager, job)
    assert job.status == "done" and job.path.read_bytes() == data
    fetched = [h.get("range") for m, _, h in server.requests[before:] if m == "GET"]
    assert "bytes=0-65535" not in fetched and fetched  # continued, not restarted


# --- D24


@pytest.mark.parametrize(
    ("mime", "name"),
    [("video/mp4", "watch.mp4"), ("image/png", "watch.png"), ("application/x-thing", "watch")],
)
async def test_a_name_without_extension_gets_one_from_the_type(server, mime, name):
    server.files["watch"] = b"x" * 10
    server.types["watch"] = mime
    async with httpx.AsyncClient() as client:
        assert (await probe(client, server.url("watch"), {})).filename == name


# --- D3: stream segments


async def test_a_bad_segment_is_not_done(manager, server, out):
    good = server.files["plain/index1.ts"]
    web_page(server, "plain/index1.ts")
    job = await fetch(manager, server.url("plain/index.m3u8"), out)
    assert job.status == "failed" and "web page" in job.error
    server.files["plain/index1.ts"], server.types = good, {}
    job = await again(manager, job)
    assert job.status == "done" and media.decodes(job.path)


async def test_garbage_in_the_first_segment_is_not_cached(manager, server, out):
    good = server.files["plain/index0.ts"]
    server.files["plain/index0.ts"] = b"Gateway error, try later"
    job = await fetch(manager, server.url("plain/index.m3u8"), out)
    assert job.status == "failed" and "format" in job.error
    server.files["plain/index0.ts"] = good
    assert (await again(manager, job)).status == "done"


async def test_a_bad_part_saved_earlier_is_fetched_again(manager, server, out):
    good = server.files["plain/index2.ts"]
    del server.files["plain/index2.ts"]
    job = await fetch(manager, server.url("plain/index.m3u8"), out)
    (job.path.with_name(job.path.name + ".parts") / "0-0-0").write_bytes(LOGIN)
    server.files["plain/index2.ts"] = good
    assert (await again(manager, job)).status == "done"
    assert count(server, "plain/index0.ts") == 2


async def test_a_video_shorter_than_the_playlist_is_not_done(manager, server, out):
    text = server.files["plain/index.m3u8"].decode()
    server.files["long.m3u8"] = (
        text.replace("#EXTINF:1.0", "#EXTINF:9.0").replace("index", "plain/index").encode()
    )
    job = await fetch(manager, server.url("long.m3u8"), out)
    assert job.status == "failed" and "incomplete" in job.error


# --- D27: a refreshed link with a new token in the path


def tokens(server, token):
    for i in range(4):
        server.files[f"{token}/index{i}.ts"] = server.files[f"plain/index{i}.ts"]
    text = server.files["plain/index.m3u8"].decode()
    server.files["t.m3u8"] = text.replace("index", f"{token}/index").encode()


@pytest.mark.parametrize("same", [True, False])
async def test_parts_survive_a_new_token_only_if_the_data_matches(manager, server, out, same):
    tokens(server, "aaa")
    del server.files["aaa/index3.ts"]
    job = await fetch(manager, server.url("t.m3u8"), out, segments=1)
    assert job.status == "failed"
    tokens(server, "bbb")
    if not same:
        server.files["bbb/index0.ts"] += bytes([0x47]) + bytes(187)
    assert (await again(manager, job)).status == "done"
    # index1 is only asked for again when the first part turned out to differ
    assert count(server, "bbb/index1.ts") == (0 if same else 1)


# --- D16: a DASH track that is one file


class RangeFails(_Handler):
    def _serve(self, body):
        wanted = self.headers.get("Range", "")
        start = int(wanted[6:].split("-")[0] or 0) if wanted else 0
        if body and self.server.fail_from and start >= self.server.fail_from:
            self._empty(404, {})
            return
        super()._serve(body)


async def test_single_file_dash_resumes(manager, server, out, monkeypatch):
    monkeypatch.setattr(stream_download, "CHUNK", 4096)
    server.RequestHandlerClass = RangeFails
    server.fail_from = 8192
    job = await fetch(manager, server.url("dashfile/manifest.mpd"), out)
    assert job.status == "failed"
    assert job.size > 4 and job.downloaded >= 2  # progress counts ranges, not files
    server.fail_from = 0
    server.requests.clear()
    job = await again(manager, job)
    assert job.status == "done" and media.decodes(job.path)
    ranges = [h.get("range") for m, p, h in server.requests if m == "GET" and p.endswith(".mp4")]
    assert "bytes=0-4095" not in ranges
    assert job.size == job.downloaded


async def test_single_file_dash_keeps_its_parts_without_ranges(manager, server, out, monkeypatch):
    monkeypatch.setattr(stream_download, "CHUNK", 4096)
    server.RequestHandlerClass = RangeFails
    server.fail_from = 8192
    job = await fetch(manager, server.url("dashfile/manifest.mpd"), out)
    work = job.path.with_name(job.path.name + ".parts")
    parts = sorted(p.name for p in work.iterdir())
    server.fail_from, server.ranges = 0, False
    job = await again(manager, job)
    assert job.status == "failed"
    assert sorted(p.name for p in work.iterdir()) == parts


async def test_a_failed_stream_has_nothing_still_writing(manager, server, out, monkeypatch):
    """A part being saved in a thread when another fails is waited for, not left behind."""
    sealing, started, finished = threading.Event(), [], []
    real = stream_download._Stream._seal

    def slow(self, part, temporary, file):
        started.append(file.name)
        if part.byterange[0]:  # not the track's first part
            sealing.set()
            time.sleep(0.5)  # a slow disk
        real(self, part, temporary, file)
        finished.append(file.name)

    class FailsMeanwhile(RangeFails):
        def _serve(self, body):
            wanted = self.headers.get("Range", "")
            if body and wanted and int(wanted[6:].split("-")[0]) >= 8192:
                sealing.wait(10)
            super()._serve(body)

    monkeypatch.setattr(stream_download._Stream, "_seal", slow)
    server.RequestHandlerClass = FailsMeanwhile
    server.fail_from = 8192
    job = await fetch(manager, server.url("dashfile/manifest.mpd"), out)
    assert job.status == "failed" and sealing.is_set()
    assert sorted(finished) == sorted(started)


# --- speed limits


async def test_streams_obey_the_buckets(server, tmp_path):
    waited = []

    async def sleep(seconds):
        waited.append(seconds)
        await asyncio.sleep(0)

    db = Database(tmp_path / "jobs.db")
    job = db.get(db.add(server.url("plain/index.m3u8"), {}, str(tmp_path) + "/", 4, kind="stream"))
    async with httpx.AsyncClient() as client:
        await stream_download.download_stream(
            db,
            job,
            client,
            retries=1,
            backoff=0.01,
            interval=1,
            report=lambda *a: None,
            limiters=(TokenBucket(1000, clock=lambda: 0.0, sleep=sleep),),
        )
    total = sum(len(v) for k, v in server.files.items() if k.startswith("plain/") and ".ts" in k)
    assert max(waited) == pytest.approx((total - 250) / 1000)
