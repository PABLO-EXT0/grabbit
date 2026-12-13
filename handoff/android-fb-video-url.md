# Handoff: android-fb-video-url (Facebook per-video Download picks a page-level URL)

**Status:** PARTIAL (code and unit tests written; not compiled or run, no Android SDK here)
**Branch:** claude/android-fb-video-url (based on origin/main, not pushed)

## Finished goal
IDM-style download manager; Android app has an in-app browser whose per-video Download button queues the video.

## Root cause
`video_button.js` permalink() matched `a[href*="/watch/"]`, so on a Page's Watch tab it returned `https://www.facebook.com/watch/Plaannp/...`. `BrowserCompat.planVideoTap` accepted any Facebook-host link, so yt-dlp got a page-level URL ("Unsupported URL"). The page title became the job title ("Facebook Live | Facebook").

## What was done
- `core/FacebookVideoUrl.kt`: pure `facebookVideoUrl(candidates)`; accepts only URLs with a video id, canonical `https://www.facebook.com/watch/?v=<id>` (share links and fb.watch keep their form), rejects page-level and non-Facebook URLs.
- `video_button.js`: collects candidates (location, canonical, og:url, anchors up to 8 ancestors / 30 max, video-id attributes, id in URL) and a label; calls new bridge method `downloadVideoCandidates` (old methods kept).
- `BrowserCompat.planVideoTap` takes `candidates`; new `VideoTapPlan.Unresolved` for Facebook with no id: nothing is enqueued, toast shown. `BrowserDiagnostics.videoPick` logs chosen/candidates as host/path only.
- Bridge validates JSON (<=60 items, <=2048 chars each, <=100 KB).
- Title: the label from JS (aria-label / nearby heading) is used, else page title unless it starts with "Facebook", else page title. `downloadManager.enqueue` already takes `title`.

## Verify
`cd android && ./gradlew testDebugUnitTest` (tests: FacebookVideoUrlTest, BrowserCompatTest, BrowserDiagnosticsTest).

## Decisions
- Video ids must be 5-25 digits. Overloaded @JavascriptInterface avoided: new method name.
- Sniffed fbcdn mp4 is still not used directly on Facebook; resolver path always preferred.

## Known issues
- Feed posts without a visible permalink anchor give the "Tap the video to open it" toast by design.
- `Unresolved` is handled in MainViewModel too, but the screen returns before calling it.

## Desktop UA default (follow-up)
- `BrowserOptions.userAgentMode` now defaults to `DESKTOP_CHROME` for every site. Menu keeps all four choices (Desktop Chrome first, AUTO last as an opt-in "desktop for Facebook"); cycle order changed accordingly.
- UA mode is in-memory only (`BrowserOptions` object, no SharedPreferences/DataStore), so no migration is needed: every launch starts on the new default.
- `configureWebView` (main tab and popups) applies the UA and `useWideViewPort`/`loadWithOverviewMode` = true for desktop mode (false otherwise); `syncUserAgent` keeps both in step per page. It is stateless against the current UA string, so no reload loop; first load already uses the desktop UA.
- Tests updated (cycle order, default, wide viewport helper). Not run: no Android SDK here.
