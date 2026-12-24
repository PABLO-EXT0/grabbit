# Handoff: River redesign (1.6.10)

**Status:** DONE, in a pull request; not merged, tagged or released (PABLO merges)
**Branch:** claude/project-thread-ziowd6
**Date:** 2026-12-24

## Finished goal
A desktop and Android download manager with a browser extension that detects playing media. Its
look is now River: downloads are streams of water, on desktop and Android, by day and by night.

## What was done
- Desktop: the Now page is a Qt Quick scene in the existing window (`grabbit/app/river/`): the
  water is drawn by shaders, `stage.py` holds the bridge, `window.py` the wiring.
- Desktop core: a speed cap set by hand, a live cap for one download, a line-up for the queue.
- Android: `ui/river/` (Compose Canvas), a Waiting place, the Browser as a stop of its own.
- Both: Familjen Grotesk, day and night following the system, one ink per site (same hash).
- An old saved theme "dark" counts as "follow the system": it was never a choice.

## How to verify
```
uv run ruff check . && uv run ruff format --check .
QT_QPA_PLATFORM=offscreen uv run pytest
scripts/package.sh && uv run python -m tests.e2e dist/grabbit/grabbit
cd android && gradle testDebugUnitTest assembleRelease
```

## Decisions
- `scripts/build_shaders.sh` rebuilds the `.qsb` files after a change to a shader; they are
  committed, and `SOURCES.sha256` tells whether they are current.
- Without a graphics card the desktop draws a simpler, slower river instead of a blank page.
- PyInstaller bundles only the Qt Quick parts the river imports (`packaging/hooks/`).

## Known issues
- Smoothness is unmeasured on a real graphics card and a real phone. With software drawing the
  desktop's main thread takes 7 to 9 ms a frame; the target was 6.
- A download's own speed cap lasts until it ends or Grabbit closes; yt-dlp downloads have none.
- Changing a setting in the Ctrl+, dialog can be undone by saving a Settings page opened earlier.
- The Android launcher icon and the desktop icon still have the old pink.

## Dependencies added
None. Qt Quick is part of `pyside6-essentials`.
