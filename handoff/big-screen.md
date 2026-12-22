# Handoff: Big screen (desktop app)

**Status:** DONE
**Branch:** claude/project-thread-kouosi
**Date:** 2026-12-22

## Finished goal
Grabbit is an IDM-style download manager: segmented, resumable downloads plus a browser extension
that finds playing media and sends it to the app. "Big screen" is its look: the video being
downloaded fills the window and its tiles sharpen as bytes arrive. Dark only, one hot pink.

## What was done
- Now page (`stage.py`), tile painting (`art.py`), pictures (`pictures.py`), the other pages and
  dialogs restyled; list view head in three compact rows.
- Site order moved to the Sites page; the site pause/resume actions are in More and right-click.
- Picture lookups: `GRABBIT_NO_PICTURE_LOOKUPS=1` turns them off (tests set it), none during a
  metered hold, cancelled on quit, files deleted with their downloads.
- Narrow window: list, pause all, resume all and speed are in the "..." menu.

## How to verify
```
QT_QPA_PLATFORM=offscreen uv run --with pytest-xdist pytest -q -n 3
uv run ruff check . && uv run ruff format --check .
```

## Files
- `grabbit/app/`: the interface. `tests/test_big_screen.py`, `tests/test_list_view.py`: its tests.

## Decisions
- Underlined mnemonic letters are hidden (they were cut off); the Alt shortcuts still work.
- "Resume only this site" needs a picked download or a site filter.

## Known issues
- The Now page reads `manager._db.segments()` (no public call for the parts of a file).
- Sizes under 1 KiB show as "1000.0 B" (core `human`).
- Calling `processEvents()` after many closed test windows can segfault Qt (deferred deletes of
  widgets Python already collected); the new tests avoid it in their fixture.

## Dependencies added
None.
