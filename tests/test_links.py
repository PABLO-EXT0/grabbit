"""Jobs that wait for the browser to send their file's link."""

import asyncio

import pytest

from grabbit.core import queue
from grabbit.core.api import Manager
from grabbit.core.probe import FetchError
from grabbit.core.streams.base import StreamError
from tests.helpers import until


@pytest.fixture
async def manager(tmp_path):
    async with Manager(tmp_path / "jobs.db", backoff=0.01, interval=0.05, retries=1) as manager:
        yield manager


PAGE = "https://site.test/videos/a/"


def waiting(manager, tmp_path, slug="a"):
    return manager.add(
        f"https://site.test/videos/{slug}/",
        None,
        tmp_path,
        segments=1,
        page_url=f"https://site.test/videos/{slug}/",
        dedupe=True,
        needs_link=True,
    )


async def test_a_job_without_a_link_never_starts(manager, tmp_path):
    job = waiting(manager, tmp_path)

    await asyncio.sleep(0.6)
    assert manager.get(job).status == "queued"
    assert manager.get(job).link_state == "need"


async def test_the_link_starts_the_job_and_it_finishes(manager, file_server, tmp_path):
    job = waiting(manager, tmp_path)
    assert [j.id for j in manager.links_wanted()] == [job]
    manager.attach_link(job, file_server.url("1mb.bin"))
    await until(lambda: manager.get(job).status == "done")
    assert manager.already_have(PAGE)


async def test_an_expired_link_goes_back_to_waiting_three_times_then_fails(
    manager, make_server, tmp_path
):
    server = make_server({})  # every file is a 404: a link that stopped working
    job = waiting(manager, tmp_path)
    for tries in (1, 2, 3):  # back to waiting three times
        manager.links_wanted()
        manager.attach_link(job, server.url("gone.mp4"))
        await until(lambda n=tries: manager.get(job).link_tries == n)
        await until(lambda: manager.get(job).link_state == "need")
        assert manager.get(job).status == "queued"
    manager.links_wanted()
    manager.attach_link(job, server.url("gone.mp4"))  # the fourth failure is final
    await until(lambda: manager.get(job).status == "failed")


async def test_an_unanswered_ask_is_made_again_after_a_while(manager, tmp_path, monkeypatch):
    job = waiting(manager, tmp_path)
    assert [j.id for j in manager.links_wanted()] == [job]
    monkeypatch.setattr(queue, "LINK_ASK_TIMEOUT", -1)
    assert [j.id for j in manager.links_wanted()] == [job]
    assert manager.get(job).link_state == "asked"


async def test_a_normal_job_is_untouched(manager, file_server, tmp_path):
    job = manager.add(file_server.url("1mb.bin"), None, tmp_path, segments=1)
    assert manager.links_wanted() == []
    await until(lambda: manager.get(job).status == "done")


def sniffed(manager, tmp_path, url, page=PAGE):
    return manager.add(url, None, tmp_path, segments=1, page_url=page)


async def test_a_sniffed_file_with_a_page_asks_for_a_fresh_link_when_it_expires(
    manager, make_server, file_server, tmp_path
):
    dead = make_server({})  # 404: the old link stopped working
    job = sniffed(manager, tmp_path, dead.url("old.mp4"))
    await until(lambda: manager.get(job).link_state == "need")
    assert manager.get(job).link_tries == 1
    assert [j.id for j in manager.links_wanted()] == [job]
    manager.attach_link(job, file_server.url("1mb.bin"))
    await until(lambda: manager.get(job).status == "done")


async def test_a_sniffed_file_gives_up_after_the_cap_with_a_clear_message(
    manager, make_server, tmp_path
):
    dead = make_server({})
    job = sniffed(manager, tmp_path, dead.url("old.mp4"))
    for tries in range(1, queue.LINK_TRIES + 1):
        await until(lambda n=tries: manager.get(job).link_tries == n)
        await until(lambda: manager.get(job).link_state == "need")
        manager.links_wanted()
        manager.attach_link(job, dead.url("old.mp4"))
    await until(lambda: manager.get(job).status == "failed")
    assert "isn't there" in manager.get(job).error
    assert manager.get(job).link_tries == queue.LINK_TRIES


async def test_a_file_without_a_page_is_not_asked_again(manager, make_server, tmp_path):
    dead = make_server({})
    job = manager.add(dead.url("old.mp4"), None, tmp_path, segments=1)
    await until(lambda: manager.get(job).status == "failed")
    assert manager.get(job).link_tries == 0


def running_job(manager, tmp_path, kind):
    job = manager.add("https://x.test/a.m3u8", None, tmp_path, kind=kind, page_url=PAGE)
    manager._db.update(job, status="running")
    return manager._db.get(job)


async def test_a_stream_tool_error_naming_a_status_counts_as_expiry(manager, tmp_path):
    job = running_job(manager, tmp_path, "stream")
    assert manager._queue._link_expired(job, StreamError("ERROR: HTTP Error 403: Forbidden"))
    assert manager.get(job.id).link_state == "need"


async def test_a_bot_check_is_not_taken_for_an_expired_link(manager, tmp_path):
    job = running_job(manager, tmp_path, "stream")
    challenge = FetchError("HTTP 403", 403, 30, True)
    assert queue.rate_limit_of(challenge)[0]  # counted as the site being busy...
    assert not manager._queue._requeue_limited(job, StreamError("unrelated"))
    assert manager._queue._requeue_limited(job, challenge)  # ...waited out, never re-asked
    assert manager.get(job.id).link_tries == 0


async def test_a_challenge_past_the_cap_fails_without_asking_again(manager, tmp_path):
    job = running_job(manager, tmp_path, "stream")
    challenge = FetchError("HTTP 403", 403, 30, True)
    manager._queue._limited[job.id] = queue.LIMIT_CAP
    assert not manager._queue._requeue_limited(job, challenge)
    assert not manager._queue._link_expired(job, challenge)
    assert manager.get(job.id).link_tries == 0
    assert manager.get(job.id).link_state != "need"


async def test_a_ytdlp_sign_in_check_is_never_asked_again(manager, tmp_path):
    job = running_job(manager, tmp_path, "stream")
    error = StreamError("ERROR: HTTP Error 403: Sign in to confirm you're not a bot")
    assert not manager._queue._link_expired(job, error)
    assert manager.get(job.id).link_tries == 0
