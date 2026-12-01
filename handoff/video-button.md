# Handoff: video-button (Download button on every visible video)

**Status:** DONE
**Branch / last commit:** video-button (see `git log`)
**Date:** 2026-12-01

## Finished goal
IDM-style manager with segmented downloads and a browser extension that detects playing media and sends it to the app.

## What was done
- `extension/content.js`: the button is placed over every visible `<video>` from load on (same size/visibility rules, closed shadow roots, 500 ms placement, scroll handling). It no longer depends on the background's `count`; the `count` message is simply ignored.
- `extension/background.js`: `downloadVideo` with no matching/detected item sends `{kind:"page", url: tab URL, tabTitle}` instead of failing.
- `extension/bridge.js`: `toMessage` maps kind `page` to `{type:"add", kind:"page", url (no credentials/fragment), title}`; no cookies sent.
- `grabbit/app/ipc_server.py`: `kind:"page"` queues a `ytdlp` job (url = page_url = page). If `yt-dlp` is not on PATH the reply is an error "No downloadable stream found on this page. Install yt-dlp to try it.", which the existing toast shows.
- `grabbit/core/api.py`: `Manager.add` accepts kind `ytdlp`.
- Tests: `extension/tests/bridge.test.js`, `tests/test_ipc.py`; README feature line.

## How to verify
```
make lint && QT_QPA_PLATFORM=offscreen make test && node --test extension/tests/
uv run python -m tests.firefox_e2e   # "firefox: all passed"
```

## Decisions
- Yt-dlp is run by the existing engine (`--no-allow-unplayable-formats`, no cookies), so DRM content is not circumvented; its failure shows in the app as an error job. The "protected content" message for detected DRM streams is unchanged.
- yt-dlp absence is checked in the app (where it runs), not the extension.
- Polling now runs on every page with a content script (cheap `querySelectorAll` every 500 ms); kept per the old shortcut note.

## Known issues / not tried
- The yt-dlp job's real outcome after the click is only visible in the app, not in the toast ("Sent to Grabbit.").
- Not tried on a real YouTube-style page or with real yt-dlp (tests monkeypatch `shutil.which`); not tried in Chrome.
- Videos inside cross-origin iframes: content script runs per frame (as before); the page URL sent is the tab's, not the frame's.
- Manifest version not changed; a new signed build needs a version bump above 0.1.0 (coordinator).
- `tests/firefox_e2e.py` timed out once when run as a file path; passes via `python -m tests.firefox_e2e`.
