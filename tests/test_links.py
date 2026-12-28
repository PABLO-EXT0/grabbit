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


def occupy_running_slots(manager, tmp_path, site="site.test"):
    ids = []
    for index in range(manager.max_jobs):
        job_id = manager._db.add(
            f"https://{site}/running/{index}.mp4",
            {},
            str(tmp_path / f"running-{site}-{index}.mp4"),
            1,
            "file",
            None,
            None,
            False,
            None,
            None,
            False,
            False,
            None,
        )
        manager._db.update(job_id, status="running")
        ids.append(job_id)
    return ids


def waiting_on_site(manager, tmp_path, site, slug):
    return manager.add(
        f"https://{site}/videos/{slug}/",
        None,
        tmp_path,
        segments=1,
        page_url=f"https://{site}/videos/{slug}/",
        dedupe=True,
        needs_link=True,
    )


async def test_capture_ahead_is_opt_in_and_only_one_is_asked(manager, tmp_path):
    occupy_running_slots(manager, tmp_path)
    first, second = waiting(manager, tmp_path, "first"), waiting(manager, tmp_path, "second")
    assert manager.links_wanted() == []
    assert [job.id for job in manager.links_wanted(capture_ahead=True)] == [first]
    assert [job.id for job in manager.links_wanted(capture_ahead=True)] == [first]
    assert manager.get(second).link_state == "need"


async def test_capture_ahead_does_not_add_a_second_job_when_a_link_is_ready(manager, tmp_path):
    occupy_running_slots(manager, tmp_path)
    already_asked, still_waiting = (
        waiting(manager, tmp_path, "ready"),
        waiting(manager, tmp_path, "waiting"),
    )
    assert [job.id for job in manager.links_wanted(capture_ahead=True)] == [already_asked]
    manager._db.update(already_asked, link_state="have")
    assert manager.links_wanted(capture_ahead=True) == []
    assert manager.get(still_waiting).link_state == "need"


async def test_capture_ahead_does_not_run_when_queue_is_held(manager, tmp_path):
    occupy_running_slots(manager, tmp_path)
    job = waiting(manager, tmp_path)
    manager.hold(True)
    assert manager.links_wanted(capture_ahead=True) == []
    assert manager.get(job).link_state == "need"


async def test_capture_ahead_still_obeys_site_caps(manager, tmp_path):
    manager._queue.settings.default_site_jobs = 1
    manager._queue.refresh_settings = lambda: None
    occupy_running_slots(manager, tmp_path, "site.test")
    same_site = waiting_on_site(manager, tmp_path, "site.test", "same")
    other_site = waiting_on_site(manager, tmp_path, "other.test", "free")
    assert [job.id for job in manager.links_wanted(capture_ahead=True)] == [other_site]
    assert manager.get(same_site).link_state == "need"


async def test_capture_ahead_still_obeys_real_rate_limits(manager, tmp_path):
    occupy_running_slots(manager, tmp_path)
    job = waiting(manager, tmp_path)
    manager._queue.site_limited("site.test", retry_after=60)
    assert manager.links_wanted(capture_ahead=True) == []
    assert manager.get(job).link_state == "need"


async def test_capture_ahead_still_obeys_pause_owner_and_retry(manager, tmp_path):
    occupy_running_slots(manager, tmp_path)
    job = waiting(manager, tmp_path)
    manager.queued_by(job, "signed-in")
    assert manager.links_wanted("other-browser", capture_ahead=True) == []
    await manager.pause_site("site.test")
    assert manager.links_wanted("signed-in", capture_ahead=True) == []
    manager.resume_site("site.test")
    manager._queue._retry_at[job] = asyncio.get_running_loop().time() + 60
    assert manager.links_wanted("signed-in", capture_ahead=True) == []
    manager._queue._retry_at.clear()
    assert [item.id for item in manager.links_wanted("signed-in", capture_ahead=True)] == [job]


async def test_a_job_without_a_link_never_starts(manager, tmp_path):
    job = waiting(manager, tmp_path)

    await asyncio.sleep(0.6)
    assert manager.get(job).status == "queued"
    assert manager.get(job).link_state == "need"


async def test_paused_site_does_not_get_browser_link_requests_and_resumes(manager, tmp_path):
    job = waiting(manager, tmp_path)
    await manager.pause_site("site.test")
    assert manager.links_wanted() == []
    assert manager.get(job).link_state == "need"
    manager.resume_site("site.test")
    assert [item.id for item in manager.links_wanted()] == [job]


