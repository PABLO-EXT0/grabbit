# Phase 5: HLS / DASH + ffmpeg
**Goal:** Streaming media detected by the extension downloads into one playable mp4.

## Tasks (grabbit/core/streams/)
- `hls.py`: parse master playlist → choose best variant (default highest bandwidth; allow override) → parse media playlist → download segments with the existing parallel machinery (retry, resume at segment level) → decrypt AES-128 (`EXT-X-KEY` METHOD=AES-128, key fetch with forwarded headers) → concat via ffmpeg to mp4 (`-c copy`)
- `dash.py`: parse `.mpd` (SegmentTemplate/SegmentList/BaseURL), pick best video + audio representation, download both, mux with ffmpeg
- Separate audio/video HLS renditions (`EXT-X-MEDIA`) merged too
- **DRM detection:** `SAMPLE-AES`, `skd://`, Widevine/PlayReady `ContentProtection` → fail the job with state `failed` and message "Protected (DRM) content can't be downloaded". Do NOT attempt to bypass.
- `ffmpeg` discovery + clear error if missing
- Job kind `stream` in queue/DB; progress = segments done / total, shown in GUI
- Optional fallback: if manifest handling fails and `yt-dlp` is installed, offer to hand the page URL to yt-dlp
- Fixtures: generate tiny HLS/DASH test streams with ffmpeg in test setup and serve from the local test server

## Acceptance
```
make test   # HLS plain, HLS AES-128, HLS separate audio, DASH, DRM refused, resume mid-stream
ffprobe on each test output → valid mp4 with expected duration
```

## Out of scope
UI redesign, packaging.
