# Grabbit: final handoff

**Date:** 2026-12-01. **Branch:** `main`, phase 6 merged and tagged `phase-6-done`.

## What there is
A Linux download manager (segmented, resumable, HLS/DASH to mp4, optional yt-dlp), a PySide6
app with tray and notifications, a native messaging host, and an MV3 extension for Firefox and
Chromium browsers. Install and use: `README.md`. Details per phase: `handoff/phase-*.md`.

## Definition of done
| Item | State | Evidence |
|---|---|---|
| Play video → extension → app → playable file | open | headless Firefox against a local page only (`tests.firefox_e2e`); no real site, no visible desktop |
| HLS and DASH become one playable mp4 | done | `tests/test_streams.py`, `scripts/e2e.sh` |
| Pause/resume survives restart | done | `tests/test_queue.py` restart tests, `test_resume_after_kill` |
| pytest green on main; README covers install | done | on merged `main`: lint, 288 pytest, 26 node tests, `scripts/e2e.sh`; README written |
| DRM refused with a clear message | done | `tests/test_streams.py` `*drm*` |

## Checks to run after the merge, on the real desktop
1. `make lint && make test && node --test extension/tests/ && scripts/e2e.sh` on `main`.
2. `scripts/package.sh`, then `scripts/install.sh` (writes into the real home folder).
3. Firefox: `about:debugging` → Load Temporary Add-on →
   `~/.local/share/grabbit/extension/manifest.json`.
4. A normal, non-DRM video page: toolbar popup and the button over the video; play the file.
5. Take over a download over 10 MB, once with Firefox set to ask where to save.
6. Tray icon, close to tray, Quit, finish/fail notifications, Open file, Open folder.
7. Optional: Chrome, Chromium or Brave.

## Known limits
No DRM, no live streams, no subtitles. Unsigned extension (temporary in Firefox). Cookies stay
with a job until it is removed. Full list: `handoff/phase-6.md`.
