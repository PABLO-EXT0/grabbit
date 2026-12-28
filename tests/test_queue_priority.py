import json

import pytest

from grabbit.app.service import AppService
from grabbit.app.service import Settings as GuiSettings
from grabbit.core.api import Manager
from grabbit.core.queue import site_rank
from grabbit.core.rules import SiteRule
from grabbit.core.settings import MIB, SPEED_PRESET_LIMITS, Settings
from tests.helpers import drain, until


def test_settings_defaults_and_normalization():
    s = Settings()
    assert s.theme == "auto"
    assert s.site_order == []
    assert s.speed_preset == "full"

    s.site_order = ["  WWW.Example.COM ", "", "cdn.site.org", "example.com", "www.cdn.site.org"]
    s.validate()
    assert s.site_order == ["example.com", "cdn.site.org"]

    raw = s.to_json()
    loaded = Settings.from_json(raw)
    assert loaded.site_order == ["example.com", "cdn.site.org"]
    assert loaded.speed_preset == "full"
    assert loaded.theme == "auto"

    s.speed_preset = "turbo"
    with pytest.raises(ValueError, match="speed_preset"):
        s.validate()


def test_settings_from_json_legacy_theme_and_normalization():
    payload = json.dumps(
        {
            "theme": "legacy-neon",
            "site_order": ["WWW.Beta.io", "alpha.io", "beta.io", "   "],
            "speed_preset": "quiet",
        }
    )
    loaded = Settings.from_json(payload)
    assert loaded.theme == "auto"
    assert loaded.site_order == ["beta.io", "alpha.io"]
    assert loaded.speed_preset == "quiet"


def test_site_rank_case_and_www_insensitive():
    order = ["alpha.test", "www.beta.test"]
    assert site_rank("WWW.ALPHA.TEST", order) == 0
    assert site_rank("beta.test", order) == 1
    assert site_rank("other.test", order) == len(order) + 1000
    assert site_rank("", order) == len(order) + 1000


async def test_claim_orders_by_site_rank(tmp_path):
    manager = Manager(tmp_path / "jobs.db")
    manager.set_site_order(["www.priority.test", "second.test"])
    j_low = manager.add("http://low.test/a.bin", None, tmp_path)
    j_sec = manager.add("http://second.test/b.bin", None, tmp_path)
    j_pri1 = manager.add("http://priority.test/c.bin", None, tmp_path)
    j_pri2 = manager.add("http://www.priority.test/d.bin", None, tmp_path)

    order = []
    while claimed := manager._queue._claim():
        job, lock = claimed
        order.append(job.id)
        lock.close()

    assert order == [j_pri1, j_pri2, j_sec]  # default max_jobs=3
    assert j_low not in order


async def test_pause_many_and_resume_many(tmp_path, file_server):
    manager = Manager(tmp_path / "jobs.db")
    a = manager.add(file_server.url("1mb.bin"), None, tmp_path)
    b = manager.add(file_server.url("1mb.bin"), None, tmp_path)
    c = manager.add(file_server.url("1mb.bin"), None, tmp_path)

    assert await manager.pause_many([a, b, a, 999]) == 2
    assert manager.get(a).status == "paused"
    assert manager.get(b).status == "paused"
    assert manager.get(c).status == "queued"

    # Pausing already-paused / already-resumed returns only transitioned count.
    assert await manager.pause_many([a, b]) == 0
    assert manager.resume_many([a, c, 999]) == 1
    assert manager.get(a).status == "queued"
    assert manager.get(b).status == "paused"
    assert manager.get(c).status == "queued"


async def test_resume_only_site_and_pause_except_site(tmp_path):
    manager = Manager(tmp_path / "jobs.db")
    a1 = manager.add("http://www.alpha.test/1.bin", None, tmp_path)
    a2 = manager.add("http://alpha.test/2.bin", None, tmp_path)
    b1 = manager.add("http://beta.test/1.bin", None, tmp_path)
    c1 = manager.add("http://gamma.test/1.bin", None, tmp_path)

    await manager.pause(a1)
    await manager.pause(b1)

    resumed, paused = await manager.resume_only_site("alpha.test")
    assert (resumed, paused) == (1, 1)
    assert manager.get(a1).status == "queued"
    assert manager.get(a2).status == "queued"
    assert manager.get(b1).status == "paused"
    assert manager.get(c1).status == "paused"
    manager.resume(b1)
    manager.resume(c1)
    paused_only = await manager.pause_except_site("www.beta.test")
    assert paused_only == 3
    assert manager.get(b1).status == "queued"
    assert manager.get(a1).status == "paused"
    assert manager.get(a2).status == "paused"
    assert manager.get(c1).status == "paused"


