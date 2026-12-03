# Handoff: auto-update (0.2.0)

**Status:** DONE (not merged, tagged, released or signed)
**Branch / last commit:** claude/auto-update-3058d3 (see `git log`)
**Date:** 2026-12-03

## Finished goal (restated so a fresh session has the full picture)
A desktop download manager (segmented, resumable) with a browser extension that detects playing
media and sends it to the app. App and extension now update themselves from GitHub releases.

## What was done in this phase
- One version: `grabbit/__init__.py` (hatchling reads it); `extension/manifest.json` must match.
- App: checks the latest release at start and daily (setting), "Check for updates" in toolbar and
  tray, one-click install and restart; verify against `SHA256SUMS`, HTTPS only, no downgrades.
- Extension: Firefox `update_url`; unpacked Chrome asks the host (`version`) and reloads itself.
- Release workflow: tag/version check, `SHA256SUMS`, optional AMO signing, update end to end.
- Flaky `test_progress_events` fixed (1 MB throttled file instead of 50 MB against 30 s).

## How to verify
```
make lint
QT_QPA_PLATFORM=offscreen make test
node --test extension/tests/
uv run python -m tests.firefox_e2e
scripts/package.sh   # then make the tarball as .github/workflows/windows.yml does
uv run python -m tests.update_e2e dist/grabbit-linux-x64.tar.gz
```

CI on e703007 is green (run 47168746917): Windows tests, Windows build and Linux, both builds
including the update end to end. The release job runs for tags only, so it has never run.

## Files / modules added or changed
- `grabbit/core/update.py`: check, download, verify, unpack, helper scripts.
- `grabbit/app/updates.py`: status bar button, questions, schedule.
- `grabbit/core/osutil.py`, `grabbit/host/host.py`: "updating" marker, `version` message.
- `grabbit/app/`: setting, Settings dialog, tray entry, `--version`.
- `extension/update.js`, `background.js`, `manifest.json`.
- `scripts/check_version.py`, `scripts/firefox_release.py`, `.github/workflows/windows.yml`.
- `tests/test_update.py`, `test_update_gui.py`, `test_release.py`, `update_e2e.py`,
  `extension/tests/update.test.js`.

## Decisions made (and why)
- A detached bash/PowerShell helper waits for the app to exit and runs the release's own install
  script, so there is one installer to keep right. While it runs, the host answers "updating".
- Downloads that start during the update download are asked about again before quitting.
- The Chrome IDs allowed by the previous install are passed on to the new one.
- The extension reloads at most once per installed version, so a foreign folder cannot loop.
- `GRABBIT_NO_UPDATE_CHECK` turns the automatic check off; tests and e2e scripts set it.

## Known issues / tech debt
- Fixed after the first CI runs: the helper cleared the "updating" marker before removing its work
  folder; a GUI test assumed fast checks on Windows; `update_e2e.py` replaced `USERPROFILE` (the
  install script then found no Start menu folder) and asked the host without naming a caller, which
  it rightly refuses. `install_windows.ps1` no longer lists the built-in Chrome ID twice.
- `SHA256SUMS` comes from the same release as the files: it catches damage, not a taken-over
  GitHub account. Signed releases would need a key kept outside the repository.
- The GUI button was tested from source against a local server; the packaged path was tested by
  `tests/update_e2e.py`, which calls the updater itself instead of clicking.
- Not tried in a real Chrome profile (reload) or with a signed xpi (Firefox update, `web-ext sign`).
- One full test run on this machine ended in a segfault (not reproduced in the next full run).

## What's next
- **Next:** merge, tag `v0.2.0`, then sign the xpi (or add the AMO secrets first).
- **Prerequisites it can rely on:** asset names in the README; `scripts/firefox_release.py`.
- **Watch out for:** the repository has no GitHub release yet; the v0.1.2 run skipped publishing
  because the Windows test job failed. Users of older versions install 0.2.0 by hand once.

## Dependencies added
- None. CI uses `web-ext@10` through `npx` only when signing.
