import gzip
import os
from pathlib import Path

import pytest

from grabbit.core.api import Manager
from grabbit.core.segmenter import split
from tests.helpers import drain, sha256, until

MB = 1024 * 1024


@pytest.fixture
async def manager(tmp_path):
    async with Manager(tmp_path / "jobs.db", backoff=0.01, interval=0.05) as manager:
        yield manager


@pytest.fixture
def out(tmp_path) -> Path:
    path = tmp_path / "out"
    path.mkdir()
    return path


async def fetch(manager, url, dest, **kwargs):
    job_id = manager.add(url, None, dest, **kwargs)
    await drain(manager)
    return manager.get(job_id)


def ranges(server):
    return [h["range"] for m, _, h in server.requests if m == "GET" and "range" in h]


async def test_multi_segment_matches_sha256(manager, file_server, test_files, out):
    file_server.delay = 0.001
    job = await fetch(manager, file_server.url("50mb.bin"), out)
    assert (job.status, job.error) == ("done", None)
    assert job.path == out / "50mb.bin"
    assert job.size == job.downloaded == 50 * 1024 * 1024
    assert sha256(job.path) == sha256(test_files["50mb.bin"])
    expected = {f"bytes={s.start}-{s.stop - 1}" for s in split(50 * 1024 * 1024, 8)}
    assert expected <= set(ranges(file_server))  # finished segments may steal extra ranges
    assert file_server.peak > 1
    assert os.listdir(out) == ["50mb.bin"]


async def test_segment_count_is_configurable(manager, file_server, test_files, out):
    job = await fetch(manager, file_server.url("1mb.bin"), out, segments=3)
    assert sha256(job.path) == sha256(test_files["1mb.bin"])
    # a connection that finishes early takes over part of a slower one: a range more, never less
    first = {f"bytes={s.start}-{s.stop - 1}" for s in split(MB, 3)}
    assert first <= set(ranges(file_server))


@pytest.mark.parametrize("advertise", [False, True])
async def test_no_range_falls_back_to_single_stream(
    manager, file_server, test_files, out, advertise
):
    file_server.ranges = False
    file_server.advertise_ranges = advertise
    job = await fetch(manager, file_server.url("1mb.bin"), out)
    assert job.status == "done", job.error
    assert sha256(job.path) == sha256(test_files["1mb.bin"])
    assert "range" not in file_server.requests[-1][2]


async def test_empty_file(manager, make_server, out):
    server = make_server({"empty": b""})
    job = await fetch(manager, server.url("empty"), out)
    assert job.status == "done", job.error
    assert job.path.read_bytes() == b""


async def test_compressed_response_is_decoded(manager, make_server, out):
    data = b"grabbit " * 100_000
    server = make_server({"z.txt": gzip.compress(data)})
    server.encodings = {"z.txt": "gzip"}
    job = await fetch(manager, server.url("z.txt"), out)
    assert job.status == "done", job.error
    assert job.path.read_bytes() == data
    assert job.size == job.downloaded == len(data)


@pytest.mark.parametrize("ranged", [True, False])
async def test_retries_dropped_connections(manager, file_server, test_files, out, ranged):
    file_server.ranges = ranged
    file_server.drops = 4
    job = await fetch(manager, file_server.url("1mb.bin"), out, segments=4)
    assert job.status == "done", job.error
    assert sha256(job.path) == sha256(test_files["1mb.bin"])
    assert file_server.drops == 0


async def test_retries_server_errors(manager, file_server, test_files, out):
    file_server.errors = 3
    job = await fetch(manager, file_server.url("1mb.bin"), out, segments=2)
    assert job.status == "done", job.error
    assert sha256(job.path) == sha256(test_files["1mb.bin"])


async def test_permanent_error_is_not_retried(manager, file_server, out):
    job = await fetch(manager, file_server.url("nope"), out)
    assert job.status == "failed"
    assert "404" in job.error
    assert len(file_server.requests) <= 2  # HEAD plus the GET fallback
    assert os.listdir(out) == []


async def test_gives_up_then_resumes(tmp_path, file_server, test_files, out):
    file_server.errors = 10**6
    file_server.error_status = 500  # a 503 would mean the site is rate-limiting: wait, not fail
    async with Manager(tmp_path / "jobs.db", retries=2, backoff=0.01) as manager:
        job = await fetch(manager, file_server.url("1mb.bin"), out, segments=2)
        assert job.status == "failed"
        assert "500" in job.error
        file_server.errors = 0
        manager.resume(job.id)
        await drain(manager)
        job = manager.get(job.id)
    assert (job.status, job.error) == ("done", None)
    assert sha256(job.path) == sha256(test_files["1mb.bin"])


async def test_headers_are_sent_on_every_request(manager, file_server, out):
    headers = {"Referer": "http://page/", "User-Agent": "UA/1", "Cookie": "s=1"}
    # Headers the engine owns are dropped, whatever the browser captured.
    job_id = manager.add(
        file_server.url("1mb.bin"), {**headers, "range": "bytes=5-", "Host": "evil"}, out
    )
    await drain(manager)
    assert manager.get(job_id).status == "done"
    assert len(file_server.requests) > 1
    for _, _, sent in file_server.requests:
        assert (sent["referer"], sent["user-agent"], sent["cookie"]) == tuple(headers.values())
        assert sent["host"].startswith("127.0.0.1")
        assert sent.get("range") != "bytes=5-"


