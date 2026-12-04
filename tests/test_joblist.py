"""Filtering, sorting and pasted links: no Qt."""

import os
from datetime import UTC, datetime
from pathlib import Path

from grabbit.app import joblist
from grabbit.app.joblist import View
from grabbit.core.api import Job


def job(id, url="http://example.test/a.mp4", status="done", **fields):
    base = {
        "headers": {},
        "dest": "downloads" + os.sep,
        "segments": 1,
        "path": None,
        "size": None,
        "downloaded": 0,
        "etag": None,
        "last_modified": None,
        "error": None,
        "created_at": f"2026-12-0{id}T12:00:00Z",
        "kind": "file",
        "max_height": None,
        "page_url": None,
        "categorize": 0,
    }
    return Job(id=id, url=url, status=status, **{**base, **fields})


JOBS = [
    job(1, "http://www.one.test/Talk.mp4", size=30),
    job(2, "http://two.test/notes.pdf", "running", size=10),
    job(3, "http://cdn.test/x.m3u8", "failed", kind="stream", page_url="https://two.test/page"),
    job(4, "http://user@One.test:8000/song.mp3?x=1", "paused", size=20),
]


def ids(jobs):
    return [j.id for j in jobs]


def shown(view):
    return [j.id for j in JOBS if joblist.matches(j, view)]


def test_filters():
    assert shown(View()) == [1, 2, 3, 4]
    assert shown(View(status="active")) == [2, 4]
    assert shown(View(status="failed")) == [3]
    assert shown(View(type="Video")) == [1, 3]
    assert shown(View(site="two.test")) == [2, 3]  # the page counts for a stream
    assert shown(View(site="one.test")) == [1, 4]
    assert shown(View(search=" talk ")) == [1]
    assert shown(View(search="/page")) == [3]


def test_counts_ignore_the_chosen_chip_but_not_the_other_filters():
    view = View(status="done", site="two.test")
    assert joblist.counts(JOBS, view) == {"all": 2, "active": 1, "done": 0, "failed": 1}


def test_type_of():
    assert joblist.type_of(job(1, path=Path("/d/a.zip"))) == "Archives"
    assert joblist.type_of(job(1, status="queued", kind="ytdlp", max_height=0)) == "Audio"
    assert joblist.type_of(job(1, "http://a.test/x.iso", "queued", kind="link")) == "Archives"


def test_order():
    assert ids(joblist.arrange(JOBS, View())) == [2, 4, 3, 1]
    assert ids(joblist.arrange(JOBS, View(active_first=False))) == [4, 3, 2, 1]
    plain = View(sort="size", ascending=True, active_first=False)
    assert ids(joblist.arrange(JOBS, plain)) == [3, 2, 4, 1]
    byname = View(sort="name", ascending=True, active_first=False)
    assert ids(joblist.arrange(JOBS, byname)) == [2, 4, 1, 3]  # notes, song, Talk, x


def test_added_text():
    now = datetime(2026, 12, 4, 12, tzinfo=UTC)
    assert joblist.added_text("2026-12-04T11:00:00Z", now) == "Today"
    assert joblist.added_text("2026-12-03T12:00:00Z", now) == "Yesterday"
    assert joblist.added_text("2026-11-02T12:00:00Z", now) == "Nov 2"
    assert joblist.added_text("2025-11-02T12:00:00Z", now) == "Nov 2, 2025"
    assert joblist.added_text("garbage", now) == ""


def test_extract_links():
    text = "see (http://a.test/1.mp4), http://a.test/2\nb.test/page\nnot a link\nhttp://a.test/2."
    assert joblist.extract_links(text) == [
        "http://a.test/1.mp4",
        "http://a.test/2",
        "https://b.test/page",
    ]
    assert joblist.extract_links("ftp://x/y\nhello world") == []
