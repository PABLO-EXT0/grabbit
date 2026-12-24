"""Speed profiles, schedule, site rules, clipboard helper, history search and settings."""

import asyncio
import os
import sqlite3
import time
from datetime import datetime

import pytest

from grabbit.core.api import Manager
from grabbit.core.clipboard import downloadable_urls, extract_urls
from grabbit.core.db import Database
from grabbit.core.ratelimit import SpeedProfile, TokenBucket
from grabbit.core.rules import SiteRule
from grabbit.core.schedule import ScheduleRule, is_active
from grabbit.core.settings import MIB, Settings
from tests.helpers import drain, sha256, until

# --- token bucket


async def test_bucket_unlimited_never_waits():
    sleeps = []

    async def sleep(seconds):
        sleeps.append(seconds)

    bucket = TokenBucket(0, sleep=sleep)
    await bucket.acquire(10**9)
    assert sleeps == []


async def test_bucket_paces_and_switches_rate():
    now, sleeps = [0.0], []

    async def sleep(seconds):
        sleeps.append(seconds)
        now[0] += seconds

    bucket = TokenBucket(1000, clock=lambda: now[0], sleep=sleep)
    await bucket.acquire(250)  # the burst
    assert sleeps == []
    await bucket.acquire(1000)
    assert sleeps == [pytest.approx(1.0)]
    bucket.set_rate(2000)
    await bucket.acquire(2000)
    assert sleeps[-1] == pytest.approx(1.0, abs=0.3)
    bucket.set_rate(0)
    await bucket.acquire(10**6)
    assert len(sleeps) == 2


# --- schedule


def at(day: int, hhmm: str) -> datetime:
    hour, minute = map(int, hhmm.split(":"))
    return datetime(2026, 1, 5 + day, hour, minute)  # 2026-01-05 is a Monday


def test_schedule_no_rules_always_active():
    assert is_active([], at(0, "03:00"))
    assert is_active([ScheduleRule("09:00", enabled=False)], at(0, "03:00"))


def test_schedule_window_and_days():
    rule = ScheduleRule("09:00", "17:00", days=(0, 1))
    assert is_active([rule], at(0, "09:00"))
    assert is_active([rule], at(1, "16:59"))
    assert not is_active([rule], at(0, "17:00"))
    assert not is_active([rule], at(0, "08:59"))
    assert not is_active([rule], at(2, "12:00"))


def test_schedule_without_end_runs_to_midnight():
    rule = ScheduleRule("22:00")
    assert is_active([rule], at(3, "23:59"))
    assert not is_active([rule], at(3, "21:59"))
    assert not is_active([rule], at(4, "00:00"))


def test_schedule_overnight_belongs_to_start_day():
    rule = ScheduleRule("23:00", "06:00", days=(4,))  # Friday night
    assert is_active([rule], at(4, "23:30"))
    assert is_active([rule], at(5, "05:59"))  # Saturday morning
    assert not is_active([rule], at(5, "23:30"))
    assert not is_active([rule], at(4, "05:00"))  # Friday morning belongs to Thursday night
    assert not is_active([rule], at(5, "06:00"))


def test_schedule_union_of_rules():
    rules = [ScheduleRule("01:00", "02:00"), ScheduleRule("12:00", "13:00")]
    assert is_active(rules, at(0, "12:30"))
    assert not is_active(rules, at(0, "06:00"))


@pytest.mark.parametrize("bad", ["9:00", "24:00", "ab", "12:60"])
def test_schedule_rejects_bad_times(bad):
    with pytest.raises(ValueError):
        ScheduleRule(bad).validate()


# --- settings


def test_settings_roundtrip_and_defaults():
    settings = Settings()
    # a setting nothing read was removed; files written with it still load
    assert Settings.from_json('{"takeover_min_bytes": 5, "compress": "small"}').compress == "small"
    assert settings.theme == "auto"
    assert [p.name for p in settings.profiles] == ["Unlimited", "Work", "Night"]
    settings.schedule = [ScheduleRule("22:00", "06:00", (4, 5))]
    settings.site_rules = [SiteRule("*.example.com", "Video", "/tmp/v", "Work", 4)]
    again = Settings.from_json(settings.to_json())
    assert again == settings


