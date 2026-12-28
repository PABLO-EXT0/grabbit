"""Which downloads the window shows, and in what order. Mirrors the Android app's JobList.kt."""

import os
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import lru_cache
from urllib.parse import urlsplit

from grabbit.core.api import Job
from grabbit.core.categories import EXTENSIONS, category
from grabbit.core.probe import filename_from
from grabbit.core.streams import output_name

STATUSES = {
    "all": None,
    "active": {"running", "queued", "paused"},
    "done": {"done"},
    "failed": {"failed", "cancelled"},
}
TYPES = tuple(EXTENSIONS) + ("Other",)
SORTS = ("added", "name", "size", "queue")  # queue: the order they will start
_ACTIVE_RANK = {"running": 0, "queued": 1, "paused": 2}


@dataclass(frozen=True)
class View:
    status: str = "all"
    type: str = ""  # empty: every type
    site: str = ""
    search: str = ""
    sort: str = "added"
    ascending: bool = False
    active_first: bool = True


def name(job: Job) -> str:
    """The file name, or the best guess at it while there is none."""
    if job.path:
        return job.path.name
    if job.kind == "torrent":
        return job.title or "Torrent"
    if job.dest.endswith(os.sep) or os.path.isdir(job.dest):
        guess_file = job.kind in ("file", "link")
        return _guess(job.url, guess_file)
    return os.path.basename(job.dest)


def site_of(job: Job) -> str:
    """The host the download came from, preferring the page it was found on."""
    url = job.page_url if (job.page_url or "").startswith("http") else job.url
    return _host(url)


@lru_cache(maxsize=65536)  # asked for every job at every refresh
def _guess(url: str, file: bool) -> str:
    return filename_from(None, url) if file else output_name(url)


@lru_cache(maxsize=65536)
def _host(url: str) -> str:
    try:
        host = urlsplit(url).hostname or ""
    except ValueError:  # e.g. a broken IPv6 address
        return ""
    return host.removeprefix("www.")


def type_of(job: Job) -> str:
    if job.status == "done" and job.path:
        return category(job.path.name)
    if job.kind in ("stream", "ytdlp"):
        return "Audio" if job.max_height == 0 else "Video"
    return category(name(job))


def matches(job: Job, view: View, *, status: bool = True) -> bool:
    """Whether the filters show this job; `status=False` leaves the status chip out."""
    if status and (wanted := STATUSES[view.status]) and job.status not in wanted:
        return False
    if view.type and type_of(job) != view.type:
        return False
    if view.site and site_of(job) != view.site:
        return False
    needle = view.search.strip().casefold()
    return not needle or any(
        needle in text.casefold() for text in (name(job), job.url, job.page_url or "")
    )


def counts(jobs: list[Job], view: View) -> dict[str, int]:
    """How many jobs each status chip would show."""
    seen = [job.status for job in jobs if matches(job, view, status=False)]
    return {
        key: len(seen) if wanted is None else sum(status in wanted for status in seen)
        for key, wanted in STATUSES.items()
    }


def arrange(jobs: list[Job], view: View) -> list[Job]:
    """All jobs in the order the table shows them."""
    keys = {
        "added": lambda job: (job.created_at, job.id),
        "queue": lambda job: (-job.priority, job.id),
        "name": lambda job: (name(job).casefold(), job.id),
        # A stream counts segments, not bytes.
        "size": lambda job: (0 if job.kind == "stream" else job.size or 0, job.id),
    }
    reverse = not view.ascending and view.sort != "queue"
    ordered = sorted(jobs, key=keys[view.sort], reverse=reverse)
    if view.active_first:
        ranks = _ACTIVE_RANK
        if view.sort == "queue":  # a paused download keeps its place in the line
            ranks = _ACTIVE_RANK | {"paused": _ACTIVE_RANK["queued"]}
        ordered.sort(key=lambda job: ranks.get(job.status, 3))  # stable
    return ordered


def added_text(created_at: str, now: datetime | None = None) -> str:
    """ "Today", "Yesterday" or the date, in local time, of a database timestamp."""
    try:
        when = datetime.strptime(created_at, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
    except ValueError:
        return ""
    day, today = when.astimezone().date(), (now or datetime.now(UTC)).astimezone().date()
    if (age := (today - day).days) in (0, 1):
        return "Today" if age == 0 else "Yesterday"
    return f"{day:%b} {day.day}" + ("" if day.year == today.year else f", {day.year}")


_LINK = re.compile(r"https?://[^\s<>\"]+", re.IGNORECASE)
_BARE = re.compile(r"[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}(/\S*)?")


def extract_links(text: str) -> list[str]:
    """The web addresses in pasted text, each once. A line that is only a host gets https."""
    if _LINK.fullmatch(whole := text.strip()):
        return [whole]  # one pasted address stays exactly as it is
    found = []
    for line in text.splitlines():
        links = [link.rstrip(".,)]';") for link in _LINK.findall(line)]
        if not links and _BARE.fullmatch(bare := line.strip()):
            links = [f"https://{bare}"]
        found += links
    return list(dict.fromkeys(found))
