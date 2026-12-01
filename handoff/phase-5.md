# Handoff: Phase 5 (HLS / DASH + ffmpeg)

**Status:** DONE (not tried against a real website or in a desktop browser, see below)
**Branch / last commit:** phase-5 @ 250c0ab (code; this handoff is committed on top)
**Date:** 2026-12-01

## Finished goal (restated so a fresh session has the full picture)
An IDM-style desktop download manager (Linux first) with fast, segmented, resumable transfers,
plus an MV3 browser extension that detects playing media (mp4/webm/HLS/DASH) and sends it to the
app in one click. HLS/DASH end up as one playable mp4. DRM is detected and refused, never bypassed.

## What was done in this phase
- `grabbit/core/streams/`: HLS (master and media playlists, best or height-limited variant,
  separate audio, AES-128, init maps, byte ranges, discontinuities) and DASH (SegmentTemplate,
  SegmentList, single BaseURL file, periods; best video + audio), muxed to mp4 with `-c copy`
- Parts are fetched in parallel with retries; finished parts are kept, so pause/resume and
  restarts continue where they stopped
- DRM fails the job with "Protected (DRM) content can't be downloaded"
- New job kinds `stream` and `ytdlp`; the GUI and CLI show segment progress; CLI `--max-height`
- yt-dlp fallback: GUI button "Use yt-dlp" (Ctrl+Y) on a failed stream whose page is known
- The app accepts `hls`/`dash` from the extension, which now also sends `page_url`
- Branched from `main` at f30484b

## How to verify
Needs `ffmpeg`, `ffprobe` and `yt-dlp` on PATH (the tests use the real programs).
```
make lint && make test         # ruff clean, 242 passed (about 2.5 min)
node --test extension/tests/   # 21 pass
```
Acceptance: `tests/test_streams.py` runs ffprobe on every output (mp4 container, expected
streams, duration about 4 s, full decode) and checks that only the final file is left.
It covers plain HLS, AES-128, separate audio, DASH, DRM refusal and resume mid-stream.
A throwaway script also downloaded each HLS/DASH fixture with the real CLI: all gave mp4 of
4.00 to 4.04 s, and a SAMPLE-AES playlist failed with the DRM message.

**Not tried:** any real website, the extension in a real browser with a stream, a visible window,
large or long streams.

## Files / modules added or changed
- `grabbit/core/streams/base.py`: shared types, errors, variant choice, output name
- `grabbit/core/streams/hls.py`, `dash.py`: manifest parsers and DRM checks
- `grabbit/core/streams/download.py`: `download_stream` (plan, parts, keys, resume, progress)
- `grabbit/core/streams/mux.py`: ffmpeg discovery and muxing
- `grabbit/core/streams/ytdlp.py`: `usable`, `download_ytdlp`
- `grabbit/core/{api,db,queue,segmenter,probe,osutil}.py`: kinds, new columns, dispatch,
  `can_use_ytdlp` / `use_ytdlp`, `reserve`, `parts_dir`, `scoped`, `safe_name`, `kill_group`
- `grabbit/core/__main__.py`, `grabbit/app/{window,service,ipc_server}.py`: wiring and display
- `extension/bridge.js`: `page_url` for streams
- `tests/media.py` (fixtures made with ffmpeg), `test_streams.py`, `test_manifests.py`; updated
  `conftest.py`, `test_ipc.py`, `test_gui.py`, `test_cli.py`, `extension/tests/bridge.test.js`

## Decisions made (and why)
- `jobs` got `kind`, `max_height`, `page_url`; older databases are migrated with `ALTER TABLE`.
- For `stream` jobs `size` and `downloaded` count segments. `ytdlp` jobs count bytes.
- `Manager.add` picks `stream` for URLs ending in `.m3u8`/`.mpd`; the extension states it.
- Output is always `.mp4`. Parts live in `<file>.parts/`, removed when the job ends.
- Resume reuses parts only if the plan is unchanged. Host and query are ignored in that check
  when paths are unique, because signed URLs change between visits.
- Cookies and credentials are only sent where the manifest URL's origin would send them.
- DRM means: any HLS key other than AES-128 with the identity format, `skd:` URIs, any DASH
  `ContentProtection`, or an `encv`/`enca` track in the first part. All of `ContentProtection`
  is refused, including ClearKey.
- Live streams (no `EXT-X-ENDLIST`, dynamic MPD) are refused.
- ffmpeg only reads local files, with protocol and format whitelists. DASH with a DTD is refused.
- `GRABBIT_FFMPEG` overrides the ffmpeg binary.
- yt-dlp runs only when the user asks, never for DRM, with `--ignore-config` and
  `--no-allow-unplayable-formats`. It gets User-Agent and Referer but **no cookies**: they were
  captured for the media server, and a command line is visible to other users.
- `--max-height` is CLI/API only. No GUI control (no UI redesign in this phase).

## Known issues / tech debt
- Pages that need a login will usually fail in the yt-dlp fallback (no cookies).
- Once switched to yt-dlp a job stays `ytdlp`; to retry the manifest, add it again.
- If Grabbit is killed outright, a running yt-dlp (and its ffmpeg) keeps going; resuming the job
  then could run two in the same folder.
- Streams in several parts need disk space for about two or three copies while muxing.
- DASH periods that change which tracks exist, and `SegmentBase` multi-file layouts beyond a
  single file, are not supported. Subtitles are ignored. One audio track is picked.
- Stream jobs have no byte size, and the ETA is based on segments.

## What's next
- **Next phase:** 6 (polish, packaging, end to end)
- **Prerequisites it can rely on:** `Manager.add(url, headers, dest, kind=, max_height=,
  page_url=)`, `Event.kind`, the host `add` message with `kind` `hls`/`dash` and `page_url`,
  and `tests/media.build(folder)` for stream fixtures in `scripts/e2e.sh`.
- **Watch out for:** packaging must require or bundle `ffmpeg`/`ffprobe` (yt-dlp optional) and
  include `cryptography`. The README should list the limits above. Notifications and "Open file"
  must handle both `stream` and `ytdlp` jobs.

## Dependencies added
- `cryptography` (AES-128 segment decryption; pulls in `cffi` and `pycparser`).
- Runtime programs: `ffmpeg` and `ffprobe` for streams; `yt-dlp` optional.
