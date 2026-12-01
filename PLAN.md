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
- Play a video on a normal site → extension shows it → click → appears in the app → downloads → playable file on disk.
- HLS and DASH (non-DRM) end up as a single playable mp4.
- Pause/resume survives app restart.
- `pytest` green on `main`; README explains install of app + extension + native host.
- DRM streams are detected and refused with a clear message.
