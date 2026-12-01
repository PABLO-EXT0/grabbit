# Handoff: Phase 6 (polish, packaging, end to end)

**Status:** DONE (real-desktop and real-website checks are left to the coordinating session)
**Branch / last commit:** phase-6 @ 44eea36 (plus the commit adding this handoff); not merged, not pushed
**Date:** 2026-12-01

## Finished goal (restated so a fresh session has the full picture)
Grabbit is an IDM-style download manager for Linux: segmented, resumable downloads, HLS/DASH to
mp4, and a Firefox/Chromium extension that detects playing media and sends it to the app through
a native messaging host. DRM is refused, never worked around. Firefox is the user's browser.

## What was done in this phase
- Tray icon, notifications on finish/fail, Open file / Open folder, close to tray, app icon.
- Optional subfolders by type (Video, Audio, Archives, Documents, Other).
- "Take over browser downloads" of 10 MB and more (popup toggle), toolbar icon.
- Clearer errors (network, disk full, 403/404, expired links); rotating, redacted log file.
- `Manager.remove`: Remove now deletes the job and its stored headers (`secure_delete`).
  Jobs hidden by earlier versions are deleted at the next start.
- PyInstaller one-folder build, `scripts/install.sh`, `install_host.sh --app`.
- `scripts/e2e.sh` (file, HLS, DASH through the host), `tests/firefox_e2e.py`, README,
  PLAN.md ticks.
- Fixed a bug found only in real Firefox: `downloads.onCreated` reports `totalBytes: -1`, so
  take-over never fired. The extension now asks again for up to 5 s.

## How to verify
```
make lint && make test                    # ruff clean, 288 passed (about 2.5 min)
node --test extension/tests/              # 26 pass
scripts/e2e.sh                            # "end-to-end: all passed"
scripts/package.sh && scripts/e2e.sh dist/grabbit/grabbit      # all passed
uv run python -m tests.firefox_e2e        # "firefox: all passed"
```
All of the above passed on 2026-12-01 in one run. The Firefox check (Firefox 161.0, headless,
temporary HOME, profile under `.config/mozilla/firefox`, no `.mozilla` beforehand) covers: host
found after `install_host.sh`; mp4, HLS and DASH detected; real toolbar popup buttons; button
over the video (trusted click); three playable files; take-over; failed take-over keeps the
browser download. Real browser config folders were not written to.

## Files / modules added or changed
- grabbit/core/{categories,errors,logs}.py: subfolders, failure messages, log file
- grabbit/core/{api,db,queue,osutil,segmenter,__main__}.py: remove, categorize, notify
- grabbit/app/{tray.py,icon.png} and window/service/dialogs/__main__/ipc_server: desktop features
- grabbit/host/host.py: `main(args)`, starts the packaged app
- extension/takeover.js, icons/, popup, background, bridge, manifest ("downloads" permission)
- packaging/entry.py, scripts/{package,install,e2e}.sh, scripts/install_host.sh
- tests/{e2e,firefox_e2e}.py and tests for the above; README.md; PLAN.md

## Decisions made (and why)
- Firefox manifest stays in `~/.mozilla/native-messaging-hosts`. Firefox source
  (`toolkit/xre/nsXREDirProvider.cpp`, XRE_USER_NATIVE_MANIFESTS) forces the legacy path even
  with the XDG profile layout, and MDN says the same. Source read on `main`, not the 161 tag;
  the headless run confirms it for 161.0.
- Marionette (built into Firefox) instead of web-ext/geckodriver: nothing to download. The
  script pins the toolbar button before clicking it and needs MOZ_REMOTE_ALLOW_SYSTEM_ACCESS,
  set only for that temporary Firefox. It is not part of `make test`.
- Take-over cancels the browser download only after the app accepted it, and leaves the
  cancelled entry for retry. POST results, private windows, unknown sizes and downloads by
  extensions are left alone.
- The packaged program is also the native host (`--native-host`).
- PyInstaller rather than AppImage (the phase file allows either; one tool, no extra download).

## Known issues / tech debt
- Finished jobs keep their headers (cookies) until the user removes them (documented in README).
- Take-over: if the browser finishes while the app is still answering, both keep a copy. A size
  still unknown after 5 s leaves the download in the browser. Not tried with Firefox's "ask
  where to save" dialog, containers (unit test only) or on Chromium.
- Chrome, Chromium and Brave were not tried in this phase (none installed); phase 4 used
  Playwright's Chromium. The new take-over and popup changes have only unit tests there.
- Tray, notifications, "Open file/folder", the app menu entry and a visible window started by the
  host were not tried on a real desktop.
- The extension is unsigned: Firefox drops it on restart.
- The build is tied to this distribution's libraries, about 240 MB, without ffmpeg. A home path
  containing `%` breaks the menu entry (GLib). No uninstall script (README lists the files).
- `install_host.sh` does not cover Flatpak/Snap browsers or custom locations.
- Test runs before this phase's `conftest.py` fix may have sent real desktop notifications.
- Still open from earlier phases: `Retry-After` ignored, no speed limit, single-stream downloads
  restart from zero, duplicate copy after a crash between rename and database update, database
  work on the UI thread, detection quirks (phase-3.md), stream limits (phase-5.md).
- No independent review of this branch.

## What's next
- **Next phase:** none; merge `phase-6`, then test on the real desktop (see FINAL.md).
- **Prerequisites it can rely on:** the commands above.
- **Watch out for:** `scripts/install_host.sh` / `install.sh` write into the real browser config
  folders. `handoff/ORCHESTRATOR_LOG.md` was not edited.

## Dependencies added
- `pyinstaller>=6.22.3` (dependency group `package`, build only).
- Downloaded by uv from PyPI (https://pypi.org/simple): pyinstaller 6.22.3 manylinux2014 wheel
  (764,974 B), pyinstaller-hooks-contrib 2026.10 (463,652 B), altgraph 0.17.5 (21,228 B),
  setuptools 84.2.1 (876,263 B). Nothing else; web-ext was not needed.