async def test_only_site_gate_blocks_unseen_future_sites_and_link_requests(manager, tmp_path):
    alpha = waiting(manager, tmp_path, "alpha")
    beta = manager.add(
        "https://new-site.test/video/",
        None,
        tmp_path,
        segments=1,
        page_url="https://new-site.test/video/",
        dedupe=True,
        needs_link=True,
    )
    manager.set_only_site("site.test")
    # Existing entries from another host are blocked too; this gate also applies to hosts
    # that were not present when it was enabled.
    assert [item.id for item in manager.links_wanted()] == [alpha]
    assert manager.get(alpha).link_state == "asked"
    assert manager.get(beta).link_state == "need"
    manager.set_only_site(None)
    assert {item.id for item in manager.links_wanted()} == {alpha, beta}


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


async def test_a_video_that_fails_waits_behind_the_ones_not_tried(manager, tmp_path):
    jobs = [waiting(manager, tmp_path, str(n)) for n in range(5)]
    first = [j.id for j in manager.links_wanted()]
    assert first == jobs[:3]
    for job in first:
        manager.link_failed(job, "No video found on the page.")
    assert [j.id for j in manager.links_wanted()][:2] == jobs[3:]


async def test_a_second_retry_is_held_back(manager, tmp_path):
    job = waiting(manager, tmp_path)
    for _ in range(2):
        manager.links_wanted()
        manager.link_failed(job, "No video found on the page.")
    assert manager.links_wanted() == []
    manager.go_first(job)  # asked for by hand: no waiting
    assert [j.id for j in manager.links_wanted()] == [job]


async def test_missing_browser_links_do_not_claim_site_rate_limiting(manager, tmp_path):
    jobs = [waiting(manager, tmp_path, str(n)) for n in range(8)]
    for job in jobs[:5]:
        manager.link_failed(job, "No video found on the page.")
    assert manager._queue.cooldown_left("site.test") == 0
    assert manager.links_wanted()


async def test_retry_now_skips_only_local_missing_link_backoff(manager, tmp_path):
    job = waiting(manager, tmp_path)
    for _ in range(2):
        manager.links_wanted()
        manager.link_failed(job, "No video link found on the page.")
    assert manager.links_wanted() == []
    assert manager.retry_link_now(job)
    assert not manager.retry_link_now(job)
    assert [j.id for j in manager.links_wanted()] == [job]


async def test_retry_now_does_not_override_real_rate_limit(manager, tmp_path):
    job = waiting(manager, tmp_path)
    manager.links_wanted()
    manager.link_failed(job, "http 429", rate_limited=True, retry_after=60)
    assert not manager.retry_link_now(job)
    assert manager._queue.cooldown_left("site.test") > 0


async def test_repeated_browser_rate_limits_are_capped_with_the_site_cooldown_kept(
    manager, tmp_path
):
    job = waiting(manager, tmp_path)
    manager._queue._limited[job] = queue.LIMIT_CAP
    manager.link_failed(job, "The site answered 429.", rate_limited=True, retry_after=60)
    failed = manager.get(job)
    assert failed.status == "failed"
    assert failed.link_state == ""
    assert failed.link_tries == 0
    assert (
        "429" in failed.error and "browser could not get this video's link" in failed.error.lower()
    )
    assert manager._queue.cooldown_left("site.test") > 50


async def test_retry_now_does_not_override_auth_challenge(manager, tmp_path):
    job = waiting(manager, tmp_path)
    manager.links_wanted()
    manager.link_failed(job, "Please sign in to confirm you're not a bot.")
    assert not manager.retry_link_now(job)


async def test_try_again_asks_for_a_new_link_instead_of_the_dead_one(manager, tmp_path):
    job = waiting(manager, tmp_path)
    for _ in range(3):
        manager.link_failed(job, "No video found on the page.")
    assert manager.get(job).status == "failed"
    manager.resume(job)
    assert (manager.get(job).link_state, manager.get(job).link_tries) == ("need", 0)
    assert [j.id for j in manager.links_wanted()] == [job]


async def test_shuffle_reorders_what_waits(manager, tmp_path, monkeypatch):
    jobs = [waiting(manager, tmp_path, str(n)) for n in range(5)]
    monkeypatch.setattr("random.shuffle", list.reverse)
    manager.shuffle()
    assert [j.id for j in manager.links_wanted()] == jobs[::-1][:3]


async def test_the_time_the_browser_takes_does_not_slow_a_site_down(manager, tmp_path):
    pacer = manager._queue.pacer
    for _ in range(4):
        pacer.reply("site.test", 0.2)  # how fast the site's downloads answer
    job = waiting(manager, tmp_path)
    manager.links_wanted()
    manager._queue._asked_at[job] -= 20  # the browser needed 20 seconds to find the link
    manager.attach_link(job, "https://files.site.test/a.mp4")
    assert pacer.cap("site.test") is None