async def test_paused_site_blocks_new_jobs_until_resumed(tmp_path, file_server):
    async with Manager(tmp_path / "jobs.db", backoff=0.01, interval=0.02) as manager:
        manager.hold(True)
        first = manager.add(file_server.url("1mb.bin"), None, tmp_path, segments=1)
        assert await manager.pause_site("127.0.0.1") == 0
        manager.hold(False)
        await __import__("asyncio").sleep(0.1)
        later = manager.add(file_server.url("1mb.bin?later"), None, tmp_path, segments=1)
        await __import__("asyncio").sleep(0.1)
        assert manager.get(first).status == "queued"
        assert manager.get(later).status == "queued"
        assert manager.resume_site("127.0.0.1") == 0
        await manager.wait_idle()
        assert manager.get(first).status == "done"
        assert manager.get(later).status == "done"


async def test_only_site_stops_active_transfer_without_losing_manual_pauses(tmp_path, file_server):
    async with Manager(tmp_path / "jobs.db", backoff=0.01, interval=0.02) as manager:
        manager.hold(True)
        running = manager.add(file_server.url("1mb.bin"), None, tmp_path, segments=1)
        manual = manager.add(file_server.url("1mb.bin?manual"), None, tmp_path, segments=1)
        await manager.pause(manual)
        manager.set_job_limit(running, 64 * 1024)
        manager.hold(False)
        await until(lambda: manager.get(running).status == "running")
        manager.set_only_site("alpha.test")
        await until(lambda: manager.get(running).status == "queued")
        assert manager.get(manual).status == "paused"
        manager.set_job_limit(running, 0)
        manager.set_only_site(None)
        await until(lambda: manager.get(running).status == "done")
        assert manager.get(manual).status == "paused"


async def test_retry_failed(tmp_path, file_server):
    async with Manager(tmp_path / "jobs.db", backoff=0.01, interval=0.05) as manager:
        bad1 = manager.add(file_server.url("missing1.bin"), None, tmp_path, segments=1)
        bad2 = manager.add(file_server.url("missing2.bin"), None, tmp_path, segments=1)
        good = manager.add(file_server.url("1mb.bin"), None, tmp_path, segments=1)
        await drain(manager)

    assert manager.get(bad1).status == "failed"
    assert manager.get(bad2).status == "failed"
    assert manager.get(good).status == "done"

    assert manager.retry_failed() == 2
    assert manager.get(bad1).status == "queued"
    assert manager.get(bad2).status == "queued"
    assert manager.get(good).status == "done"


async def test_host_pacing_snapshot(tmp_path):
    manager = Manager(tmp_path / "jobs.db")
    manager.set_site_order(["beta.test"])
    j_a = manager.add("http://www.alpha.test/1.bin", None, tmp_path)
    manager.add("http://beta.test/1.bin", None, tmp_path)
    j_b2 = manager.add("http://beta.test/2.bin", None, tmp_path)
    await manager.pause(j_a)
    manager._db.update(j_b2, status="failed", error="boom")
    manager._queue.site_limited("www.alpha.test", retry_after=15.0)

    snap = manager.host_pacing_snapshot()
    assert [e["host"] for e in snap] == ["beta.test", "alpha.test"]
    beta, alpha = snap
    assert beta == {
        "host": "beta.test",
        "cooldown_left": 0.0,
        "active": 0,
        "queued": 1,
        "paused": 0,
        "failed": 1,
        "priority": 0,
        "max_concurrent": None,
    }
    assert alpha["host"] == "alpha.test"
    assert alpha["paused"] == 1
    assert alpha["queued"] == 0
    assert alpha["priority"] is None
    assert alpha["cooldown_left"] > 0


async def test_prioritize_move_and_speed_preset_on_service(tmp_path):
    manager = Manager(tmp_path / "jobs.db")
    service = AppService(manager, GuiSettings(tmp_path / "ui.ini"))

    assert service.site_order == []
    assert service.set_site_order(["b.test", "c.test"]) == ["b.test", "c.test"]
    assert service.prioritize_site("www.a.test") == ["a.test", "b.test", "c.test"]
    assert service.move_site_priority("a.test", 1) == ["b.test", "a.test", "c.test"]
    assert service.move_site_priority("c.test", -10) == ["c.test", "b.test", "a.test"]
    assert service.move_site_priority("d.test", -1) == ["c.test", "b.test", "d.test", "a.test"]

    assert service.speed_preset == "full"
    assert manager._queue.bucket.rate == 0

    service.set_speed_preset("half")
    assert service.speed_preset == "half"
    assert manager._queue.bucket.rate == 5 * MIB
    assert SPEED_PRESET_LIMITS["half"] == 5 * MIB

    service.set_speed_preset("quiet")
    assert service.speed_preset == "quiet"
    assert manager._queue.bucket.rate == 1536 * 1024

    # Active profile lower than preset stays respected.
    manager.set_active_profile("Work")  # 1 MiB/s
    assert manager._queue.bucket.rate == MIB

    # Full preset restores active profile limit cleanly.
    service.set_speed_preset("full")
    assert manager._queue.bucket.rate == MIB

    with pytest.raises(ValueError, match="speed_preset"):
        service.set_speed_preset("invalid")


