# Grabbit: final handoff

**Date:** 2026-12-01. **Branch:** `main`, phase 6 merged and tagged `phase-6-done`.

## What there is
A Linux download manager (segmented, resumable, HLS/DASH to mp4, optional yt-dlp), a PySide6
app with tray and notifications, a native messaging host, and an MV3 extension for Firefox and
Chromium browsers. Install and use: `README.md`. Details per phase: `handoff/phase-*.md`.

## Definition of done
| Item | State | Evidence |
|---|---|---|
| Play video → extension → app → playable file | done | `handoff/desktop-test.md`: public w3.org page, visible desktop, Firefox, installed build (clicks driven by script) |
| HLS and DASH become one playable mp4 | done | `tests/test_streams.py`, `scripts/e2e.sh` |
| Pause/resume survives restart | done | `tests/test_queue.py` restart tests, `test_resume_after_kill` |
| pytest green on main; README covers install | done | on merged `main`: lint, 288 pytest, 26 node tests, `scripts/e2e.sh`; README written |
| DRM refused with a clear message | done | `tests/test_streams.py` `*drm*` |

## Real-desktop test
Done 2026-12-01: every tried item passed (`handoff/desktop-test.md`). Not tried: Chrome,
Chromium, Brave, loading the add-on through `about:debugging`, launcher click, take-over when
Firefox finishes before a save location is chosen. Observed: noisy popup on HLS/DASH pages;
slow tail on one 416 MB download.

## Known limits
No DRM, no live streams, no subtitles. Unsigned extension (temporary in Firefox). Cookies stay
with a job until it is removed. Full list: `handoff/phase-6.md`.
