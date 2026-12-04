# Handoff: desktop parity and release 1.0.0

**Status:** DONE (Windows update from 0.3.0 and Android Wi-Fi holding not verified, see below)
**Branch / last commit:** `desktop-1.0`, merged into `main`; tag `v1.0.0` @ f729b50
**Date:** 2026-12-04

## Finished goal
A download manager with segmented, resumable downloads on Windows, Linux and Android, and a
browser extension that detects playing media and sends it to the computer app. 1.0.0 publishes
all of it in one GitHub release, with updates for the app, the Firefox add-on and Android.

## What was done
- Desktop: status/type/site filters, search, sorting, total speed, file actions, batch add with
  quality (down to audio only), notification opens the file, wait on metered networks, gentle
  page downloads, page downloads named after the title, retry on HTTP 410.
- Merged the Android app, its signing and updater, and GPL-3.0 (see `android-release.md`).
- Published https://github.com/PABLO-EXT0/grabbit/releases/tag/v1.0.0: Windows zip, Linux
  tarball, Chrome zip, signed Firefox `.xpi`, `updates.json`, signed APK, `SHA256SUMS`.

## Verified
- Local: pytest 547 passed, 7 skipped; ruff; 44 extension tests; 40 Android unit tests;
  `tests.firefox_e2e` (rerun on f729b50) and `tests.e2e` (run before the version bump).
- CI: manual run 47366730451 and tag run 47367986056, all jobs green.
- Published assets downloaded: all checksums match; app, extensions and APK report 1.0.0; the
  `.xpi` carries Mozilla's signature; APK cert SHA-256 starts `329f4f9a`, as in `android-release.md`.
- Linux update: the packaged 0.3.0 installed in a temporary HOME, then 0.3.0's updater (run from
  its tagged source, offscreen, install button clicked) fetched the real release; the installed
  program and native host answered 1.0.0 afterwards.
- Firefox update: the signed 0.3.0 `.xpi` in a temporary headless profile found and installed
  1.0.0 through its `update_url`.
- Android update: the CI-signed 0.4.0 on a phone updated itself to the released 1.0.0.
- On a phone (debug test copy, local server): audio only, open, share, rename, download again,
  delete with and without the file.

## Not verified
- Windows: no update from a real 0.3.0 install. CI covers update, install and restart with the
  new zip against a local server only.
- Android: waiting for Wi-Fi; "Check for updates" inside 1.0.0 after the update.
- Desktop: pause on metered networks on a really metered connection.
- Chrome: self-reload after the real update.

## 1.1.0 and the installs (same day)
- 1.1.0 is 1.0.0 with only the version bumped (Android versionCode 10100), published so the user
  can try auto-update. Tag run 47371821858 green; downloaded assets match `SHA256SUMS`, APK has
  the same certificate. Before tagging: pytest 547 passed, 7 skipped; ruff; 44 extension tests.
- Laptop: released 1.0.0 installed over 0.3.0 and started; backup of the old data folder and
  launcher files in `~/grabbit-backup-2026-12-04/`. Left on 1.0.0.
- Phone: already on 1.0.0 from the update test, byte-identical to the released APK, so nothing
  was uninstalled. Left on 1.0.0.
- Firefox add-on: not installed by this session; the 1.0.0 `.xpi` stays on the v1.0.0 release.

## Files / modules added or changed
- `grabbit/app/joblist.py`: filtering, sorting, pasted links
- `grabbit/app/{window,service,dialogs,playlist_dialog,__main__,theme}.py`: the new list and actions
- `grabbit/core/`: rename, delete with file, audio only, page downloads, 410 retry
- `tests/test_joblist.py`, `tests/test_gui_list.py`: new tests
- `docs/superpowers/specs/2026-12-04-desktop-parity-design.md`: choices

## Decisions (and why)
- Filter chips above the table and the three extras were picked by the user.
- Not on desktop: share sheet, built-in browser, thumbnails, date headings.

## Known issues / tech debt
- Android: one audio-only download was saved as `... (1).m4a` with no original beside it;
  cosmetic, cause not looked into.
- The 42 entries missing from the Android list: the user removed them.
- CI warns about Node 20 actions and the deprecated `setup-java@v4`.
- The keystore is the user's; losing it ends Android updates.

## What's next
- Nothing required. For the next release: bump `grabbit/__init__.py` and
  `extension/manifest.json`, run `uv sync --reinstall-package grabbit`, tag `vX.Y.Z`.

## How to verify
```
gh release download v1.0.0 -D <empty folder> && (cd <that folder> && sha256sum -c SHA256SUMS)
uv run pytest && uv run ruff check . && node --test extension/tests/*.test.js
```

## Dependencies added
None.
