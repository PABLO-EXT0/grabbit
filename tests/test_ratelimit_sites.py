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
    assert q._site_ready("x.test", after + queue.GENTLE_GAP)
