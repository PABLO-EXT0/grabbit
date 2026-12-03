# Handoff: Playlist downloads

**Status:** DONE
**Branch / last commit:** claude/playlists-6efe51 (code complete at the `feat: get a playlist from
the popup` commit; this file and the README follow it)
**Date:** 2026-12-03

## Finished goal (restated so a fresh session has the full picture)
Grabbit is a desktop download manager (segmented, resumable) with a browser extension that detects
playing media and sends it to the app. This task added playlist downloads without login, as designed
in `docs/superpowers/specs/2026-12-02-playlists-design.md`.

## What was done in this phase
- List a page's videos with `yt-dlp --flat-playlist -J` (no cookies, first 200, timeout, cancel).
- App dialog (**Add playlist**, `Ctrl+L`): pick videos, quality and folder; each becomes a normal
  job saved as `<folder>/<playlist title>/NN - title`.
- Popup button **Get playlist from this page**: extension to host to app, which opens the dialog.
- Extension version 0.1.3, no new permissions.

## How to verify
```
make lint                                  # clean
QT_QPA_PLATFORM=offscreen make test        # 423 passed, 4 skipped
node --test extension/tests/               # 37 passed
uv run python -m tests.firefox_e2e         # firefox: all passed (includes the playlist button)
```
Also run once by hand: real yt-dlp against a local server listed a two-video page and an RSS feed,
and all four jobs finished in sanitised folders.

## Files / modules added or changed
- `grabbit/core/playlist.py`: listing, parsing, safe names, quality choice.
- `grabbit/app/playlist_dialog.py`: the dialog.
- `grabbit/app/service.py`: `add_entry`; `add_download` gained `max_height`, `categorize`.
- `grabbit/app/window.py`, `__main__.py`, `ipc_server.py`: toolbar action, `playlist` message,
  listings stopped on quit. `ipc_server.serve` now takes a third callback, `playlist(url)`.
- `grabbit/host/host.py`: forwards `playlist`.
- `extension/`: popup button, `background.js`, `bridge.js`, version.
- `tests/test_playlist.py`, `tests/test_playlist_gui.py`, additions to IPC, host, bridge and
  Firefox e2e tests.

## Decisions made (and why)
- Media found on a page shared by several videos is downloaded from its own address, with only the
  `Referer` header: the page address could not tell the videos apart.
- Playlist files are not sorted into category subfolders; they stay in the playlist folder.
- A single video is reported as "not a playlist" and offered as a normal download.
- DRM entries are left out; if nothing else remains, the protected-content message is shown.
- No database change.

## Known issues / tech debt
- A flat entry that is itself a playlist fails as a job (`shortcut:` comment in `playlist.py`).
- Entries beyond the first 200 cannot be listed.
- Numbers have two digits, so entry 100+ sorts oddly by name.
- Not tried against real sites, in Chrome, or on Windows; the dialog was only tested offscreen,
  not looked at.

## What's next
- **Next:** merge; release needs the 0.1.3 extension signed by Mozilla.
- **Prerequisites it can rely on:** `playlist.list_playlist(url)`, `AppService.add_entry`.
- **Watch out for:** an older app answers the popup button with "Playlists need a newer version";
  `yt-dlp` is not bundled.

## Dependencies added
- None (`yt-dlp` stays an optional external program).
