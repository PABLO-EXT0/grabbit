# PLAN: Grabbit

## Architecture
```
 Browser tab ──► Extension (MV3 service worker)
                  - webRequest.onHeadersReceived (observe only)
                  - flags video/*, audio/*, .m3u8, .mpd, big octet-stream
                  - captures URL + Referer + UA + cookies + page title
                  - popup list + floating "Download" button (content script)
                        │  Native Messaging (stdin/stdout, JSON)
                        ▼
                  Native host (host/)  ──local IPC (unix socket + token)──►  App (GUI + core)
                                                                              - queue (SQLite)
                                                                              - segmented downloader
                                                                              - HLS/DASH + ffmpeg
```

## Phases
| # | Phase | Depends on | Parallel? |
|---|-------|-----------|-----------|
| 0 | Bootstrap repo & tooling | none | no |
| 1 | Core segmented downloader + queue + CLI | 0 | no |
| 2 | GUI (PySide6) | 1 | yes, with 3 |
| 3 | Extension: media detection | 0 | yes, with 2 |
| 4 | Native messaging bridge + IPC | 1, 2, 3 | no |
| 5 | HLS/DASH + ffmpeg (+ yt-dlp fallback) | 1, 4 | no |
| 6 | Polish, packaging, e2e, README | all | no |

## Definition of done (whole project)
Ticked only where there is evidence (phase 6, branch `phase-6`; see `handoff/FINAL.md`).

- [x] Play a video on a normal site → extension shows it → click → appears in the app → downloads → playable file on disk.
  - Passed on the visible desktop, Firefox 161, installed build, public w3.org video page
    (`handoff/desktop-test.md`). Clicks were driven by WebDriver/script. Also
    `uv run python -m tests.firefox_e2e`.
- [x] HLS and DASH (non-DRM) end up as a single playable mp4.
  - `tests/test_streams.py` (ffprobe and full decode), `scripts/e2e.sh`, `tests.firefox_e2e`.
- [x] Pause/resume survives app restart.
  - `test_a_paused_job_survives_a_restart_and_resumes`, `test_resume_after_kill`,
    `test_close_leaves_jobs_queued_for_next_start`.
- [x] `pytest` green on `main`; README explains install of app + extension + native host.
  - `README.md` has all three; 288 tests passed on `main` after the phase 6 merge.
- [x] DRM streams are detected and refused with a clear message.
  - `tests/test_streams.py` (`*drm*`): "Protected (DRM) content can't be downloaded".
