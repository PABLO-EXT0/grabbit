# Handoff: Phase 2 (GUI)

**Status:** DONE
**Branch / last commit:** phase-2 @ 86ddaff (code; this handoff is committed on top)
**Date:** 2026-12-01

## Finished goal (restated so a fresh session has the full picture)
An IDM-style desktop download manager (Linux first) with fast, segmented, resumable transfers,
plus an MV3 browser extension that detects playing media (mp4/webm/HLS/DASH) and sends it to the
app in one click. HLS/DASH end up as one playable mp4. DRM is detected and refused, never bypassed.

## What was done in this phase
- PySide6 app in `grabbit/app/`: download table (name, size, progress, speed, ETA, status),
  toolbar (Add URL, Pause, Resume, Cancel, Remove, Open folder, Settings), shortcuts, dark theme
- "Add download" dialog (URL, headers, save-to, file name, connections)
- Settings dialog (default folder, connections per file, downloads at once)
- Engine runs in the Qt thread through `qasync`; window state and settings persist
- `AppService.add_download(url, headers, filename_hint)` for Phase 4
- Branched from `main` (6dfa8a8). Core code was not changed

## How to verify
```
uv sync && make lint && make test   # ruff clean, 93 passed (about 75 s)
uv run python -m grabbit.app        # window opens; Ctrl+Q or closing it quits
```
Manual check done: launched on the Wayland session with a temporary `GRABBIT_HOME`, stopped with
SIGTERM after a few seconds, exit 0. It printed one harmless warning, "Failed to register with
host portal ... App info not found for 'grabbit'" (no .desktop file is installed yet).
The look was checked on offscreen screenshots of the window and both dialogs. Nobody has clicked
through the app by hand on a real desktop, including the native folder chooser and "Open folder".

## Files / modules added or changed
- `grabbit/app/__main__.py`: entry point, theme, qasync loop, signals, `run()`
- `grabbit/app/service.py`: `AppService`, `Settings`
- `grabbit/app/window.py`: `MainWindow`
- `grabbit/app/dialogs.py`: `AddDialog`, `SettingsDialog`
- `tests/test_gui.py`: headless tests (forces `QT_QPA_PLATFORM=offscreen`)
- `pyproject.toml`, `uv.lock`: new dependencies

## Decisions made (and why)
- `qasync` instead of `PySide6.QtAsyncio` (still a preview, incomplete networking) or a second
  thread (`Manager` must be called from its loop thread).
- Dialogs use `open()`, never `exec()`: nested event loops do not mix with asyncio.
- Never connect a Qt signal to a lambda or closure that holds its own window or dialog. It leaks
  the widget and PySide then crashes at exit (reproduced 20/20, fixed, covered by a test).
- The table is refreshed from `Manager.list()` every 0.5 s and on every event, so jobs changed
  by the CLI show up too. Speed and ETA exist only for jobs this app is running.
- Remove hides the job (the core cannot delete jobs): unfinished ones are cancelled first,
  finished files stay. Hidden ids are stored in `gui.ini` as `id@created_at`.
- Cancel and Remove ask first when partly downloaded data would be deleted.
- Settings and window state are in `gui.ini` next to the database (honours `GRABBIT_HOME`).
  "Downloads at once" is the core's `max_jobs`, stored in the database.
- The speed limit was optional and is not built: the engine has no support for it.
- `pyside6-essentials` rather than the full `PySide6` meta package (smaller, has all we use).
- Closing the window quits the app; running jobs return to `queued` and continue next start.

## Known issues / tech debt
- Core has no `Manager.remove()`: removed jobs, with their headers (cookies), stay in the
  database, and `python -m grabbit.core list` still shows them.
- `service.py` imports the private `grabbit.core.probe._safe_name` to clean `filename_hint`;
  `window.py` borrows `human`, `percent`, `printable` from `grabbit.core.__main__`. Make them
  public in the core.
- A `filename_hint` is used as given: no extension is added if it has none.
- Database work and the engine's last disk sync of a job run on the UI thread, so a locked
  database or a slow disk can freeze the window briefly.
- No tray icon, no single-instance guard, no .desktop file or app icon.

## What's next
- **Next phase:** 4 (native messaging bridge + IPC), after 2 and 3 are merged
- **Prerequisites it can rely on:** `grabbit.app.service.AppService`
  - `add_download(url, headers=None, filename_hint=None, *, folder=None, segments=None) -> int`;
    raises `ValueError` for a bad URL or header. Only the last path component of the hint is used
  - `jobs()`, `await remove(id)`, `.manager`, `.settings`
  - The service is created in `grabbit.app.__main__.run()`; start the IPC server there, inside
    `async with manager`. The window picks up new jobs by itself
- **Watch out for:** call the service only from the event loop thread (asyncio server callbacks
  already are). Starting a second app instance is not prevented. With an IPC socket, decide there
  how the single instance works.

## Dependencies added
- `pyside6-essentials` (brings `shiboken6`), `qasync` (runtime)
