# Handoff: Phase 4 (Native messaging bridge + IPC)

**Status:** DONE (the by-hand check in a desktop browser is still open, see below)
**Branch / last commit:** phase-4 @ 58fa7bc (code; this handoff is committed on top)
**Date:** 2026-12-01

## Finished goal (restated so a fresh session has the full picture)
An IDM-style desktop download manager (Linux first) with fast, segmented, resumable transfers,
plus an MV3 browser extension that detects playing media (mp4/webm/HLS/DASH) and sends it to the
app in one click. HLS/DASH end up as one playable mp4. DRM is detected and refused, never bypassed.

## What was done in this phase
- `grabbit/host/host.py`: native messaging host (`ping`, `add`), starts the app if needed
- `grabbit/app/ipc_server.py`: unix socket `$XDG_RUNTIME_DIR/grabbit.sock` (0600), calls
  `AppService.add_download`; the app is now single instance and accepts `--background`
- Extension: `bridge.js` really sends; popup and floating button show success/error toasts
- `scripts/install_host.sh`: manifests for Chrome, Chromium, Brave and Firefox
- Branched from `main` at 4e28935

## How to verify
```
make lint && make test         # ruff clean, 166 passed (about 75 s)
node --test extension/tests/   # 20 pass

# acceptance, against a temporary HOME (never touches real browser folders)
T=$(mktemp -d)
env -i HOME=$T PATH="$PATH" scripts/install_host.sh
printf '\x0f\x00\x00\x00{"type":"ping"}' | XDG_RUNTIME_DIR=$T .venv/bin/python grabbit/host/host.py
# -> 4 length bytes then {"ok": true}
```
The installed wrapper deliberately answers `ok: false` when run without a browser's caller
argument. Pass `grabbit@grabbit.local` as second argument (after any first one) to try it by hand.

Browser check, run as a throwaway script (not committed) in Playwright's Chromium 153 in the new
headless mode, unpacked extension, temporary HOME, offscreen Qt, local server. Passed:
- the ID computed by the install script equals the one Chromium gave the unpacked extension
- popup Download: host started the app, job finished, file identical, named
  `My _ Test video.mp4` from the page title; the server saw Cookie, Referer and User-Agent
- floating button (real mouse click): second job finished; green "Sent to Grabbit." toast
- HLS item: red toast with the app's message, no job; the app survived the browser closing

### Manual steps still to do (nobody has done these on a real desktop)
1. Merge, then in the final checkout: `uv sync && scripts/install_host.sh`
   (writes into your real browser config folders; if the card shows another ID, pass it:
   `scripts/install_host.sh <ID>`)
2. `chrome://extensions` → Developer mode → Load unpacked → `extension/` (or reload it)
3. Open a page with an mp4 video, click Download. Expect: Grabbit opens (minimized), the row
   appears and completes, the file plays
4. Click again with the app already open; run `uv run python -m grabbit.app` while it runs and
   expect the existing window to come forward
5. Firefox: `about:debugging` → Load Temporary Add-on → `extension/manifest.json`

**Not tried:** Firefox, Brave, Google Chrome, a visible (non-offscreen) app started by the host.

## Files / modules added or changed
- `grabbit/host/host.py`: framing, caller check, forwarding, app start, `socket_path`, `request`
- `grabbit/app/ipc_server.py`: `claim` (instance lock), `serve`, message → `add_download`
- `grabbit/app/__main__.py`: IPC server, single instance, `--background`
- `extension/bridge.js`: `toMessage`, `sendToApp`; `popup.js`, `popup.html`, `content.js`: toasts
- `scripts/install_host.sh`: wrapper in `~/.local/share/grabbit/grabbit-host` plus manifests
- `tests/test_host.py`, `test_ipc.py`, `test_install_host.py`, `extension/tests/bridge.test.js`
- `tests/conftest.py`: every test gets its own `XDG_RUNTIME_DIR`

## Decisions made (and why)
- IPC is one JSON line each way: `add`, `ping`, `show` → `{ok, id | error}`.
- No IPC token (PLAN.md mentions one): any process that could read a token file could also open
  the owner-only socket. Without `XDG_RUNTIME_DIR` the socket is in the Grabbit data folder.
- The host answers `ping` itself, so a ping never starts the app.
- Allowed callers: the browser enforces the manifest; the host also checks the caller against
  the list in its wrapper and refuses browser launches when there is no list.
- The manifest points to a generated wrapper, so the host runs with the checkout's `.venv`.
- Without an argument the install script computes the unpacked extension's ID from its path.
  No `key` was added to the extension manifest.
- A request is never resent once connected, to avoid downloading twice.
- File name: page title plus the URL's extension, only for known media extensions; otherwise the
  server's name. Slashes in titles become `_`.
- `hls`/`dash` are refused with "not supported yet" instead of saving the playlist file.
- Referer follows the browser default (strict-origin-when-cross-origin): only the origin goes to
  another host, so page URLs with tokens do not leak. Some hotlink checks may want the full URL.
- Cookies or header characters outside printable ASCII are dropped (the engine rejects them).
- The extension builds the Cookie string; the host protocol takes `cookies` as a string.
- A second app start shows the first window and exits. `--background` starts minimized, not
  hidden, because there is no tray icon.

## Known issues / tech debt
- `ipc_server.py` also imports the private `grabbit.core.probe._safe_name`.
- Raising the existing window may only highlight it on Wayland compositors.
- A host-started app logs nowhere (stderr is discarded).
- The install script covers native packages only (no Flatpak/Snap browsers, no custom profile
  folders) and there is no uninstall. Moving the checkout needs a re-run.
- Direct media pages get the file name as title, so it is the URL's name, percent-encoding kept.
- Media URLs without a media extension are named by the server, not by the title.

## What's next
- **Next phase:** 5 (HLS/DASH + ffmpeg, yt-dlp fallback)
- **Prerequisites it can rely on:** the extension already sends `kind` `hls`/`dash` with cookies,
  referer, user agent and title. Replace the refusal in `ipc_server._add`
  (and its test `test_streams_are_refused_with_a_clear_message`, plus the two `kind` cases).
- **Watch out for:** stream downloads need a file name: add `.m3u8`/`.mpd` handling to
  `_file_name`. Errors returned by `_add` are shown to the user as the toast, so word the DRM
  refusal for them.

## Dependencies added
- None.
