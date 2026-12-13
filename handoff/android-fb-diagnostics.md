# Handoff: android-fb-diagnostics (black Facebook page: fix attempt + diagnostics)

**Status:** PARTIAL (code written, not compiled: no Android SDK in the sandbox)
**Branch / last commit:** claude/android-fb-diagnostics @ see git log
**Date:** 2026-12-13

## Finished goal (restated so a fresh session has the full picture)
IDM-style manager with segmented, resumable downloads and a browser extension (and Android in-app browser) that detects playing media and sends it to the app.

## What was done in this phase
- Fix attempt: main and popup WebViews are built through `newWebView()` with a light `ContextThemeWrapper` (`Theme_Material_Light`), so `prefers-color-scheme` is light. Facebook's black page is suspected to come from the dark app theme.
- Diagnostics: `core/BrowserDiagnostics` ring buffer (200 lines) fed by console messages, onReceivedError, onReceivedHttpError (capped), onRenderProcessGone, onCreateWindow, main-frame navigation decisions, injected-script errors, and a JS page summary (onPageFinished and +3s) plus view size/visibility/alpha. `WebView.setWebContentsDebuggingEnabled(true)`.
- Browser menu: Copy diagnostics, Share diagnostics, Video buttons on/off, User agent (cycles Chrome mobile / WebView default / Desktop Chrome), Page theme Light/Dark. Each switch rebuilds the WebView and reloads the page.

## How to verify
```
cd android && ./gradlew testDebugUnitTest
```
On the phone: open facebook.com/watch/?v=..., menu -> Copy diagnostics, paste it. Look at the `summary.*` lines: `dark`, `bodyBg`, `textLen`, `bodyChildren`, `videos`. Then flip the switches one at a time. Or use chrome://inspect on a PC.

## Files / modules added or changed
- android/app/src/main/java/com/grabbit/android/core/BrowserDiagnostics.kt: ring buffer + summary script
- .../core/BrowserCompat.kt: `desktopChromeUserAgent`, `userAgentFor`, `UserAgentMode`, `BrowserOptions` (session-only switches)
- .../ui/screens/BrowserSnifferScreen.kt: wiring, menu, themed WebViews
- tests: BrowserDiagnosticsTest, BrowserCompatTest (new UA tests)

## Decisions made (and why)
- Switches are session-only (in-memory `BrowserOptions`), not persisted: simplest, and they are for debugging.
- onRenderProcessGone returns true and rebuilds the WebView, at most 3 times per screen instance.
- Video script is wrapped in try/catch so synchronous throws are logged.

## Known issues / tech debt
- Never compiled or run. Check imports and the `key { AndroidView(onRelease) }` block first.
- A ContextThemeWrapper context is not an Activity; features that cast `view.context` to Activity (file chooser) would break, none exist here.
- Interpreting `summary` is manual: if `dark=false` and the page is still black, the theme was not the cause.

## What's next
- **Next phase:** none planned; act on the diagnostics from the phone.
- **Prerequisites it can rely on:** `BrowserDiagnostics`, `BrowserOptions`.
- **Watch out for:** remove or gate `setWebContentsDebuggingEnabled(true)` before release.

## Dependencies added
- None.