async def test_no_more_links_are_asked_than_one_site_may_download(manager, tmp_path):
    manager._queue.settings.default_site_jobs = 2
    manager._queue.refresh_settings = lambda: None
    jobs = [waiting(manager, tmp_path, str(n)) for n in range(5)]
    assert [j.id for j in manager.links_wanted()] == jobs[:2]


async def test_unstartable_ready_links_do_not_reserve_global_browser_slots(manager, tmp_path):
    manager.max_jobs = 10
    manager._queue.settings.site_concurrency.update({"slow.test": 2, "free.test": 4})
    manager._queue.refresh_settings = lambda: None
    ready = [waiting_on_site(manager, tmp_path, "slow.test", str(n)) for n in range(185)]
    other = [waiting_on_site(manager, tmp_path, "free.test", str(n)) for n in range(432)]
    running = manager.add(
        "https://free.test/running.mp4", None, tmp_path, page_url="https://free.test/running/"
    )
    manager._db.update(running, status="running")
    for job in ready:
        manager._db.update(job, link_state="have")

    # Of 617 jobs, 185 ready links can occupy only two slots on slow.test.
    # One free.test transfer is active, so its cap of four leaves three link slots.
    assert [job.id for job in manager.links_wanted()] == other[:3]


async def test_cooling_ready_links_do_not_reserve_global_browser_slots(manager, tmp_path):
    manager.max_jobs = 6
    manager._queue.settings.site_concurrency["free.test"] = 6
    manager._queue.refresh_settings = lambda: None
    ready = [waiting_on_site(manager, tmp_path, "cooling.test", str(n)) for n in range(3)]
    other = [waiting_on_site(manager, tmp_path, "free.test", str(n)) for n in range(6)]
    for job in ready:
        manager._db.update(job, link_state="have")
    manager._queue.site_limited("cooling.test", retry_after=60)

    assert [job.id for job in manager.links_wanted()] == other


async def test_two_browsers_are_never_asked_for_the_same_video(manager, tmp_path):
    jobs = [waiting(manager, tmp_path, str(n)) for n in range(5)]
    first = [j.id for j in manager.links_wanted("one")]
    assert first == jobs[:3]
    assert manager.links_wanted("two") == []  # all three slots are taken
    assert [j.id for j in manager.links_wanted("one")] == first
    manager.link_failed(first[0], "No video found.", browser="two")  # not its video
    assert manager.get(first[0]).link_tries == 0


async def test_a_video_is_asked_of_the_browser_that_queued_it(manager, tmp_path, monkeypatch):
    mine = waiting(manager, tmp_path, "mine")
    theirs = waiting(manager, tmp_path, "theirs")
    manager.queued_by(mine, "one")
    manager.queued_by(theirs, "two")
    manager.links_wanted("two")
    assert [j.id for j in manager.links_wanted("one")] == [mine]
    monkeypatch.setattr(queue, "BROWSER_GONE", 0.0)  # browser two is closed
    monkeypatch.setattr(queue, "LINK_ASK_TIMEOUT", -1.0)  # the Windows clock ticks coarsely
    assert [j.id for j in manager.links_wanted("one")] == [mine, theirs]


async def test_the_browsers_silence_is_counted_until_it_asks(tmp_path):
    async with Manager(tmp_path / "db.sqlite") as manager:
        assert manager.browser_silence() < 1
        await asyncio.sleep(0.2)
        assert manager.browser_silence() >= 0.15  # the Windows clock ticks coarsely
        manager.links_wanted()
        assert manager.browser_silence() < 0.1


async def test_user_supplied_direct_redirect_is_requested_only_at_start(
    manager, make_server, tmp_path
):
    server = make_server({"clip.mp4": b"synthetic authorized file" * 1000})
    direct = server.url("download?ticket=example")
    server.redirects["download"] = server.url("clip.mp4")
    manager._queue.hold(True)
    job = manager.add(direct, None, tmp_path, segments=1, page_url=PAGE, size_hint=123456)
    assert manager.get(job).url == direct
    assert manager.get(job).page_url == PAGE
    assert manager.get(job).size_hint == 123456
    assert manager.get(job).size is None  # transfer still verifies size itself
    assert manager.links_wanted() == []
    await asyncio.sleep(0.1)
    assert not server.requests
    manager._queue.hold(False)
    await until(lambda: manager.get(job).status == "done")
    assert manager.get(job).size == len(server.files["clip.mp4"])
    assert manager.get(job).page_url == PAGE
    assert any(path.startswith("/download?") for _, path, _ in server.requests)
