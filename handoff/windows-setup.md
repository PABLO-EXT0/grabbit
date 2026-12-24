# Handoff: one setup program for Windows (1.6.12)

**Status:** DONE, in a pull request; not merged, tagged or released (PABLO merges)
**Branch:** claude/project-thread-2in6ne
**Date:** 2026-12-24

## Finished goal
A desktop and Android download manager with a browser extension that detects playing media.
Windows users download one file, `Grabbit-Setup.exe`, and install nothing else by hand.

## What was done
- `packaging/setup.nsi` (NSIS) carries what the zip holds and runs the same
  `install_windows.ps1`; it adds an entry under Installed apps and an uninstaller, which keeps
  `data` unless told otherwise.
- `grabbit/core/toolbox.py`: the installed Windows app fetches ffmpeg, ffprobe and Deno on its
  first start. Fixed versions with their SHA-256. Downloads that need one wait for it.
- `yt-dlp[default]`: brings `yt-dlp-ejs`, which yt-dlp runs in Deno for YouTube. Until now the
  packaged yt-dlp had neither.

## How to verify
```
uv run ruff check . && uv run ruff format --check .
QT_QPA_PLATFORM=offscreen uv run pytest
```
The `build` job of the workflow makes the setup, installs, refuses while Grabbit runs, fetches
the real tools, and uninstalls (`tests/windows_setup.py`, `tests/windows_tools.py`).

## Decisions
- `Grabbit-windows-x64.zip` stays on every release: installed copies update from it, and Orbit
  downloads it by name.
- Fixed tool versions rather than "latest", so that nothing unchecked ever runs. To move to a newer
  one, change its address and checksum in `toolbox.py`; installed copies follow on their next start.
- Only Windows: Linux has package managers.

## Known issues
- Not code-signed: SmartScreen warns, and Smart App Control can block it.
- The windows of the setup were only run silently (`/S`) in CI.
- Chrome, Edge and Brave still need the extension loaded by hand; it is not in their store.

## What's next
After the release that first has `Grabbit-Setup.exe`, point the website's Windows button to it.

## Dependencies added
`yt-dlp[default]`: brotli, mutagen, pycryptodomex, requests, urllib3, websockets, yt-dlp-ejs.
CI installs NSIS.
