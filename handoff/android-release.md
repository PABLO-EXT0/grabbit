# Handoff: Android release (signing, upload, auto-update)

**Status:** PARTIAL: built, signed in CI and pushed; publishing belongs to the 1.0 release session.
**Branch / last commit:** `origin/android-release`; code and CI at 772a287, this file on top.
**Date:** 2026-12-04

## Goal
Grabbit's Android app (`com.grabbit.android`) ships as a signed APK on the GitHub release,
next to the desktop builds and the Firefox extension, and updates itself from there.

## What was done
- Release signing from env or `keystore.properties`; no debug-key fallback.
- arm64-v8a only. Version comes from `grabbit/__init__.py`.
- In-app updater with the rules of `grabbit/core/update.py`, then Android's installer.
- CI job `android`; the release job adds the APK to the release and to `SHA256SUMS`.
- GPL-3.0 `LICENSE` (youtubedl-android is GPL-3.0), README section.

## Verified
- CI run 47359610873 (manual run on `android-release`, 772a287): all build and test jobs green,
  release job skipped (no tag).
- Its APK: `com.grabbit.android` 0.4.0 (400), arm64-v8a, 35.6 MB, signed `CN=Grabbit`,
  cert SHA-256 `329f4f9a965c19564e24f15640973ff1718a79191b6fd3f261a1e9dc7a281bf5`.
  So the two repository secrets work. Every later release must show the same digest.
- Local: 37 Android tests, ruff, node extension tests; release and desktop-update pytest pass.
- On a phone: a debug test copy updated 0.4.0 → 0.4.1 from a local server through Android's
  installer, and the new version checked again. The copy, server and `adb reverse` are removed.

## Not verified
- A signed release downloaded from GitHub updating a signed install (needs two published releases).
- The CI-signed APK has not been installed or run anywhere.
- On device: open, share, rename, delete, multi-select, redownload, audio only,
  waiting for Wi-Fi, notifications. Also see `android-antigravity.md` (its "debug-signed" note
  is outdated).

## For the release session
- Set `__version__` and `extension/manifest.json` to the new version, then run
  `uv sync --reinstall-package grabbit` (stale metadata fails one version test). Android follows.
- Tag `vX.Y.Z`; `scripts/check_version.py vX.Y.Z` must pass.
- After publishing: download the APK, check it against `SHA256SUMS` and the cert digest above.
- Release notes: short, no site names.

## Decisions (accepted by the user)
Name "Grabbit", id `com.grabbit.android`, replaces the older local `android` port, arm64 only,
repo licensed GPL-3.0. Version 0.4.0 is superseded by 1.0.0.

## Known issues / tech debt
- Keystore is the user's (`~/grabbit-release.jks`, alias `grabbit`). Losing it ends updates.
- The phone's installed Grabbit is a debug-signed build with data: the signed APK cannot install
  over it. Uninstalling erases its list and settings: ask the user first.
- Reported 84 → 42 list entries on the phone: code reading found deletion only behind the confirmed
  remove dialog, no destructive migration. The user has not said whether they removed them.
- CI warns that some actions target Node 20 and `setup-java@v4` is deprecated.

## How to verify
```
cd android && gradle testDebugUnitTest assembleRelease   # Gradle 8.10.2; unsigned without a key
gh workflow run Build --ref android-release              # signed APK as artifact grabbit-android
apksigner verify --print-certs Grabbit-android-arm64.apk # digest above
```

## Dependencies added
None at runtime; `mockwebserver` was already a test dependency of the Android app.
