# Auto-update Implementation Plan

> **For agentic workers:** carried out inline with superpowers:executing-plans, tests first.

**Goal:** The app updates itself from GitHub releases; the extension follows; release 0.2.0.

**Architecture:** `core/update.py` (no Qt) checks, downloads, verifies, extracts and starts a
detached helper that waits for the app to exit, runs the release's own install script and starts
the app again. `app/updates.py` is the Qt side. Firefox updates through `update_url`; unpacked
Chrome asks the native host for the installed version and reloads itself.

**Spec:** the task brief (decisions are final); this plan records the choices it left open.

## Global Constraints
- Only version info is requested; no user data. HTTPS only, redirects included.
- Refuse downgrades; verify against `SHA256SUMS`; nothing extracted outside the work folder.
- A failed update leaves the old install working. Running downloads are never stopped silently.
- No new extension permissions, no new Python dependencies. Tests never reach real GitHub.
- Asset names: `Grabbit-windows-x64.zip`, `grabbit-linux-x64.tar.gz`,
  `grabbit-chrome-extension.zip`, `grabbit-firefox.xpi`; new: `SHA256SUMS`, `updates.json`.
- Version 0.2.0.

## Review Focus
- A half-finished or tampered download: refused, old install untouched.
- Downloads started while the update was downloading: asked again before quitting.
- The browser sends a download while files are being replaced: host answers "updating".
- A user's own extra Chrome extension ID: survives the update.
- Extension loaded from a separately downloaded zip: reloads at most once per version.

## Tasks (each: failing test, code, green, commit)

### 1. One version source
`grabbit/__init__.py: __version__ = "0.2.0"`; `pyproject.toml` `dynamic = ["version"]` via
hatchling; `extension/manifest.json` 0.2.0; `scripts/check_version.py TAG` exits non-zero unless
`TAG == "v" + __version__ == "v" + manifest version`. Test: `tests/test_release.py`.

### 2. Core updater: `grabbit/core/update.py`, `tests/test_update.py`
- `newer(candidate, current) -> bool`: `v?N.N.N` only; anything else is False.
- `client() -> httpx.AsyncClient`: refuses non-https on every request, `User-Agent: Grabbit`.
- `Release(version, assets: dict[str, str])`; `check(client, current) -> Release | None`.
- `installed() -> Install | None`: the frozen program at the install script's target; else None.
- `fetch(client, release, name, work, report) -> Path`: sums first, stream, hash, size cap.
- `unpack(archive, work) -> Path`: tar `filter="data"`, zip names checked; one root.
- `prepare(root, release, install)`: required files, manifest version == release, new program
  answers `--version` with exit 0.
- `apply(root, install, pid)`: write marker `data_dir()/updating`, start the detached helper
  (bash / PowerShell). Helper keeps the allowed Chrome IDs, runs the install script, on failure
  writes `data_dir()/update-failed`, removes marker and work folder, starts the app.
- `updating() -> bool` (marker younger than 10 min), `take_failure() -> str | None`.
- `grabbit-host` answers "Grabbit is updating" instead of starting the app while `updating()`.

### 3. App: `grabbit/app/updates.py`, `tests/test_update_gui.py`
`Settings.auto_update` (default True) with a checkbox and the version in Settings; toolbar and
tray "Check for updates"; status bar button "Install Grabbit X and restart" (source checkout:
"Grabbit X is available", opens the releases page); check at start, then every 24 h of wall
clock; confirm when jobs are running, before the download and again before quitting;
`--version` in `app/__main__.py`; report `take_failure()` at start.

### 4. Extension
Host `{"type":"version"} -> {"ok":true,"extension":"X"}` from the installed folder.
`extension/update.js: reloadIfOutdated(now)`: Chrome only, asks at most every 5 min, reloads
at most once per installed version. Manifest gets `gecko.update_url`.
Tests: `extension/tests/update.test.js`, `tests/test_host.py`.

### 5. Release
`scripts/firefox_release.py XPI [--upload]` writes `dist/firefox/{grabbit-firefox.xpi,
updates.json}` (refuses unsigned or wrong version). Workflow: tag check, optional
`web-ext sign --channel unlisted`, `SHA256SUMS`. `tests/update_e2e.py ARCHIVE` updates a fake
old version to the real build from the local server; CI runs it on Linux and Windows.

### 6. Flaky `test_progress_events`: throttle a 1 MB file instead of 50 MB against a 30 s limit.

### 7. README, `handoff/auto-update.md`, all checks, push branch, read CI.