async def test_same_site_ytdlp_follows_max_jobs_when_default_zero(tmp_path):
    manager = Manager(tmp_path / "jobs.db", site_gap=0.0)
    manager.max_jobs = 3
    assert manager.default_site_jobs == 0
    ids = [
        manager.add(f"https://videos.test/watch/{i}", None, tmp_path, kind="ytdlp")
        for i in range(3)
    ]

    claimed_ids = []
    locks = []
    while claimed := manager._queue._claim():
        job, lock = claimed
        claimed_ids.append(job.id)
        locks.append(lock)
    for lock in locks:
        lock.close()

    assert claimed_ids == ids


async def test_site_concurrency_caps_slow_site_only(tmp_path):
    manager = Manager(tmp_path / "jobs.db", site_gap=0.0)
    manager.max_jobs = 4
    service = AppService(manager, GuiSettings(tmp_path / "ui.ini"))
    service.set_site_concurrency("WWW.Slow.Test", 1)
    assert service.site_concurrency == {"slow.test": 1}

    s1 = manager.add("http://slow.test/1.bin", None, tmp_path)
    s2 = manager.add("http://www.slow.test/2.bin", None, tmp_path)
    f1 = manager.add("http://fast.test/1.bin", None, tmp_path)
    f2 = manager.add("http://fast.test/2.bin", None, tmp_path)
    f3 = manager.add("http://fast.test/3.bin", None, tmp_path)

    claimed_ids = []
    locks = []
    while claimed := manager._queue._claim():
        job, lock = claimed
        claimed_ids.append(job.id)
        locks.append(lock)
    for lock in locks:
        lock.close()

    assert claimed_ids == [s1, f1, f2, f3]
    assert s2 not in claimed_ids

    snap = {e["host"]: e for e in manager.host_pacing_snapshot()}
    assert snap["slow.test"]["max_concurrent"] == 1
    assert snap["fast.test"]["max_concurrent"] is None

    # Removing the override via None or 0 clears it cleanly.
    service.set_site_concurrency("slow.test", None)
    assert service.site_concurrency == {}
    service.set_site_concurrency("slow.test", 2)
    service.set_site_concurrency("www.slow.test", 0)
    assert service.site_concurrency == {}


async def test_site_limit_precedence_validation_and_round_trip(tmp_path):
    s = Settings(
        default_site_jobs=2,
        site_concurrency={"WWW.Override.Test": 4},
        site_rules=[
            SiteRule(host="*.rule.test", max_concurrent=3),
            SiteRule(host="override.test", max_concurrent=1),
        ],
    )
    s.validate()
    assert s.site_concurrency == {"override.test": 4}

    loaded = Settings.from_json(s.to_json())
    assert loaded.default_site_jobs == 2
    assert loaded.site_concurrency == {"override.test": 4}
    assert [r.max_concurrent for r in loaded.site_rules] == [3, 1]

    manager = Manager(tmp_path / "jobs.db")
    manager.save_settings(s)
    # Precedence: site_concurrency > SiteRule.max_concurrent > default_site_jobs
    assert manager._queue.site_limit("www.override.test") == 4
    assert manager._queue.site_limit("sub.rule.test") == 3
    assert manager._queue.site_limit("other.test") == 2

    manager.set_default_site_jobs(0)
    assert manager._queue.site_limit("other.test") is None
    assert manager._queue.site_limit("sub.rule.test") == 3
    assert manager._queue.site_limit("override.test") == 4

    with pytest.raises(ValueError, match="default_site_jobs"):
        manager.set_default_site_jobs(11)
    with pytest.raises(ValueError, match="site_concurrency"):
        manager.set_site_concurrency("bad.test", 11)
    with pytest.raises(ValueError, match="max_concurrent"):
        SiteRule(host="bad.test", max_concurrent=0).validate()
    with pytest.raises(ValueError, match="max_concurrent"):
        SiteRule(host="bad.test", max_concurrent=11).validate()
