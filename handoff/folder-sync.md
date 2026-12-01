# Handoff: folder sync and smart actions (follow-up, not a phase)

**Status:** DONE
**Branch:** claude/folder-sync-92ab49
**Date:** 2026-12-01

## Finished goal
IDM-style manager (segmented downloads, MV3 extension, native host, PySide6 app). This adds local-folder sync and a few small actions to the app.

## What was done
- `JobQueue.check_files()` / `Manager.check_files()`: compares jobs with the disk. Finished job with missing file → returned as "missing" (record kept). Queued/running/paused job whose `<file>.part` is gone → cancelled with error `file deleted`, segments and temp files cleaned (the normal cancel path), GUI shows "cancelled: file deleted". Resuming such a job is refused (cancelled), so no crash.
- `Manager.redownload(id)`: done job → queued from scratch (new name chosen).
- GUI: polls every 2 s (`FILE_POLL`), status "done: file missing", toolbar + right-click menu: Open file, Show in folder (the old "Open folder"), Re-download, Remove. Mark clears itself when the file returns.
- Duplicate URL in the Add dialog: ask "Open existing" (selects the row) / "Download anyway" / Cancel. `Manager.find_duplicates(url)` ignores cancelled jobs.
- Retry with backoff on transient errors: already existed (`segmenter.retrying`, 5 tries, exponential, tested by 503/drop tests); nothing added.

## How to verify
```
make lint && QT_QPA_PLATFORM=offscreen make test   # 297 passed
node --test extension/tests/                       # 32 pass
```
New tests: `tests/test_folder_sync.py`, last four in `tests/test_gui.py`.

## Files changed
- grabbit/core/queue.py, grabbit/core/api.py: check_files, redownload, cancel(error=), find_duplicates
- grabbit/app/window.py, grabbit/app/dialogs.py: UI
- tests/test_folder_sync.py, tests/test_gui.py

## Decisions
- Polling, not QFileSystemWatcher: Qt's watcher needs a watch per directory/file, misses events on network mounts and unplugged drives, and would put Qt in the core. A 2 s stat of ≤N paths is simpler and testable headless. Stats run in a thread so a hung mount does not block the UI.
- "Missing" is computed each poll, not stored in the DB: it clears itself and survives nothing stale.
- The Linux silent-write bug: the segmented writer holds an fd on the `.part`, so after unlink it kept writing to an orphan inode and `_complete` later failed. Now detected within ~2 s and cancelled. Only the GUI process polls; a CLI-only run does not.
- Deleting only the final file of an in-progress job is not a thing (the target does not exist until the rename at completion), so the `.part` is the thing checked. Stream jobs: the `.part` (mux target) is checked too; deleting only the `.parts` folder is not detected.

## Known limits
- A job deleted in the last <2 s before completion may still complete into nothing → falls to `failed`.
- Duplicate check is exact-URL, and only in the Add dialog; URLs sent by the extension/host are added without asking (that path has no UI to ask).
- Moved (not deleted) finished files are not searched for.
- Not run against a real Firefox or the user's install.

## Not done (as agreed)
Scheduling, speed limits, thumbnails, quality picker.

## Dependencies added
None.
