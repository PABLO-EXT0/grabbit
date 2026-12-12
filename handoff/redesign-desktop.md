# Handoff: redesign-desktop (PySide6 app, direction C)

**Status:** DONE
**Branch:** redesign-desktop (pushed to claude/project-thread-h9ayyt)
**Date:** 2026-12-12

## What was done
- `theme.py`: tokens.json palettes (dark/light), `resolve(mode)` (auto follows the desktop colour scheme), `stylesheet(palette)`, `status_color()`. Theme comes from core `Settings.theme`, re-applied on each refresh.
- Window: left sidebar (Downloads, Queue, Scheduler, History, Settings) over a stacked page view. Queue = the list filtered to Active. KPI header with live speed and a 60 s sparkline (`widgets.py`), 32 px rows, thin gold progress bar with percentage beside it.
- Ctrl+K command palette (`commands.py`): add, add many, add from clipboard, pause/resume all, switch speed profile, history search, open settings/scheduler/history.
- Batch paste dialog (`batch.py`, uses `clipboard.extract_urls`); drag-and-drop of links/text onto the window opens it prefilled.
- Clipboard watch (sidebar checkbox, More menu, Settings): `downloadable_urls`; opens the batch dialog if the window is active, else a tray notice that opens it on click.
- Speed profile switcher: toolbar combo and tray submenu (`Tray` builds `window.profile_menu`).
- Scheduler page: schedule rules + `on_queue_finish`. Window consumes `QueueEvent`: notify, open download folder, shutdown (confirm box, 60 s timer, `power.py`).
- History page (`search_history`, text/type/result filters, paging, double-click opens file).
- Settings page: General (also the Ctrl+, dialog, now with Theme and Clipboard), Speed profiles editor, Site rules editor (`pages.py`).
- Add dialog: "Check formats" button lists title, length and the heights offered, trimming the quality list.
- Tests: `tests/test_redesign_gui.py`.

## Decisions
- Ctrl+K was Cancel; the palette takes it, Cancel is now Ctrl+Shift+K. All other shortcuts unchanged.
- No thumbnail in the quality picker: `playlist.Entry` does not carry one (core change needed: keep `thumbnail` from the yt-dlp info).
- Tray drop is not possible with QSystemTrayIcon; dropping works on the window. Tray offers profile switching only.
- The Settings page is separate from the Ctrl+, dialog but shares `GeneralForm`.
- Pages use an Ignored size policy so tall pages do not raise the window's minimum height.

## Known issues / needs from other phases
- Core: expose `thumbnail` on `Entry`; stream/yt-dlp jobs still ignore speed profiles.
- Shutdown uses `systemctl poweroff` / `shutdown /s` / osascript; untested on real systems.
- Offscreen tests need `libegl1` (`apt-get install libegl1`).

## Dependencies added
None.
