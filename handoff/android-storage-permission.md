# Handoff: Android storage permission on Android 8/9, Python upgrade plan

**Status:** PARTIAL (code done, not run on a device or emulator)
**Branch:** claude/project-thread-87yqez
**Date:** 2026-12-09

## Finished goal (restated so a fresh session has the full picture)
An IDM-style download manager with segmented, resumable downloads, a browser extension that detects playing media and sends it to the app, and an Android app that does the same on a phone.

## What was done
- Android 8 and 9 (API 26 to 28): the app asks for storage permission at start. Before, it never asked, so saving to Downloads failed after every finished download on those versions (the manifest declared the permission but nothing requested it).
- Without the permission a download fails before it starts, with "Grabbit may not save to Downloads. Allow Storage for Grabbit in Android settings, then retry." The same check runs again when the file is saved, in case the permission was withdrawn meanwhile; the finished file then stays in staging.
- A failed copy to Downloads on Android 8/9 no longer leaves a partial file there, and a folder that cannot be created is reported.
- Plan for moving off Python 3.11: `docs/android-python-upgrade.md`.

## How to verify
```
cd android && ANDROID_HOME=/path/to/sdk gradle testDebugUnitTest assembleDebug
```
CI's `android` job runs the same. On an Android 8 or 9 emulator: fresh install shows the storage dialog; "Deny" then a download fails with the message above; allowing it in Settings and retrying saves to Downloads/Grabbit.

## Files changed
- android/app/src/main/java/com/grabbit/android/core/StorageHelper.kt: permission check, message, cleanup on failed copy
- android/app/src/main/java/com/grabbit/android/MainActivity.kt: request at start on Android 8/9
- android/app/src/main/java/com/grabbit/android/engine/YtDlpEngine.kt, SegmentedDownloader.kt: check before downloading
- android/app/src/test/java/com/grabbit/android/core/StorageHelperTest.kt: which Android versions need it
- docs/android-python-upgrade.md: the plan

## Decisions made (and why)
- Ask at start, like the notification permission, rather than on the first download: the download runs in the service, which cannot show the dialog.
- Fail before downloading rather than after: nothing is fetched that could not be saved.
- No in-app button to open the permission settings; the error text says where to go. Can be added if wanted.

## Known issues / tech debt
- Not built or run here: this session had no Android SDK. Relies on CI's `android` job.
- Opening a finished file on Android 8/9 still says "Open it from your file manager" (needs a FileProvider; unchanged).
- Python 3.11: see the plan. Step 1 there (roll back a yt-dlp update that cannot run) should be done well before mid 2027.

## Dependencies added
- None.
