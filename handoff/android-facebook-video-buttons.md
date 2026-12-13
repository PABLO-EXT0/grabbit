# Handoff: Android Facebook rendering + per-video Download buttons

**Status:** PARTIAL (not compiled or run: no Android SDK in the session)
**Branch / last commit:** claude/project-thread-hcawym (see git log)
**Date:** 2026-12-13

## Finished goal (restated so a fresh session has the full picture)
IDM-style download manager (segmented, resumable downloads) with a browser extension that detects playing media and sends it to the app. On Android the in-app browser sniffs media requests and queues downloads; this change makes Facebook render and adds per-video buttons like the desktop extension.

## What was done in this phase
- Black screen fixes (root cause UNCONFIRMED, these are the likely causes): Chrome Mobile user agent (no "; wv", no "Version/x.y"), databaseEnabled, third-party cookies, mixed content COMPAT, algorithmic darkening off (API 33+) / forceDark off (API 29-32), white WebView background. Applied to main and popup WebViews through one `configureWebView`.
- NavigationPolicy and onPageStarted/shouldOverrideUrlLoading reviewed: http(s) is allowed, nothing cancels the main load. No change.
- Removed the floating extended "Download" FAB. Kept the badge FAB and `downloadBrowserPage` (still used by the sheet's "Download Page Video" button and the bridge).
- Added `assets/video_button.js` (per-video button in a closed shadow root, MutationObserver, scroll/resize/700 ms polling, window flag against double injection), injected from onPageFinished and onProgressChanged (>=30%).
- Added `GrabbitBridge.downloadVideo(String?)` JavascriptInterface on the main WebView. Uses the WebView's own URL, validates input, posts to the main thread. Direct http(s) media-file URLs are enqueued with cookies/UA/Referer; blob:/empty/MSE enqueue the page URL (yt-dlp). Toast "Download queued"; stays on the Browser tab.

## How to verify
```
cd android && ./gradlew testDebugUnitTest   # BrowserCompatTest, NavigationPolicyTest, BatchAndSniffTest
```
Manual: open m.facebook.com, confirm page renders, play a video, tap the gold Download button.

## Files / modules added or changed
- core/BrowserCompat.kt: user agent function
- core/VideoBridge.kt: GrabbitBridge class and URL classification
- assets/video_button.js: overlay script
- ui/screens/BrowserSnifferScreen.kt, MainActivity.kt, ui/MainViewModel.kt (downloadVideoFromPage; header/kind helpers extracted from onMediaSniffed)
- test/.../core/BrowserCompatTest.kt

## Decisions made (and why)
- androidx.webkit is not a dependency, so SDK_INT-guarded WebSettings calls are used.
- Bridge is not added to the popup WebView (scope).
- origin/main (not stale local main) was the base, since it contains PR #4/#5.

## Known issues / tech debt
- The bridge is exposed to every frame in the page, including third-party iframes; input is validated and the page URL is never taken from the page.
- Overlay is hidden in fullscreen video (host lives in the document, not the fullscreen element).
- Unverified on device; if Facebook is still black, check chrome://inspect logs and consider hardware acceleration/layer type.

## What's next
- **Next phase:** none planned
- **Prerequisites it can rely on:** `VideoBridge.directMediaUrl`, `MainViewModel.downloadVideoFromPage`
- **Watch out for:** Facebook player markup changes (blob: srcs always go through yt-dlp)

## Dependencies added
- None
