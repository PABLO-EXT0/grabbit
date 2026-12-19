# Handoff: compress-after-download

**Status:** DONE (Android not compiled locally)
**Branch / last commit:** claude/project-thread-mbuwjk
**Date:** 2026-12-19

## Finished goal
IDM-style manager with segmented downloads and a browser extension that detects playing media and sends it to the app.

## What was done
- Setting `compress` (desktop Settings) / `CompressMode` (Android): off | light | balanced | small (default off). Desktop CRF 24/28/32 (x264 fallback 23/26/29); Android bits-per-pixel presets.
- Desktop: after download, `core/compress.py` re-encodes to H.265 into `<file>.part.compress.tmp`; the queue swaps it over the `.part` only inside `_complete` (so a crash leaves the original). Job size/downloaded updated for `file` jobs.
- Skips: audio files, .webm, no video, already hevc/av1, image subtitles in mp4/mov, output not smaller.
- Keeps all video/audio/subtitle streams; AAC copied per stream, others to AAC 128k; subs copied (mkv) or mov_text; cover art dropped.
- Android: Media3 Transformer (H.265), 10 min / 3x duration timeout, atomic rename, stale temp cleanup per file.
- Version bumped to 1.5.7.

## How to verify
`uv run pytest tests/test_compress.py tests/test_queue.py; uv run ruff check . && uv run ruff format --check .`

## Files changed
grabbit/core/compress.py, grabbit/core/queue.py, tests/test_compress.py, android/.../engine/VideoCompressor.kt, version files.

## Decisions
- Swap lives in the queue, not compress.py, so finalization is the only mutation point.

## Known issues / tech debt
- Android code was not compiled or run locally.
- Stale `.compress.tmp` is removed only when the same file is compressed again; no startup sweep.
- Stream (HLS/DASH) jobs keep segment counts in size/downloaded.
- Android: temp-file cleanup of leftovers for files never retried is not swept.

## Dependencies added
- Android: androidx.media3:media3-transformer 1.6.1 (and effect/common as needed).