def test_settings_validation():
    for change in (
        {"theme": "pink"},
        {"on_queue_finish": "explode"},
        {"active_profile": "Nope"},
        {"site_rules": [SiteRule(profile="Nope")]},
        {"site_rules": [SiteRule(max_segments=99)]},
        {"profiles": [SpeedProfile("A", 1), SpeedProfile("A", 2)], "active_profile": "A"},
    ):
        with pytest.raises(ValueError):
            Settings(**change).validate()


def test_settings_garbage_gives_defaults():
    assert Settings.from_json("not json") == Settings()
    assert Settings.from_json('{"theme": "neon"}') == Settings()
    assert (
        Settings.from_json('{"future_key": 1, "on_queue_finish": "notify"}').on_queue_finish
        == "notify"
    )


def test_manager_settings_persist(tmp_path):
    path = tmp_path / "jobs.db"
    manager = Manager(path)
    assert manager.settings == Settings()
    settings = manager.settings
    settings.on_queue_finish = "notify"
    manager.save_settings(settings)
    assert Manager(path).settings.on_queue_finish == "notify"
    settings.theme = "bad"
    with pytest.raises(ValueError):
        manager.save_settings(settings)
    assert manager.settings.theme == "auto"


@pytest.mark.parametrize("chosen", ["auto", "light", "dark"])
def test_a_chosen_theme_is_kept(chosen):
    assert Settings.from_json(Settings(theme=chosen).to_json()).theme == chosen


@pytest.mark.parametrize("old, now", [("dark", "auto"), ("light", "light"), ("auto", "auto")])
def test_an_old_installs_dark_was_no_choice(old, now):
    """Versions with only a dark look saved "dark" for everybody; they follow the system now."""
    settings = Settings.from_json(f'{{"theme": "{old}", "on_queue_finish": "notify"}}')
    assert (settings.theme, settings.on_queue_finish) == (now, "notify")


def test_old_database_is_migrated(tmp_path):
    path = tmp_path / "old.db"
    db = sqlite3.connect(path)
    db.executescript(
        """CREATE TABLE jobs (id INTEGER PRIMARY KEY AUTOINCREMENT, url TEXT NOT NULL,
        headers TEXT NOT NULL, dest TEXT NOT NULL, segments INTEGER NOT NULL,
        status TEXT NOT NULL DEFAULT 'queued', path TEXT, size INTEGER,
        downloaded INTEGER NOT NULL DEFAULT 0, etag TEXT, last_modified TEXT, error TEXT,
        created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')));
        INSERT INTO jobs (url, headers, dest, segments) VALUES ('http://a/x', '{}', '.', 2);"""
    )
    db.commit()
    db.close()
    job = Database(path).list()[0]
    assert job.speed_profile is None and job.url == "http://a/x"


# --- clipboard


def test_extract_urls():
    text = (
        "see https://a.com/x.zip, and (http://b.org/v.mp4). "
        "Again https://a.com/x.zip! wiki https://en.wikipedia.org/wiki/Foo_(bar) ftp://no"
    )
    assert extract_urls(text) == [
        "https://a.com/x.zip",
        "http://b.org/v.mp4",
        "https://en.wikipedia.org/wiki/Foo_(bar)",
    ]
    assert extract_urls("") == []
    assert extract_urls("no links here, http:// either") == []


def test_downloadable_filter():
    text = (
        "https://a.com/file.zip https://a.com/index.html https://a.com/live.m3u8 "
        "https://www.youtube.com/watch?v=abc https://youtu.be/abc https://notyoutube.com/x"
    )
    assert downloadable_urls(text) == [
        "https://a.com/file.zip",
        "https://a.com/live.m3u8",
        "https://www.youtube.com/watch?v=abc",
        "https://youtu.be/abc",
    ]


# --- site rules


@pytest.fixture
def rules_manager(tmp_path):
    manager = Manager(tmp_path / "jobs.db")
    settings = manager.settings
    settings.site_rules = [
        SiteRule("*.example.com", folder=str(tmp_path / "ex"), profile="Work", max_segments=3),
        SiteRule(category="Video", folder=str(tmp_path / "vid")),
    ]
    manager.save_settings(settings)
    return manager


