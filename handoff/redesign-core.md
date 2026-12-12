# Handoff: redesign-core (QOL features, non-UI)

**Status:** DONE
**Branch / last commit:** redesign-core (pushed to claude/project-thread-h9ayyt)
**Date:** 2026-12-12

## Finished goal
IDM-style manager with segmented, resumable downloads and a browser extension that detects playing media and sends it to the app. This phase adds the core of the QOL features; the desktop builder wires the GUI.

## What was done in this phase
Speed-limit profiles (shared token bucket), scheduler, site/category rules, clipboard URL helper, history search, typed settings. All in `grabbit/core`; the GUI is untouched.

## Python API (all on `grabbit.core.api.Manager` unless noted)
- `settings -> Settings` (copy); `save_settings(Settings)` (validates, ValueError if bad; applied live, also by other processes). `Settings` fields: `profiles[SpeedProfile(name, limit B/s, 0=unlimited)]`, `active_profile`, `schedule[ScheduleRule(start "HH:MM", end|None, days (0=Mon), enabled)]`, `on_queue_finish` (none|notify|open_folder|shutdown), `site_rules[SiteRule(host glob, category, folder, profile, max_segments)]` (first match wins), `takeover_min_bytes` (10 MiB), `theme` (auto|dark|light). Defaults: profiles Unlimited/Work 1 MiB/s/Night 5 MiB/s.
- `set_active_profile(name)` switches the global cap at runtime; `schedule_active(now=None)`; `grabbit.core.schedule.is_active(rules, now)` is the pure function.
- `subscribe_queue_events()` / `unsubscribe_queue_events(q)` yield `QueueEvent(kind, action)`: `finished` (action = on_queue_finish; GUI performs it), `schedule_on`, `schedule_off`. Separate from job `Event`s so existing consumers are unaffected.
- `add(...)`: `dest` and `segments` now default to None; site rules fill in what the caller omitted (explicit args win); `apply_rules=False` opts out; `rule_for(url)` previews the match.
- `search_history(text, site=, category=, status=, since=, until=, limit=, offset=) -> HistoryPage(items, total, offset, limit)` (done/failed jobs, newest first).
- `grabbit.core.clipboard.extract_urls(text)`, `is_downloadable(url)`, `downloadable_urls(text)`.

## How to verify
```
uv run ruff check .
uv run pytest -q tests/test_qol.py tests/test_queue.py tests/test_download.py
```

## Files / modules added or changed
- core/ratelimit.py, schedule.py, rules.py, settings.py, clipboard.py: new
- core/db.py: `speed_profile` column (added on open, backward compatible), `Database.search`
- core/queue.py: settings refresh each tick, schedule gate, QueueEvent, limiters passed to file engine
- core/segmenter.py: `limiters` argument on `download`
- core/api.py: API above; tests/test_qol.py

## Decisions made (and why)
- Settings are one JSON value under settings key `settings`; no schema change, old/new versions share a DB.
- Profile cap is global (active profile); a rule's profile adds a second shared cap for those jobs.
- Schedule: no enabled rules means always on; no `end` means until midnight; overnight windows belong to their start day.
- History date filters use `created_at` (no finished_at column exists).
- Throttling covers plain file downloads only; HLS/DASH and yt-dlp jobs are not capped.

## Known issues / tech debt
- Stream and yt-dlp jobs ignore speed profiles.
- Pre-existing: GUI tests cannot import PySide6 here (libEGL missing); test_streams yt-dlp tests need yt-dlp.

## What's next
- **Next phase:** desktop wiring. Rely on the API above.
- **Watch out for:** `max_jobs` and `cookies_from_browser` remain separate settings.

## Dependencies added
- None
