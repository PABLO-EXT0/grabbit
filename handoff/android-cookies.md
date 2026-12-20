# Handoff: Android sign-in cookies

**Status:** PARTIAL (code written and read through; Android unit tests NOT RUN, no Android SDK here)
**Branch / last commit:** claude/android-cookies @ see `git log -1`
**Date:** 2026-12-20

## Finished goal (restated so a fresh session has the full picture)
IDM-style download manager with segmented, resumable downloads and a browser extension that detects playing media and sends it to the app. Android is the mobile half; this adds the cookies.txt sign-in the desktop already has.

## What was done in this phase
- Settings > "Sign-in cookies": import a cookies.txt (document picker), shows "N cookies for M sites", Clear button.
- Cookies are parsed (Netscape, `#HttpOnly_` lines) and stored in `noBackupFilesDir/saved_cookies.txt` (app-private, excluded from backup).
- `Cookies.forUrl(url, useWebView)` is now the single answer to "which Cookie header goes to this URL": saved cookies for that host merged with the WebView's; WebView wins on a name clash. Used by MainViewModel, SegmentedDownloader (fetch default, Net hop 0 and redirects, freshLink), YtDlpEngine (KVS page, per-hop session, Facebook share, yt-dlp temp cookie file), PlaylistExtractor (via MainViewModel), KvsResolver/KvsPage (via callers) and the sniffer's media cookies.
- Saved cookies apply to every download, not only ones started in the Browser tab; the WebView's cookies still only when the job carries `BrowserSession.HEADER`.
- Host scoping mirrors `grabbit/core/cookiefile.py` `header_for()`: host-only vs domain cookies, secure only on https, expired skipped, path rule, most specific path first.
- Sign-in message: the "web page instead of the file" errors append "No sign-in is saved for <host>. Sign in on the Browser tab, or import a cookies.txt in Settings > Sign-in cookies." when no cookie (saved or browser) exists for that host. `SIGN_IN` and Facebook `LOGIN_REQUIRED` texts also mention the import.
- Cookie names/values are never logged or put in messages.

## How to verify
```
cd android && gradle testDebugUnitTest --offline   # NOT RUN here: Android Gradle plugin unavailable offline
```
Expected: new `core/CookiesTest.kt` (parser, host scoping, merge, store, hint) passes with the existing tests.
By hand: Settings > Import cookies.txt, then download from a signed-in site without opening the Browser tab.

## Files / modules added or changed
- core/Cookies.kt: SavedCookie, CookieFile (parse/serialize/headerFor/merge), Cookies (store, forUrl, withSignInHint)
- GrabbitApp.kt: `Cookies.init(noBackupFilesDir)`
- ui/MainViewModel.kt, MainActivity.kt, ui/screens/SettingsScreen.kt: import/clear UI and status
- engine/SegmentedDownloader.kt, engine/YtDlpEngine.kt, core/FacebookResolver.kt: merged cookies, hint text
- ui/screens/BrowserSnifferScreen.kt: sniffed-media cookies use the merge
- test core/CookiesTest.kt

## Decisions made (and why)
- Importing replaces the previous saved cookies (simple, predictable); a file with no valid cookies changes nothing.
- Saved cookies are sent by exact host rules, not by "same registrable site"; the existing site-level rule for the job's own Cookie header is unchanged.
- Did not touch DownloadManager.kt, SpacedGate.kt, InBrowser.kt or pacing/lazy-link code. InBrowserDownloader keeps its WebView-only cookieFor default except where it calls SegmentedDownloader.fetch (merged default is not passed there; it passes its own lambda).

## Known issues / tech debt
- Not compiled or run: check imports and the `Net` constructor change first if CI fails.
- A cookies.txt over 5 MB is rejected as "could not read".
- InBrowserDownloader.viaStorage uses its own WebView-only `cookieFor`; saved cookies still reach the file via `Net`'s host-scoped saved lookup.

## What's next
- **Next phase:** none planned
- **Prerequisites it can rely on:** `Cookies.forUrl`, `Cookies.withSignInHint`
- **Watch out for:** new network code should call `Cookies.forUrl`, never CookieManager directly.

## Dependencies added
- none
