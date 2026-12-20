# Handoff: rate-limit pacing

**Status:** PARTIAL (desktop core + extension done; Android not touched)
**Branch / last commit:** claude/project-thread-1r0p3z
**Date:** 2026-12-20

## Finished goal (restated so a fresh session has the full picture)
An IDM-style download manager (segmented, resumable) with a browser extension that detects media and sends it to the app. This work makes big batches gentler on sites so they rate-limit less.

## What was done in this phase
- `core/pacing.py` (new): `HostPacer`, one independent state per host: steady gap with +-30% jitter (injectable `rng`), gap doubled on 429/403 and x1.5 on slow replies (reply > 4x the host's running average and >= 1 s), per-host concurrency 1 while widened, Retry-After honoured, gap decays by half of its excess after 5 good replies in a row.
- `core/queue.py`: pacer used in `_claim` (file downloads are now host-paced and capped), `_site_ready`, `links_wanted` (one link asked at a time for a backed-off host), `site_limited`. Reply time = time to first byte of a download and time to a delivered link. yt-dlp limits (SITE_JOBS, site_gap) are now per site and jittered.
- `core/pagelinks.py`: 429 now retries 4 times (Retry-After, else 2/4/8 s with jitter); page pause jittered.
- Cookies: `core/cookiefile.py` parses Netscape cookies.txt. Setting `cookies_file` (`Manager.cookies_file`, GUI: Settings > Sign-in cookies.txt). Used for downloads (only the job's own host; a Cookie header sent by the browser wins), the KVS listing and yt-dlp (`--cookies` on a private copy). Values are never logged.
- `Manager.pace_gap` (DB setting, default 0 = no extra spacing, so default behaviour is unchanged apart from jitter on existing gaps). No GUI for it yet.
- Extension: `createPacers` in `kvs.js` used by `runBatch`, `sendAll`, `queueAll` and the link loop (`links.js`, wired in `background.js`). Retry-After is waited out, gaps jittered, links still resolved right before each send. Lazy links already existed (`needs_link`, `queueAll`); expired links re-resolve (LINK_TRIES / runBatch retry).

## How to verify
```
uv run pytest tests/test_ratelimit_sites.py tests/test_cookiefile.py tests/test_pagelinks.py tests/test_queue.py
node --test extension/tests/*.test.js
uv run ruff check . && uv run ruff format --check .
```
GUI tests (PySide6) could not run in the authoring sandbox (libEGL missing); run them in CI.

## Files / modules added or changed
- grabbit/core/pacing.py, cookiefile.py (new); queue.py, api.py, pagelinks.py, playlist.py, streams/firefox.py, streams/ytdlp.py, app/dialogs.py, app/playlist_dialog.py
- extension/kvs.js, links.js, background.js
- tests: test_ratelimit_sites.py, test_cookiefile.py (new), test_pagelinks.py, test_queue.py, extension/tests/pacing.test.js (new), batch.test.js, links.test.js

## Decisions made (and why)
- Base gap defaults to 0 so nothing slows down until a site pushes back.
- yt-dlp gets a temp copy of cookies.txt because yt-dlp rewrites the file it is given.
- The pacer lives in memory only (like the existing cooldown).

## Known issues / tech debt
- Android (InBrowser.kt, SpacedGate.kt) still has no jitter/adaptive gap or cookies.txt.
- tests/test_host.py::test_add_starts_the_real_app_which_downloads fails before and after this change in the sandbox (needs the GUI libs).
- No GUI control for `pace_gap`.

## What's next
- **Next phase:** Android parity, optional pace-gap setting in the GUI.
- **Prerequisites it can rely on:** `HostPacer`, `CookieJar`, `GrabbitKVS.createPacers`.
- **Watch out for:** tests that assert exact gaps must inject `rng`/`rand` (0.5 = no jitter).

## Dependencies added
- None.
