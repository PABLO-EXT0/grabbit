# Handoff: extension button + background update check

**Status:** DONE
**Branch:** claude/ext-button-update-43658c

## What was done
- Download button: draggable (one saved offset from the video's top-right, `buttonPos` in storage.local, clamped to video and viewport; a drag never fires a download), "×" hides it per hostname (`hiddenSites`). Popup shows "Show download button on this site" when the tab's host is hidden; content script reacts via storage.onChanged.
- Daily background update check (`alarms` permission, `backgroundCheck` in update.js): stores `updateFound`, sets "↑" badge, clears both when current. Popup shows the existing Update/Reload button on open from `updateFound`.

## How to verify
`cd extension && node --test tests/` ; `uv run ruff check . && uv run pytest -q`
Firefox manual: about:debugging → load extension; play a video, drag the button (reload page: same spot, other site too); click ×, open popup → "Show download button on this site". For updates, in the background console run `chrome.storage.local.set({updateFound:{kind:"firefox",version:"9.9.9",url:"https://github.com/PABLO-EXT0/grabbit/releases/download/v9.9.9/grabbit-firefox.xpi"}})` and open the popup.

## Files
extension/prefs.js (pure helpers + tests/prefs.test.js), content.js, popup.js/html, background.js, update.js, manifest.json (+alarms).

## Decisions
- content.js cannot import modules, so its clamp is inlined (kept in step with prefs.js).
- "Reset position" skipped. Version not bumped.

## Known issues
- A stale `updateFound` persists until the next daily check clears it (e.g. after the user updates); first check runs 1 min after start.
