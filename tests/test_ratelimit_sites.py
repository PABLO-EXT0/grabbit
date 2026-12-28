"""A site that rate-limits is left alone for a while, then asked again; nothing is dropped."""

import asyncio
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from grabbit.core import queue
from grabbit.core.api import Manager
from grabbit.core.queue import rate_limit_of, site_of
from tests.helpers import until


class _Limiter(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, status=429, retry_after="7"):
        class H(BaseHTTPRequestHandler):
            def do_GET(h):
                self.hits += 1
                h.send_response(self.status)
                if self.retry_after:
                    h.send_header("Retry-After", self.retry_after)
                h.send_header("Content-Length", "0")
                h.end_headers()

            do_HEAD = do_GET

            def log_message(h, *a):
                pass

        super().__init__(("127.0.0.1", 0), H)
        self.status, self.retry_after, self.hits = status, retry_after, 0
        threading.Thread(target=self.serve_forever, daemon=True).start()

    def url(self, path="v.mp4", host="127.0.0.1"):
        return f"http://{host}:{self.server_address[1]}/{path}"


@pytest.fixture
def limiter():
    server = _Limiter()
    yield server
    server.shutdown()
    server.server_close()


@pytest.fixture
async def manager(tmp_path):
    async with Manager(tmp_path / "jobs.db", backoff=0.01, interval=0.05, retries=1) as manager:
        yield manager


def test_retry_after_is_read_from_the_error():
    from grabbit.core.probe import FetchError, parse_retry_after

    assert parse_retry_after("12") == 12
    assert parse_retry_after("garbage") is None
    assert rate_limit_of(FetchError("x", 429, 9.0)) == (True, 9.0)
    assert rate_limit_of(FetchError("x", 503)) == (True, None)
    assert rate_limit_of(FetchError("x", 403)) == (False, None)  # a plain 403 is a dead link
    assert rate_limit_of(FetchError("x", 403, challenge=True))[0] is True
    assert rate_limit_of(FetchError("x", 404)) == (False, None)


async def test_a_429_requeues_the_job_with_a_cooldown_not_a_failure(manager, limiter, tmp_path):
    job = manager.add(limiter.url(), None, tmp_path, segments=1)
    await until(lambda: limiter.hits > 0)
    await until(lambda: manager.get(job).status == "queued")
    assert manager.get(job).error is None
    wait = manager.rate_limit_wait(manager.get(job))
    assert 5 < wait <= 7  # Retry-After: 7
    hits = limiter.hits
    await asyncio.sleep(0.8)
    assert limiter.hits == hits  # not started again during the cooldown
    assert manager.get(job).status == "queued"


async def test_other_sites_keep_going(manager, limiter, file_server, tmp_path):
    slow = manager.add(limiter.url(), None, tmp_path, segments=1)
    await until(lambda: manager.get(slow).status == "queued" and limiter.hits > 0)
    other = manager.add(
        file_server.url("1mb.bin").replace("127.0.0.1", "localhost"), None, tmp_path, segments=1
    )
    await until(lambda: manager.get(other).status == "done")
    assert manager.get(slow).status == "queued"


async def test_cooldown_doubles_and_resets_after_a_success(manager):
    q = manager._queue
    assert q.site_limited("a.test") == 30
    assert q.site_limited("a.test") == 60
    assert q.site_limited("a.test", 5) == 5  # the server's own word wins
    for _ in range(10):
        q.site_limited("a.test")
    assert q._cool_delay["a.test"] == queue.COOL_MAX
    q.site_ok("a.test")
    assert q.site_limited("b.test") == 30 and q.site_limited("a.test") == 30


async def test_links_are_not_asked_for_while_the_site_cools(manager, tmp_path):
    def page(slug, host="site.test"):
        return manager.add(
            f"https://{host}/v/{slug}/",
            None,
            tmp_path,
            segments=1,
            page_url=f"https://{host}/v/{slug}/",
            dedupe=True,
            needs_link=True,
        )

    a, b = page("a"), page("b", "other.test")
    assert {j.id for j in manager.links_wanted()} == {a, b}
    manager.link_failed(a, "busy", rate_limited=True, retry_after=60)
    assert manager.get(a).link_state == "need" and manager.get(a).link_tries == 0
    assert manager.get(a).status == "queued"
    assert [j.id for j in manager.links_wanted()] == [b]  # only the other site
    assert manager.rate_limit_wait(manager.get(a)) > 50


