# Handoff: Windows build and Chrome extension

**Status:** PARTIAL: everything is written, but nothing has run on Windows yet.
**Branch / last commit:** windows-chrome (see `git log main..windows-chrome`)
**Date:** 2026-12-02

## Finished goal (restated so a fresh session has the full picture)
Grabbit is an IDM-style download manager (segmented, resumable downloads, PySide6 app) with an
MV3 extension that detects playing media and sends it to the app. This work makes it shippable
as a Windows exe (built by GitHub Actions) plus a Chrome extension loaded unpacked. Linux and
Firefox keep working as before.

## What was done in this phase
- Windows platform support: IPC over 127.0.0.1 with a mutual HMAC handshake, `%LOCALAPPDATA%`
  data dir, msvcrt lock, no `pwrite`, `O_BINARY`, reserved file names, rename retries, process
  groups, detaching from the browser's job, no console windows, tool lookup.
- `packaging/windows.spec`: `Grabbit.exe` (windowed) and `grabbit-host.exe` (console).
- `.github/workflows/windows.yml`: tests, build, e2e against the build, zip, install the zip and
  ping the installed host, artifact, release on tag `v*`.
- `scripts/install_windows.ps1`: per-user install, manifests, HKCU keys for Firefox, Chrome,
  Chromium, Edge, Brave, Start menu shortcut.
- `scripts/build_extension.py` (`make extension`): `dist/chrome-extension/` and
  `dist/grabbit-chrome-extension-<version>.zip` with a fixed ID.

## How to verify
```
make lint
QT_QPA_PLATFORM=offscreen make test
node --test extension/tests/
uv run python -m tests.firefox_e2e
scripts/e2e.sh
uv run --group package pyinstaller --noconfirm --clean --distpath /tmp/w/dist --workpath /tmp/w/build packaging/windows.spec
scripts/e2e.sh /tmp/w/dist/Grabbit/Grabbit     # the spec's layout, built on Linux
make extension
```
Headless Chromium (Playwright's, temporary HOME and profile; a one-off script, not in the repo):
service worker starts under the expected ID, no manifest errors, runtime errors or install
warnings, native ping works, video/HLS/DASH detected, all three downloaded by the app with the
page's cookie.

## Not verified
- **Nothing ran on Windows.** No Windows build, no Windows test run, `install_windows.ps1` and
  `tests/windows_install.py` never executed, and there is no PowerShell here to even parse the
  script. The workflow was only parsed as YAML. Expect the first CI run to need fixes.
- The Windows branches are tested on Linux by switching flags; msvcrt locking, Proactor loop with
  qasync, job breakaway, `taskkill`, SmartScreen and antivirus behaviour are untested.
- Real Chrome, Edge and Brave (only Playwright's Chromium), and any browser on Windows.
- yt-dlp on Windows; non-ASCII user names and file names; paths over 260 characters.

## Files / modules added or changed
- grabbit/core/osutil.py: the platform helpers
- grabbit/host/host.py, grabbit/app/ipc_server.py: both IPC transports
- packaging/{entry.py,windows.spec,grabbit.ico}: Windows packaging
- scripts/{build_extension.py,install_windows.ps1,install.sh,install_host.sh}
- .github/workflows/windows.yml, .gitattributes (`* -text`: no line-ending conversion)
- tests/{test_windows.py,test_build_extension.py,windows_install.py}; transport-parametrised
  test_ipc.py; Unix-only tests skip on Windows

## Decisions made (and why)
- The ID `nhlmoamojkoiphkannlmbiiapodalajj` named in the task is **not** in the install scripts.
  It is derived from the path of the installed Linux folder, so no `key` can produce it. A new
  public key gives `pfjkjiofebbihjobolidpbeombgkfgpn`; the private key was thrown away (only
  needed for a .crx or to prove ownership in the Web Store, which assigns its own). Linux install
  scripts allow both IDs; the Linux `extension/` folder keeps its path ID.
- The Chrome manifest is generated from `extension/manifest.json`: no `background.scripts`, no
  `browser_specific_settings`, plus `key`.
- Loopback TCP on Windows because Python has no unix sockets there. Port and token are in a file
  under the user's profile; the client checks the server's proof before sending anything.
- ffmpeg and yt-dlp are not bundled (licence duties, size, yt-dlp ages fast).

## Known issues / tech debt
- On Windows the app cannot be asked to quit by a signal; the installer asks the user to quit it.
- The Windows exe is unsigned; there is no uninstaller (README lists the steps).
- Firefox add-on is still unsigned: temporary add-on only.
- `pyproject.toml` says 0.1.0 while the extension says 0.1.2.

## What's next
- User's call: create a GitHub repository, push `windows-chrome`, watch the Windows workflow,
  fix what it finds, then try the zip on a real Windows machine.
- Merge to `main` is the orchestrator's.

## Dependencies added
- None. (`cryptography` was already listed; the build uses the existing `package` group.)
