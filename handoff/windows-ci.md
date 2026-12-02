# Handoff: Windows CI

**Status:** DONE: the `Windows` workflow (`test` and `build`) is green.
**Branch / last commit:** claude/windows-ci-fix-513e18; green run on c444e5f (only this file was added after it)
**Date:** 2026-12-02
**Green run:** https://github.com/PABLO-EXT0/grabbit/actions/runs/46928485806 (300 passed, 69 skipped)

## Finished goal (restated so a fresh session has the full picture)
Grabbit is an IDM-style download manager (segmented, resumable downloads, PySide6 app) with an
MV3 extension that detects playing media and sends it to the app. It now builds and passes its
tests on Windows in GitHub Actions.

## Root causes (first run: 26 failed; second: 1 failed)
Product bugs:
- `Manager.add` dropped a trailing `/` on Windows (only `os.sep` counted), so `-o dir/` saved a
  *file* called `dir`. Behind most failures: `test_streams.py` (extra `jobs.db` files, dest
  `out`, `WinError 3` on cancel), `test_categories.py`, `test_download.py`. Fixed in `core/api.py`.
- A job was visible as done/failed before its runner released the job lock, so an immediate
  redownload or yt-dlp retry could raise "job N is busy". Any OS; it showed up once on Windows
  (second run) and reproduces every time on Linux with the new test in `test_folder_sync.py`.
  Fixed in `core/queue.py`.

Test or CI assumptions:
- yt-dlp fallback (3 tests): there is no fake yt-dlp; the tests run the real one, which Linux
  here has and the runner did not. The lookup was fine. The workflow now installs it.
- `test_open_file`, `test_open_folder`: Qt returns local paths with `/`.
- `test_a_packaged_app_starts_itself`: describes the non-Windows layout (Windows one is in
  `test_windows.py`).
- `test_ipc` lone surrogate: it becomes `?`, which Windows names turn into `_`. Correct behaviour.
- Deleting the `.part` of a running file download: Windows refuses (the file is open). The test
  now asserts that, and that the job keeps running. Paused jobs are still covered as before.
- `running_in` (pause stops yt-dlp) read `/proc`, so passed vacuously on Windows; it now checks
  that the work folder can be renamed.

## Skips on Windows (69, listed by `pytest -rs`): none accidental
47 unix-socket variants in `test_ipc.py` (the TCP variants run), 13 bash-script tests
(`test_install_host.py`, `test_package.py`), 5 in `test_host.py` that stand in for the app with a
unix socket, 2 in `test_gui.py` and 1 in `test_cli.py` that send signals, 1 file-mode test.

## How to verify
```
make lint
QT_QPA_PLATFORM=offscreen make test
node --test extension/tests/
uv run python -m tests.firefox_e2e
gh workflow run windows.yml --ref <branch> && gh run watch
```

## Files / modules added or changed
- grabbit/core/{api.py,queue.py}: the two fixes
- .github/workflows/windows.yml: installs yt-dlp for tests, `pytest -rs`
- tests/: the adaptations above

## Decisions made (and why)
- Install the real yt-dlp (Chocolatey, unpinned) instead of faking it, as Linux does.

## Known issues / tech debt
Not verified on a real Windows machine (only the CI runner, a server edition):
- the GUI by hand: tray, notifications, opening files and folders, qasync with a visible window;
- real Chrome, Edge, Brave, Firefox with the extension and installed host;
- SmartScreen, antivirus, browser job breakaway; non-ASCII user names; paths over 260 characters;
- yt-dlp as the standalone `yt-dlp.exe` from winget, and against real sites.
- The host's "start the app, retry" and "app hangs up" tests only run over unix sockets; the
  Windows TCP path has the e2e and install ping but no equivalent unit tests.
- Actions warn that Node 20 actions (checkout, setup-uv, upload-artifact @v4/@v6) are deprecated.

## What's next
- Merge to `main` is the orchestrator's; then try the zip on a real Windows machine.

## Dependencies added
- None in `pyproject.toml`. CI installs yt-dlp.
