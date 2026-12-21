"""SQLite persistence for jobs, segment offsets and settings."""

from __future__ import annotations

import json
import os
import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import unquote, urlsplit

from .categories import category

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    url TEXT NOT NULL,
    headers TEXT NOT NULL,
    dest TEXT NOT NULL,              -- what the user asked for: a file or a directory
    segments INTEGER NOT NULL,
    status TEXT NOT NULL DEFAULT 'queued',
    path TEXT,                       -- final file, chosen on first run
    size INTEGER,
    downloaded INTEGER NOT NULL DEFAULT 0,
    etag TEXT,
    last_modified TEXT,
    error TEXT,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
    -- later columns are listed in ADDED_COLUMNS
);
CREATE TABLE IF NOT EXISTS segments (
    job_id INTEGER NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
    idx INTEGER NOT NULL,
    start INTEGER NOT NULL,
    stop INTEGER,                    -- exclusive; NULL when the size is unknown
    done INTEGER NOT NULL,
    PRIMARY KEY (job_id, idx)
);
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS finished_videos (
    page_key TEXT PRIMARY KEY,
    finished_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
"""
# Columns added after the first release; databases from before get them on open.
ADDED_COLUMNS = {
    "kind": "TEXT NOT NULL DEFAULT 'file'",  # file, stream or ytdlp
    "max_height": "INTEGER",  # streams: best variant no taller than this
    "page_url": "TEXT",  # the web page the media was found on, for the yt-dlp fallback
    "categorize": "INTEGER NOT NULL DEFAULT 0",  # sort into a subfolder by file type
    "title": "TEXT",  # the page's title: a fallback name for a yt-dlp page download
    "speed_profile": "TEXT",  # a profile's name, from a site rule: an extra cap for this job
    "compressed_from": "INTEGER",  # size before a later compression; NULL or 0: never compressed
    "compress_preset": "TEXT",  # preset for a queued Compress-tab job; NULL: the tab's preset
    "dedupe": "INTEGER NOT NULL DEFAULT 0",  # added with dedupe: its page is remembered once done
    # '' a normal job; 'need' waits for the browser to send the file's link, 'asked' the browser
    # was asked for it, 'have' the browser's link is attached (it may expire: back to 'need')
    "link_state": "TEXT NOT NULL DEFAULT ''",
    "link_tries": "INTEGER NOT NULL DEFAULT 0",  # how many links of this job stopped working
}


@dataclass
class Job:
    id: int
    url: str
    headers: dict[str, str]
    dest: str
    segments: int
    status: str
    path: Path | None
    size: int | None
    downloaded: int
    etag: str | None
    last_modified: str | None
    error: str | None
    created_at: str
    kind: str  # for streams, size and downloaded count segments instead of bytes
    max_height: int | None
    page_url: str | None
    categorize: int
    title: str | None = None
    speed_profile: str | None = None
    compressed_from: int | None = None
    dedupe: int = 0
    link_state: str = ""
    link_tries: int = 0
    compress_preset: str | None = None


@dataclass
class Segment:
    start: int
    stop: int | None
    done: int = 0

    @property
    def complete(self) -> bool:
        return self.stop is not None and self.done >= self.stop - self.start


class Database:
    def __init__(self, path: Path):
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        # Job headers hold cookies, so the file is private; SQLite's WAL files inherit the mode.
        os.close(os.open(path, os.O_CREAT | os.O_RDWR, 0o600))
        self._db = sqlite3.connect(path, timeout=30, isolation_level=None)
        self._db.row_factory = sqlite3.Row
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.execute("PRAGMA foreign_keys=ON")
        self._db.execute("PRAGMA secure_delete=ON")  # a removed job's cookies are overwritten
        fresh = (
            self._db.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='finished_videos'"
            ).fetchone()
            is None
        )
        self._db.executescript(SCHEMA)
        self._db.create_function("host_of", 1, _host_of, deterministic=True)
        self._db.create_function("category_of", 1, _category_of, deterministic=True)
        with self.transaction():
            have = {row["name"] for row in self._db.execute("PRAGMA table_info(jobs)")}
            for name, definition in ADDED_COLUMNS.items():
                if name not in have:
                    self._db.execute(f"ALTER TABLE jobs ADD COLUMN {name} {definition}")
            if fresh:  # finished_videos is new: remember what earlier jobs already downloaded
                self._backfill_finished()

    @contextmanager
    def transaction(self):
        """Write transaction, exclusive against other processes. Not re-entrant."""
        self._db.execute("BEGIN IMMEDIATE")
        try:
            yield
        except BaseException:
            self._db.execute("ROLLBACK")
            raise
        self._db.execute("COMMIT")

    def add(
        self,
        url: str,
        headers: dict[str, str],
        dest: str,
        segments: int,
        kind: str = "file",
        max_height: int | None = None,
        page_url: str | None = None,
        categorize: bool = False,
        title: str | None = None,
        speed_profile: str | None = None,
        dedupe: bool = False,
        needs_link: bool = False,
    ) -> int:
        return self._db.execute(
            "INSERT INTO jobs (url, headers, dest, segments, kind, max_height, page_url,"
            " categorize, title, speed_profile, dedupe, link_state)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                url,
                json.dumps(headers),
                dest,
                segments,
                kind,
                max_height,
                page_url,
                categorize,
                title,
                speed_profile,
                int(dedupe),
                "need" if needs_link else "",
            ),
        ).lastrowid

    def get(self, job_id: int) -> Job:
        row = self._db.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
        if row is None:
            raise KeyError(f"no job {job_id}")
        return _job(row)

    def list(self, status: str | None = None) -> list[Job]:
        rows = self._db.execute(
            "SELECT * FROM jobs WHERE ?1 IS NULL OR status = ?1 ORDER BY id", (status,)
        )
        return [_job(row) for row in rows]

    def search(
        self,
        *,
        text: str = "",
        site: str = "",
        category: str = "",
        statuses: tuple[str, ...] = ("done", "failed"),
        since: str | None = None,
        until: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[Job], int]:
        """Jobs matching all given filters, newest first, and the total before paging.

        `text` is searched in the address, file name, title and error (case-insensitive);
        `site` is a host, matching its subdomains too; `since`/`until` bound `created_at`
        (ISO dates or timestamps, `until` inclusive for a bare date).
        """
        marks = ",".join("?" * len(statuses))
        where, args = [f"status IN ({marks})"], list(statuses)
        if text:
            where.append(
                "("
                + " OR ".join(
                    f"lower(coalesce({c}, '')) LIKE ? ESCAPE '\\'"
                    for c in ("url", "path", "title", "error")
                )
                + ")"
            )
            args += ["%" + _escape(text.lower()) + "%"] * 4
        if site:
            site = site.lower().strip().removeprefix("www.")
            where.append("(host_of(url) = ? OR host_of(url) LIKE ? ESCAPE '\\')")
            args += [site, "%." + _escape(site)]
        if category:
            where.append("category_of(coalesce(path, url)) = ?")
            args.append(category.lower())
        if since:
            where.append("created_at >= ?")
            args.append(_iso(since))
        if until:
            where.append("created_at < ?" if len(until) == 10 else "created_at <= ?")
            args.append(_iso(until, end=True))
        clause = " AND ".join(where)
        total = self._db.execute(f"SELECT count(*) FROM jobs WHERE {clause}", args).fetchone()[0]
        rows = self._db.execute(
            f"SELECT * FROM jobs WHERE {clause} ORDER BY created_at DESC, id DESC LIMIT ? OFFSET ?",
            [*args, max(0, limit), max(0, offset)],
        )
        return [_job(row) for row in rows], total

    def update(self, job_id: int, *, only_if: str | None = None, **fields) -> None:
        """Set columns; with `only_if`, only while the job still has that status."""
        if "path" in fields and fields["path"] is not None:
            fields["path"] = str(fields["path"])
        columns = ", ".join(f"{name} = ?" for name in fields)  # names come from our own code
        query = f"UPDATE jobs SET {columns} WHERE id = ?"
        values = [*fields.values(), job_id]
        if only_if:
            query += " AND status = ?"
            values.append(only_if)
        self._db.execute(query, values)

    def delete(self, job_id: int) -> None:
        """Forget a job, its segments and its headers."""
        self._db.execute("DELETE FROM jobs WHERE id = ?", (job_id,))
        # The write-ahead log still holds older copies of the row until it is emptied.
        self._db.execute("PRAGMA wal_checkpoint(TRUNCATE)")

    def claimed_paths(self, excluding: int) -> set[str]:
        """Destination files that other unfinished jobs will write to."""
        rows = self._db.execute(
            "SELECT path FROM jobs WHERE id != ? AND path IS NOT NULL"
            " AND status NOT IN ('done', 'cancelled')",
            (excluding,),
        )
        return {row["path"] for row in rows}

    def segments(self, job_id: int) -> list[Segment]:
        rows = self._db.execute(
            "SELECT start, stop, done FROM segments WHERE job_id = ? ORDER BY idx", (job_id,)
        )
        return [Segment(**row) for row in rows]

    def save_segments(self, job_id: int, segments: list[Segment]) -> None:
        """Replace the job's segments (an empty list clears them) and its byte count."""
        with self.transaction():
            self._db.execute("DELETE FROM segments WHERE job_id = ?", (job_id,))
            self._db.executemany(
                "INSERT INTO segments VALUES (?, ?, ?, ?, ?)",
                [(job_id, i, s.start, s.stop, s.done) for i, s in enumerate(segments)],
            )
            self.update(job_id, downloaded=sum(s.done for s in segments))

    def setting(self, key: str, default: str) -> str:
        row = self._db.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else default

    def set_setting(self, key: str, value: str) -> None:
        self._db.execute("INSERT OR REPLACE INTO settings VALUES (?, ?)", (key, value))

    def _backfill_finished(self) -> None:
        rows = self._db.execute(
            "SELECT page_url FROM jobs WHERE status = 'done' AND page_url IS NOT NULL"
        ).fetchall()
        for row in rows:
            if key := page_key(row["page_url"]):
                self._db.execute(
                    "INSERT OR IGNORE INTO finished_videos (page_key) VALUES (?)", (key,)
                )

    def mark_finished(self, page_url: str | None) -> None:
        """Remember that the video on this page was downloaded (survives removing the job)."""
        if key := page_key(page_url):
            self._db.execute("INSERT OR REPLACE INTO finished_videos (page_key) VALUES (?)", (key,))

    def is_finished(self, page_url: str | None) -> bool:
        key = page_key(page_url)
        return bool(key) and (
            self._db.execute("SELECT 1 FROM finished_videos WHERE page_key = ?", (key,)).fetchone()
            is not None
        )

    def close(self) -> None:
        self._db.close()


def page_key(url: str | None) -> str:
    """A stable key for a video's page: no scheme or fragment. A `video=` parameter is the whole
    query; without one the full query stays (it may name the video, e.g. ?id=7)."""
    if not url:
        return ""
    parts = urlsplit(url.strip())
    if not parts.netloc:
        return ""
    keep = [unquote(p) for p in parts.query.split("&") if p.startswith("video=")]
    path = unquote(parts.path).rstrip("/")
    query = f"?{keep[0]}" if keep else (f"?{parts.query}" if parts.query else "")
    return f"{(parts.hostname or '').lower()}{path}{query}"


def _job(row: sqlite3.Row) -> Job:
    fields = dict(row)
    fields["headers"] = json.loads(fields["headers"])
    fields["path"] = Path(fields["path"]) if fields["path"] else None
    return Job(**fields)


def _host_of(url: str | None) -> str:
    try:
        host = urlsplit(url or "").hostname or ""
    except ValueError:
        return ""
    return host.lower().removeprefix("www.")


def _category_of(name: str | None) -> str:
    return category(urlsplit(name or "").path if "://" in (name or "") else name or "").lower()


def _iso(value: str, end: bool = False) -> str:
    """A bare date becomes a timestamp; for `end`, the start of the following day."""
    if len(value) == 10:
        day = date.fromisoformat(value) + timedelta(days=1 if end else 0)
        return day.isoformat() + "T00:00:00Z"
    return value


def _escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
