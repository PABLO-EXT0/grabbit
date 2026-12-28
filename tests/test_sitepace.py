"""The learned pace, stand-in clips and long refusals, against a local server."""

import asyncio
import json

import pytest

from grabbit.core import queue, sitepace
from grabbit.core.api import Manager
from grabbit.core.sitepace import SitePaces
from tests.helpers import until


@pytest.fixture
async def manager(tmp_path):
    async with Manager(tmp_path / "jobs.db", backoff=0.01, interval=0.05, retries=1) as manager:
        yield manager


class Settings(dict):
    def setting(self, key, default):
        return self.get(key, default)

    def set_setting(self, key, value):
        self[key] = value


def paces(db=None):
    made = SitePaces(Settings() if db is None else db)
    made.time = 1_000_000.0
    made.clock = lambda: made.time
    return made


def test_a_site_that_never_refuses_is_not_spaced():
    p = paces()
    for _ in range(100):
        p.good("a.test")
    assert p.gap("a.test") == 0


def test_refusals_slow_down_once_each_and_good_runs_speed_up_again():
    p = paces()
    assert p.refused("a.test") == sitepace.FIRST_GAP
    assert p.refused("a.test") is None  # the same refusal, still going
    p.good("a.test")
    assert p.refused("a.test") == sitepace.FIRST_GAP * sitepace.SLOWER
    for _ in range(sitepace.GOOD_RUN):
        p.good("a.test")
    assert p.gap("a.test") == pytest.approx(7.5 * sitepace.FASTER)
    for _ in range(sitepace.GOOD_RUN * 10):
        p.good("a.test")
    assert p.gap("a.test") == 0


def test_the_gap_stays_under_the_pace_that_was_refused_and_is_capped():
    p = paces()
    for _ in range(10):
        p.good("a.test")
        p.time += 16
    assert p.refused("a.test") == 20
    for _ in range(9):
        p.good("a.test")
        p.refused("a.test")
    assert p.gap("a.test") == sitepace.MAX_GAP


def test_the_gap_is_remembered_and_fades_with_quiet_time():
    db = Settings()
    paces(db).refused("a.test")
    again = paces(db)
    assert again.gap("a.test") == sitepace.FIRST_GAP
    again.time += sitepace.QUIET
    assert again.gap("a.test") == 0


def test_a_damaged_memory_is_ignored():
    assert paces(Settings({sitepace.SETTING: "[1"})).gap("a.test") == 0
    assert paces(Settings({sitepace.SETTING: json.dumps([1])})).gap("a.test") == 0


async def test_downloads_and_link_asks_keep_the_gap(manager):
    q = manager._queue
    q.paces.refused("a.test")
    now = asyncio.get_running_loop().time()
    q._site_last["a.test"] = now
    assert not q._site_ready("a.test", now + 4)
    assert q._site_ready("a.test", now + 6)
    assert q._site_ready("b.test", now)
    assert 4 < q.pace_wait("a.test") <= 5


def page_job(manager, server, tmp_path, name="v.mp4"):
    return manager.add(server.url(name), None, tmp_path, segments=1, page_url=server.url("page/"))


async def test_a_placeholder_clip_is_not_kept(manager, make_server, tmp_path):
    server = make_server({"v.mp4": b"x" * queue.STAND_IN_SIZE})
    job = page_job(manager, server, tmp_path)
    await until(lambda: manager.get(job).link_state == "need")
    got = manager.get(job)
    assert (got.status, got.size, got.downloaded) == ("queued", None, 0)
    assert manager.rate_limit_wait(got) > 0
    assert not list(tmp_path.glob("*.mp4*"))


async def test_other_small_videos_and_direct_files_are_kept(manager, make_server, tmp_path):
    server = make_server(
        {"small.mp4": b"x" * (queue.STAND_IN_SIZE + 1), "direct.mp4": b"y" * queue.STAND_IN_SIZE}
    )
    small = page_job(manager, server, tmp_path, "small.mp4")
    direct = manager.add(server.url("direct.mp4"), None, tmp_path, segments=1)
    await until(lambda: manager.get(small).status == manager.get(direct).status == "done")


def linked(manager, tmp_path, slug):
    page = f"https://site.test/v/{slug}/"
    return manager.add(
        page, None, tmp_path, segments=1, page_url=page, dedupe=True, needs_link=True
    )


async def test_a_site_refusing_everything_does_not_use_up_a_videos_tries(manager, tmp_path):
    q = manager._queue
    q.paces.good("site.test")  # it was working
    job = linked(manager, tmp_path, "a")
    refused = queue.FetchError("HTTP 403 Forbidden", 403)
    q.hold(True)
    for _ in range(10):
        q.db.update(job, status="running", link_state="have")
        assert q._record_failure(q.db.get(job), refused)
    got = manager.get(job)
    assert got.status == "queued" and got.link_tries == 1
    assert q.paces.gap("site.test") == sitepace.FIRST_GAP
    # Learned conservative pacing is separate from an explicit HTTP rate limit.
    assert q.cooldown_left("site.test") == 0


async def test_a_dead_link_on_a_site_that_never_worked_still_fails(manager, tmp_path):
    q = manager._queue
    job = linked(manager, tmp_path, "a")
    refused = queue.FetchError("HTTP 403 Forbidden", 403)
    q.hold(True)
    for _ in range(queue.LINK_TRIES):
        q.db.update(job, status="running", link_state="have")
        assert q._record_failure(q.db.get(job), refused)
    q.db.update(job, status="running", link_state="have")
    assert not q._record_failure(q.db.get(job), refused)
    assert manager.get(job).status == "failed"