@pytest.mark.parametrize(
    ("url", "headers"),
    [
        ("file:///etc/passwd", None),
        ("not a url", None),
        ("http://x/", {"X": "a\r\nInjected: 1"}),
        ("http://x/", {"bad name": "a"}),
    ],
)
def test_add_rejects_bad_input(tmp_path, url, headers):
    manager = Manager(tmp_path / "jobs.db")
    with pytest.raises(ValueError):
        manager.add(url, headers, tmp_path)
    assert manager.list() == []


@pytest.mark.skipif(os.name != "posix", reason="Windows has no file modes")
def test_database_is_private(tmp_path):
    Manager(tmp_path / "data" / "jobs.db").add("http://x/", {"Cookie": "s=1"}, tmp_path)
    assert (tmp_path / "data" / "jobs.db").stat().st_mode & 0o077 == 0


async def start_and_pause(manager, server, out):
    server.delay = 0.02
    job_id = manager.add(server.url("50mb.bin"), None, out, segments=4)
    await until(lambda: manager.get(job_id).downloaded > 2 * 1024 * 1024)
    await manager.pause(job_id)
    job = manager.get(job_id)
    assert job.status == "paused"
    assert 0 < job.downloaded < job.size
    assert (out / "50mb.bin.part").exists()
    server.delay = 0
    server.requests.clear()
    return job


async def test_pause_resume_continues_from_offsets(manager, file_server, test_files, out):
    job = await start_and_pause(manager, file_server, out)
    manager.resume(job.id)
    await drain(manager)
    assert manager.get(job.id).status == "done"
    assert sha256(job.path) == sha256(test_files["50mb.bin"])
    sizes = [int(b) - int(a) + 1 for a, b in (r[6:].split("-") for r in ranges(file_server))]
    assert sum(sizes) == job.size - job.downloaded


@pytest.mark.parametrize("change", ["etag", "last_modified"])
async def test_resume_restarts_when_source_changed(manager, file_server, out, change):
    job = await start_and_pause(manager, file_server, out)
    new = os.urandom(job.size)
    file_server.files["50mb.bin"] = new
    setattr(file_server, change, '"v2"')
    manager.resume(job.id)
    await drain(manager)
    assert manager.get(job.id).status == "done"
    assert sha256(job.path) == sha256(new)


async def test_resume_restarts_when_part_file_is_gone(manager, file_server, test_files, out):
    job = await start_and_pause(manager, file_server, out)
    (out / "50mb.bin.part").unlink()
    manager.resume(job.id)
    await drain(manager)
    assert sha256(job.path) == sha256(test_files["50mb.bin"])


async def test_source_changing_mid_download_restarts(manager, file_server, out):
    file_server.delay = 0.02
    file_server.drops = 4  # each first request is cut halfway, forcing one with If-Range
    job_id = manager.add(file_server.url("50mb.bin"), None, out, segments=4)
    await until(lambda: manager.get(job_id).downloaded > 1024 * 1024)
    new = os.urandom(50 * 1024 * 1024)
    file_server.files["50mb.bin"] = new
    file_server.etag = '"v2"'
    file_server.delay = 0
    await drain(manager)
    job = manager.get(job_id)
    assert job.status == "done", job.error
    assert sha256(job.path) == sha256(new)
    assert '"v2"' in [h.get("if-range") for _, _, h in file_server.requests]


async def test_never_overwrites_existing_files(manager, file_server, test_files, out):
    (out / "1mb.bin").write_bytes(b"mine")
    (out / "1mb (1).bin.part").write_bytes(b"also mine")
    first = manager.add(file_server.url("1mb.bin"), None, out)
    second = manager.add(file_server.url("1mb.bin"), None, out / "1mb.bin")
    await drain(manager)
    paths = {manager.get(first).path, manager.get(second).path}
    assert paths == {out / "1mb (2).bin", out / "1mb (3).bin"}
    assert (out / "1mb.bin").read_bytes() == b"mine"
    assert (out / "1mb (1).bin.part").read_bytes() == b"also mine"
    assert all(sha256(p) == sha256(test_files["1mb.bin"]) for p in paths)


async def test_explicit_file_name_and_new_directory(manager, file_server, out):
    job = await fetch(manager, file_server.url("1mb.bin"), out / "sub" / "video.mp4")
    assert job.path == out / "sub" / "video.mp4"
    other = await fetch(manager, file_server.url("1mb.bin"), f"{out}/newdir/")
    assert other.path == out / "newdir" / "1mb.bin"


async def test_disk_error_fails_the_job(manager, file_server, out):
    (out / "file").write_bytes(b"")
    job = await fetch(manager, file_server.url("1mb.bin"), out / "file" / "x")
    assert job.status == "failed"
    assert job.error


async def test_expired_link_explains_what_to_do(manager, file_server, out):
    job = await fetch(manager, file_server.url("gone.bin"), out)
    assert job.error.startswith("HTTP 404 Not Found") and "expired" in job.error