async def test_a_limited_job_with_a_link_goes_back_to_asking_for_one(manager, limiter, tmp_path):
    job = manager.add(
        "http://localhost/v/",
        None,
        tmp_path,
        segments=1,
        page_url=limiter.url("v/"),
        dedupe=True,
        needs_link=True,
    )
    manager.links_wanted()
    manager.attach_link(job, limiter.url("file.mp4"))
    await until(lambda: manager.get(job).link_state == "need")
    assert manager.get(job).status == "queued" and manager.get(job).link_tries == 0
    assert site_of(manager.get(job)) == "127.0.0.1"


async def test_starts_are_spaced_after_a_cooldown(manager, tmp_path):
    q = manager._queue
    q.site_limited("x.test", 1)
    now = asyncio.get_running_loop().time()
    assert not q._site_ready("x.test", now)
    after = now + 2  # cooldown over, gentle period on
    assert q._site_ready("x.test", after)
    q._site_last["x.test"] = after
    assert not q._site_ready("x.test", after + 1)
    # not exactly the gap: (now + 5.0) - now can round to just under 5.0
    assert q._site_ready("x.test", after + queue.GENTLE_GAP + 0.01)


# --- pacing: jitter, adaptive gap, per-host state


def test_jitter_stays_within_bounds_and_is_seedable():
    import random

    from grabbit.core.pacing import JITTER, jittered

    rng = random.Random(7)
    gaps = [jittered(10, rng.random) for _ in range(500)]
    assert all(10 * (1 - JITTER) <= g <= 10 * (1 + JITTER) for g in gaps)
    assert min(gaps) < 8 and max(gaps) > 12  # it does spread
    again = random.Random(7)
    assert gaps[:5] == [jittered(10, again.random) for _ in range(5)]
    assert jittered(0, rng.random) == 0  # no gap, nothing to jitter


def test_default_pacer_adds_no_spacing():
    from grabbit.core.pacing import HostPacer

    pacer = HostPacer()
    pacer.started("a.test", 100)
    assert pacer.ready("a.test", 100) and pacer.cap("a.test") is None


def test_a_limit_widens_the_gap_and_good_replies_decay_it():
    from grabbit.core.pacing import DECAY_AFTER, HostPacer

    pacer = HostPacer(base_gap=2.0, rng=lambda: 0.5)  # 0.5: no jitter
    assert pacer.gap("a.test") == 2.0 and pacer.cap("a.test") is None
    pacer.limited("a.test", 0)
    assert pacer.gap("a.test") == 4.0 and pacer.cap("a.test") == 1
    pacer.limited("a.test", 0)
    assert pacer.gap("a.test") == 8.0
    for _ in range(DECAY_AFTER - 1):
        pacer.success("a.test")
    assert pacer.gap("a.test") == 8.0  # not yet
    pacer.success("a.test")
    assert pacer.gap("a.test") == 5.0  # half of the excess is gone
    for _ in range(DECAY_AFTER * 8):
        pacer.success("a.test")
    assert pacer.gap("a.test") == 2.0 and pacer.cap("a.test") is None  # back at the base


def test_a_limit_resets_the_streak_of_good_replies():
    from grabbit.core.pacing import DECAY_AFTER, HostPacer

    pacer = HostPacer(rng=lambda: 0.5)
    pacer.limited("a.test", 0)
    for _ in range(DECAY_AFTER - 1):
        pacer.success("a.test")
    pacer.limited("a.test", 0)
    pacer.success("a.test")
    assert pacer.gap("a.test") > 2.0  # the earlier good replies did not count


def test_retry_after_is_honoured_by_the_pacer():
    from grabbit.core.pacing import HostPacer

    pacer = HostPacer(rng=lambda: 0.5)
    pacer.limited("a.test", 100, retry_after=40)
    assert not pacer.ready("a.test", 139) and pacer.ready("a.test", 140)
    assert pacer.wait("a.test", 110) == 30
    assert pacer.gap("a.test") == 40  # paces at the server's word afterwards, too


def test_a_slow_reply_widens_the_gap_but_a_normal_one_does_not():
    from grabbit.core.pacing import HostPacer

    pacer = HostPacer(rng=lambda: 0.5)
    for _ in range(4):
        assert pacer.reply("a.test", 0.3) is False
    assert pacer.gap("a.test") == 0
    assert pacer.reply("a.test", 0.9) is False  # slower, but under the ratio and the floor
    assert pacer.reply("a.test", 6.0) is True
    assert pacer.gap("a.test") > 0 and pacer.cap("a.test") is None
    assert pacer.gap("b.test") == 0  # other hosts are untouched