def test_rules_applied_on_add(rules_manager, tmp_path):
    job = rules_manager.get(rules_manager.add("https://cdn.example.com/a.bin"))
    assert job.segments == 3
    assert job.speed_profile == "Work"
    assert job.dest == os.path.join(str(tmp_path / "ex"), "")
    job = rules_manager.get(rules_manager.add("https://example.com/a.bin"))
    assert job.segments == 3
    video = rules_manager.get(rules_manager.add("https://other.org/clip.mp4"))
    assert video.dest == os.path.join(str(tmp_path / "vid"), "")
    assert video.segments == 8 and video.speed_profile is None
    plain = rules_manager.get(rules_manager.add("https://other.org/a.zip"))
    assert "ex" not in plain.dest and "vid" not in plain.dest
    assert plain.speed_profile is None


def test_explicit_arguments_beat_rules(rules_manager, tmp_path):
    job = rules_manager.get(
        rules_manager.add("https://example.com/a.bin", dest=tmp_path / "mine", segments=5)
    )
    assert job.segments == 5 and job.dest == str(tmp_path / "mine")
    off = rules_manager.get(rules_manager.add("https://example.com/a.bin", apply_rules=False))
    assert off.segments == 8 and off.speed_profile is None


def test_rule_matching():
    rule = SiteRule("*.example.com")
    assert rule.matches("https://example.com/x")
    assert rule.matches("https://a.b.example.com/x")
    assert not rule.matches("https://badexample.com/x")
    assert SiteRule(category="Audio").matches("https://x.org/a.MP3")
    assert not SiteRule("a.com", "Audio").matches("https://a.com/a.zip")


# --- history


def test_history_search(tmp_path):
    db = Database(tmp_path / "h.db")
    ids = {}
    for name, url, status in [
        ("a", "https://www.example.com/one.mp4", "done"),
        ("b", "https://cdn.example.com/two.zip", "done"),
        ("c", "https://other.org/three_100%.mp3", "failed"),
        ("d", "https://other.org/four.mp4", "queued"),
    ]:
        ids[name] = db.add(url, {}, "/d/", 1)
        db.update(ids[name], status=status, error="boom" if status == "failed" else None)
    db.update(ids["a"], created_at="2026-01-01T10:00:00Z", title="My Holiday")
    db.update(ids["b"], created_at="2026-01-02T10:00:00Z")
    db.update(ids["c"], created_at="2026-01-03T10:00:00Z")

    def names(**kw):
        items, total = db.search(**kw)
        assert total == len(items) or kw.get("limit")
        return [next(k for k, v in ids.items() if v == j.id) for j in items]

    assert names() == ["c", "b", "a"]  # newest first, queued excluded
    assert names(text="HOLIDAY") == ["a"]
    assert names(text="boom") == ["c"]
    assert names(text="100%") == ["c"]
    assert names(text="%") == ["c"]
    assert names(site="example.com") == ["b", "a"]
    assert names(site="cdn.example.com") == ["b"]
    assert names(site="ample.com") == []
    assert names(category="video") == ["a"]
    assert names(category="Audio") == ["c"]
    assert names(since="2026-01-02") == ["c", "b"]
    assert names(until="2026-01-02") == ["b", "a"]
    assert names(since="2026-01-02T10:00:01Z", until="2026-01-03T10:00:00Z") == ["c"]
    assert names(statuses=("failed",)) == ["c"]


def test_history_pagination(tmp_path):
    manager = Manager(tmp_path / "h.db")
    for i in range(5):
        job_id = manager.add(f"https://a.com/{i}.bin")
        manager._db.update(job_id, status="done")
    page = manager.search_history(limit=2, offset=2)
    assert page.total == 5 and len(page.items) == 2 and page.offset == 2
    assert [j.url[-5:] for j in page.items] == ["2.bin", "1.bin"]
    assert manager.search_history(limit=2, offset=4).items[0].url.endswith("0.bin")
    assert manager.search_history(status="failed").total == 0
    with pytest.raises(ValueError):
        manager.search_history(status="queued")


# --- the queue: speed cap, runtime switch, schedule, on-finish event


async def test_speed_profile_limits_download(tmp_path, file_server):
    async with Manager(tmp_path / "jobs.db", interval=0.05) as manager:
        settings = manager.settings
        settings.profiles.append(SpeedProfile("Slow", 600 * 1024))
        settings.active_profile = "Slow"
        manager.save_settings(settings)
        start = time.monotonic()
        manager.add(file_server.url("1mb.bin"), None, tmp_path, segments=4)
        await drain(manager)
        elapsed = time.monotonic() - start
        assert elapsed > 1.0  # 1 MiB at 600 KiB/s, minus the burst
        job = manager.list()[0]
        assert job.status == "done"
        assert sha256(job.path) == sha256(file_server.files["1mb.bin"])


