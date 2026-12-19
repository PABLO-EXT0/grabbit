"""Jobs that wait for the browser to send their file's link."""

import asyncio

import pytest

from grabbit.core import queue
from grabbit.core.api import Manager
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