@pytest.mark.parametrize("slots", [2, 3])
async def test_slow_local_responses_keep_configured_download_concurrency(
    manager, make_server, tmp_path, slots
):
    server = make_server({f"{index}.bin": b"x" * (5 * 65536) for index in range(slots)})
    server.delay = 1.1  # synthetic local latency exceeds the slow-reply threshold
    manager.max_jobs = slots
    manager.set_site_concurrency("127.0.0.1", slots)
    q = manager._queue
    for _ in range(4):
        q._replied("127.0.0.1", 0.1)

    jobs = [manager.add(server.url("0.bin"), None, tmp_path, segments=1)]
    await until(lambda: q.pacer.gap("127.0.0.1") > 0)
    assert manager.get(jobs[0]).status == "running"
    assert q.pacer.cap("127.0.0.1") is None
    jobs.extend(
        manager.add(server.url(f"{index}.bin"), None, tmp_path, segments=1)
        for index in range(1, slots)
    )
    await until(lambda: all(manager.get(job).status == "done" for job in jobs))

    assert server.peak == slots
    assert q.pacer.gap("127.0.0.1") > 0  # latency still adds request spacing
    assert q.pacer.cap("127.0.0.1") is None  # latency alone does not serialize transfers


def test_hosts_are_paced_independently():
    from grabbit.core.pacing import HostPacer

    pacer = HostPacer(base_gap=5.0, rng=lambda: 0.5)
    pacer.started("a.test", 0)
    assert not pacer.ready("a.test", 4) and pacer.ready("a.test", 5)
    assert pacer.ready("b.test", 0)  # a start on a.test does not delay b.test
    pacer.limited("a.test", 0, retry_after=30)
    assert pacer.ready("b.test", 1) and pacer.gap("b.test") == 5.0
    assert pacer.cap("b.test") is None


async def test_a_limit_on_one_site_slows_only_that_site(manager):
    q = manager._queue
    q.site_limited("a.test", 20)
    assert q.pacer.cap("a.test") == 1 and q.pacer.cap("b.test") is None
    now = asyncio.get_running_loop().time()
    assert not q._site_ready("a.test", now) and q._site_ready("b.test", now)


async def test_a_backed_off_site_gets_one_download_at_a_time(manager, file_server, tmp_path):
    q = manager._queue
    q.pacer.limited("localhost", 0)  # 2 s gap, one at a time
    q.pacer.rng = lambda: 0.5
    jobs = [
        manager.add(
            file_server.url(f"{n}.bin").replace("127.0.0.1", "localhost"),
            None,
            tmp_path,
            segments=1,
        )
        for n in range(3)
    ]
    await until(lambda: sum(manager.get(j).status == "running" for j in jobs) >= 1)
    assert sum(manager.get(j).status == "running" for j in jobs) <= 1


async def test_slow_replies_are_noticed_for_links_and_downloads(manager):
    q = manager._queue
    for _ in range(4):
        q._replied("a.test", 0.2)
    q._replied("a.test", 5)
    assert q.pacer.cap("a.test") is None and q.pacer.cap("b.test") is None


async def test_cookies_txt_cookies_go_to_the_matching_host_only(manager, tmp_path):
    jar = tmp_path / "cookies.txt"
    jar.write_text(
        "# Netscape HTTP Cookie File\n"
        ".site.test\tTRUE\t/\tFALSE\t0\tsid\tSECRETVALUE\n"
        ".other.test\tTRUE\t/\tFALSE\t0\tsid\tNOPE\n"
    )
    manager.cookies_file = str(jar)
    q = manager._queue
    job = manager.add("http://localhost/x.bin", None, tmp_path, segments=1)
    await manager.pause(job)
    base = manager.get(job)
    from dataclasses import replace

    mine = q._with_cookies(replace(base, url="https://cdn.site.test/x.bin"))
    assert mine.headers["Cookie"] == "sid=SECRETVALUE"
    assert "Cookie" not in q._with_cookies(base).headers  # no cookie for this host
    own = replace(base, url="https://site.test/", headers={"Cookie": "b=1"})
    assert q._with_cookies(own).headers["Cookie"] == "b=1"  # the browser's own wins
    with pytest.raises(ValueError):
        manager.cookies_file = str(tmp_path / "missing.txt")
