# Handoff: keep-awake (Wake toggle, Android)

**Status:** PARTIAL (code + tests written; Gradle build could not run in this sandbox)
**Branch / last commit:** claude/project-thread-yt4elc
**Date:** 2026-12-20

## Finished goal (restated so a fresh session has the full picture)
IDM-style manager with segmented, resumable downloads and a browser extension that detects playing media and sends it to the app. The Android app adds a Wake toggle so the screen stays on while downloading.

## What was done in this phase
- Persisted `keepAwake` setting (DataStore, default off).
- Wake icon button (Visibility / VisibilityOff, accent tint when on) in the DownloadsScreen top bar.
- MainActivity sets/clears `FLAG_KEEP_SCREEN_ON` via DisposableEffect when `shouldKeepScreenOn(enabled, runningCount)`.
- JUnit test for the decision function.

## How to verify
```
cd android && gradle testDebugUnitTest assembleDebug
```
Expected: KeepAwakeTest (4 tests) passes, APK builds. NOT run here: plugin resolution failed (offline; network 429 from Maven).

## Files / modules added or changed
- core/KeepAwake.kt: `shouldKeepScreenOn`
- data/prefs/SettingsRepository.kt, ui/MainViewModel.kt: setting + setter
- ui/screens/DownloadsScreen.kt: toggle button
- MainActivity.kt: window flag effect
- test core/KeepAwakeTest.kt

## Decisions made (and why)
- "Active" = JobStatus.RUNNING only (queued/paused don't hold the screen).
- FLAG_KEEP_SCREEN_ON is ignored by Android when the activity is not visible and never blocks the power button, so manual lock still works.

## Known issues / tech debt
- Not compiled; unverified UI.

## What's next
- **Next phase:** none
- **Watch out for:** compile check of the icon imports.

## Dependencies added
- None