async def test_profile_switch_at_runtime(tmp_path, file_server):
    async with Manager(tmp_path / "jobs.db", interval=0.05) as manager:
        settings = manager.settings
        settings.profiles.append(SpeedProfile("Crawl", 100 * 1024))
        settings.active_profile = "Crawl"
        manager.save_settings(settings)
        job_id = manager.add(file_server.url("1mb.bin"), None, tmp_path, segments=1)
        await until(lambda: manager.get(job_id).downloaded > 0)
        assert manager.get(job_id).status == "running"
        manager.set_active_profile("Unlimited")
        start = time.monotonic()
        await drain(manager)
        assert time.monotonic() - start < 3
        assert manager.get(job_id).status == "done"
        with pytest.raises(ValueError):
            manager.set_active_profile("Missing")


async def test_profile_change_reaches_other_process(tmp_path):
    db = tmp_path / "jobs.db"
    async with Manager(db) as runner:
        other = Manager(db)
        other.set_active_profile("Work")
        await until(lambda: runner._queue.bucket.rate == MIB)


async def test_rule_profile_caps_only_matching_job(tmp_path, file_server):
    async with Manager(tmp_path / "jobs.db", interval=0.05) as manager:
        settings = manager.settings
        settings.profiles.append(SpeedProfile("Slow", 600 * 1024))
        settings.site_rules = [SiteRule(category="Archives", profile="Slow")]
        manager.save_settings(settings)
        job = manager.get(manager.add(file_server.url("1mb.bin"), None, tmp_path))
        assert job.speed_profile is None  # .bin is not an archive: no cap
        start = time.monotonic()
        await drain(manager)
        assert time.monotonic() - start < 3


async def test_schedule_holds_and_releases_queue(tmp_path, file_server):
    async with Manager(tmp_path / "jobs.db", interval=0.05) as manager:
        clock = [at(0, "12:00")]
        manager._queue.now = lambda: clock[0]
        settings = manager.settings
        settings.schedule = [ScheduleRule("22:00", "23:00")]
        manager.save_settings(settings)
        events = manager.subscribe_queue_events()
        job_id = manager.add(file_server.url("1mb.bin"), None, tmp_path)
        await until(lambda: events.qsize() > 0)
        assert events.get_nowait().kind == "schedule_off"
        await asyncio.sleep(0.5)
        assert manager.get(job_id).status == "queued"
        clock[0] = at(0, "22:30")
        await drain(manager)
        assert manager.get(job_id).status == "done"
        kinds = []
        while not events.empty():
            kinds.append(events.get_nowait().kind)
        assert kinds[0] == "schedule_on"
        assert manager.schedule_active(at(0, "22:30"))
        assert not manager.schedule_active(at(0, "23:30"))


async def test_queue_finished_event_carries_action(tmp_path, file_server):
    async with Manager(tmp_path / "jobs.db", interval=0.05) as manager:
        settings = manager.settings
        settings.on_queue_finish = "open_folder"
        manager.save_settings(settings)
        events = manager.subscribe_queue_events()
        for _ in range(2):
            manager.add(file_server.url("1mb.bin"), None, tmp_path, segments=1)
        event = await asyncio.wait_for(events.get(), 20)
        assert (event.kind, event.action) == ("finished", "open_folder")
        assert all(j.status == "done" for j in manager.list())
        await asyncio.sleep(0.5)
        assert events.empty()  # once per run, not repeatedly


async def test_no_finished_event_when_paused(tmp_path, file_server):
    file_server.delay = 0.05
    async with Manager(tmp_path / "jobs.db", interval=0.05) as manager:
        events = manager.subscribe_queue_events()
        job_id = manager.add(file_server.url("50mb.bin"), None, tmp_path)
        await until(lambda: manager.get(job_id).downloaded > 0)
        await manager.pause(job_id)
        await asyncio.sleep(0.5)
        assert events.empty()


def test_site_rule_may_name_the_unlimited_profile_without_a_profile_of_that_name():
    Settings(profiles=[], site_rules=[SiteRule(profile="Unlimited")]).validate()
