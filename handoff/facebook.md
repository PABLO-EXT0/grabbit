# Handoff: Facebook video support

**Status:** DONE (desktop core and extension; Android is notes only)
**Branch / last commit:** claude/project-thread-joyspk
**Date:** 2026-12-12

## Finished goal
IDM-style manager with segmented downloads and a browser extension that detects playing media and sends it to the app. This change makes Facebook links work through the yt-dlp path.

## What was done
- `grabbit/core/streams/facebook.py`: recognises `facebook.com|www|m|web` `/share/v|r|p/` and `fb.watch`, follows the redirects by hand with httpx (GET, 8 hops, 10 s, browser UA), returns the real URL. A `/login/` or `/checkpoint` hop raises StreamError "Facebook needs you to be logged in: enable browser cookies in settings and retry." Network errors keep the original URL. A job Cookie header is sent to Facebook hosts only.
- `ytdlp.py` (`download_ytdlp`) and `playlist.py` (`_ask_ytdlp`) resolve before running yt-dlp. `explain()` and `_explain()` map `[facebook]` login errors ("registered users", "log in to continue", "No video found. Check if this post is accessible") to the same advice.
- Extension `detect.js`: video/audio chunks from fbcdn.net/facebook.com/fb.watch classify as `{page: true}`; `background.js` treats that like SABR and lists the page (kind "page", yt-dlp). No broken per-chunk or blob entries.
- Tests: `tests/test_facebook.py` (local redirecting server), playlist mapping cases, `extension/tests/detect.test.js`.

## How to verify
```
uv run pytest -q tests/test_facebook.py tests/test_playlist.py
uv run ruff check
node --test extension/tests/*.test.js
```

## Decisions
- Cookies for the resolve step come only from the job's Cookie header (desktop yt-dlp uses `--cookies-from-browser`, whose cookies Grabbit cannot read for Chrome). Without them, a signed-out share link reports the login advice; the user must enable browser cookies, and yt-dlp still gets them for the resolved URL. Caveat: the resolve step itself is unauthenticated, so a share link that needs a login always reports the advice, even with browser cookies enabled. If that proves wrong in practice, the resolve step should read cookies from the chosen browser (Firefox copy exists in `streams/firefox.py`).
- The real share link was never requested.

## Review fix
- `follow` checks every hop, the first included, before requesting it: https and a Facebook host only (facebook.com subdomains, mbasic, fb.watch). A failing hop (other host, http, file://, invalid URL), httpx errors and the 8-hop limit all return the original URL; the cookie and login-page detection apply to Facebook hosts only. Tests reach a local server through the `trusted` parameter (hosts allowed over http), never set in production.

## Follow-ups
- Browser cookies (Firefox-only read in streams/firefox.py) are not used for the resolve step, so login-gated share links give the login advice.
- Android needs the same resolve step (see below).

## Known issues
- Not run here: tests/test_desktop, gui, ipc, playlist_gui, update_gui (no libEGL in sandbox). 9 test_streams failures plus test_host need real yt-dlp or the GUI stack and fail on main too.

## Android (not edited, cannot build here)
- DownloadManager.kt `inferKind()` (~351-358): unknown URLs become YTDLP, so share and fb.watch links reach yt-dlp unresolved. Add the same resolve (redirect follow, max 8 hops, login hop gives the advice) before YtDlpEngine.download, and in PlaylistExtractor.
- Use the WebView CookieManager jar (BrowserSession) for the resolve request, facebook hosts only.
- Add the Facebook login mapping to `YtDlpEngine.errorMessage()` (Android wording: use the Browser tab).

## Dependencies added
- None.

## Android (implemented, not compiled here; CI android job compiles)
- `core/FacebookResolver.kt`: Kotlin mirror of streams/facebook.py (share regex, 8-hop manual redirect follow via OkHttp, https + Facebook hosts checked before every hop, Cookie only to those, login page raises `LoginRequiredException`, any other failure returns the original URL). Called from `YtDlpEngine.download` (`resolveShareLink`) with the WebView cookies when the job carries the browser-session marker. PlaylistExtractor is not changed.
- `YtDlpEngine.errorMessage` maps Facebook login errors ("You must log in", "registered users", "No video found. Check if this post is accessible") to a "log in in the Browser tab" message.
- Cookie bug confirmed by reading Python's cookiejar: the domain `.www.facebook.com` matches neither `www.facebook.com` nor `facebook.com`. `BrowserSession.cookieFile` now writes a host-only row for the host and a `.parent` domain row (www./m./web./mbasic. dropped), so facebook.com and www.facebook.com cookies reach yt-dlp. Affects all sites (ParsingTest updated).
- Browser tab: an extended "Download" button (above the existing sniffed-media FAB) shows on any http(s) page once loading reaches 100%; it calls `onDownloadCurrentPage` (page URL + WebView cookies). No `<video>` polling.
- Tests: `FacebookResolverTest`, `ParsingTest`.

## Desktop follow-ups (cookies for share links, page title as name)
- Decisions: `facebook.resolve(..., browser=)` now reads the Facebook cookies of the configured browser (`cookies_from_browser`) when the job has no Cookie of its own. Only Firefox: `firefox.site_cookie` reads a private copy of the normal-tab rows (facebook.com and subdomains, unexpired), sends them over https to Facebook hosts only (existing `follow` check), never logs them or puts them in errors. Chrome-family (and others): no decryption; a login redirect gives `LOGIN_VIA_PAGE` ("open the video on facebook.com and use the Download button"). Browser off: the old advice. A Cookie from the job still wins.
- Page title: new nullable `jobs.title` column (added on open), `Manager.add(title=)`, `AppService.add_download(title=)`. `ipc_server._add` passes the sanitised title (`base.title_name`: no path chars/controls, 100 chars) for `kind: page`. It names the file only when yt-dlp's title is ""/"NA" (`_titled`) and replaces `download` as the first name when the URL path is empty (`output_name`). yt-dlp's real title still wins.
- Gaps: not run against real Facebook. Chrome-family share links still need the extension page route. A non-string `title` in a page message is now rejected. tests/test_ipc.py not run here (no libEGL); the new IPC test is unverified.
