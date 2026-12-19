# Handoff: compress-later (Compress tab, gentle compression, 1.5.8)

**Status:** DONE
**Branch / last commit:** claude/project-thread-3o1dhw
**Date:** 2026-12-19

## Finished goal
IDM-style manager with segmented downloads and a browser extension that sends detected media to the app.

## What was done
- `Settings.compress_after_download` (default False; absent in old JSON is fine). Auto-compress runs only when it is True and the preset is not off.
- Every ffmpeg compression runs at low priority (nice 15 / BELOW_NORMAL) with half the cores (`-threads N`, x265 `pools=N:frame-threads=1`). CRF unchanged.
- `compress_video(..., on_progress=)` streams `-progress pipe:1`.
- DB column `compressed_from`.
- `core/compressq.py` + `Manager.compress_later / cancel_compress / compressing / subscribe_compress`: one at a time, per-job lock, atomic swap inside a transaction, original kept on failure or cancel.
- GUI: Compress sidebar page (`CompressPage`), palette command, settings dialog checkbox and relabelled preset combo.
- Version 1.5.8 (`grabbit/__init__.py`, `extension/manifest.json`).

## How to verify
```
uv run ruff check . && uv run ruff format --check .
QT_QPA_PLATFORM=offscreen uv run pytest tests/test_compress.py tests/test_compress_later.py tests/test_queue.py tests/test_redesign_gui.py tests/test_gui.py
```

## Decisions
- Size and downloaded are rewritten after a swap only for `kind == "file"` (streams count segments).
- Output is MKV for .mkv sources, otherwise MP4: other suffixes (.avi .mov .ts ...) are moved to a unique `.mp4` path, job.path updated in the DB, original deleted only after the DB update. Same for auto-compress (`queue._complete`).
- Swap runs in a thread; same-suffix swaps keep a `.bak` until the DB update succeeds and restore it on error. Skipped with "file changed" if size/mtime differ from before encoding. `compressed_from` keeps the first (true original) size.
- Compress page keeps one subscription for its lifetime; stale Skipped/Failed text is cleared when the page is shown.
- Stop kills ffmpeg and clears the waiting queue.

## Known issues
- Progress is 0% for sources whose probe reports no duration.

## Dependencies added
- None.
