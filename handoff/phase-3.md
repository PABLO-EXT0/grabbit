# Handoff: Phase 3 (Extension: media detection)

**Status:** DONE
**Branch / last commit:** phase-3 @ 396d385 (code; this handoff is committed on top)
**Date:** 2026-12-01

## Finished goal (restated so a fresh session has the full picture)
An IDM-style desktop download manager (Linux first) with fast, segmented, resumable transfers,
plus an MV3 browser extension that detects playing media (mp4/webm/HLS/DASH) and sends it to the
app in one click. HLS/DASH end up as one playable mp4. DRM is detected and refused, never bypassed.

## What was done in this phase
- MV3 extension in `extension/`: detection from response headers, per-tab list, badge, popup,
  floating "Download" button over videos, `sendToApp` stub that only logs
- 12 Node tests for the detection logic
- Branched from `main` at 6dfa8a8 (phases 0 and 1 merged)

## How to verify
```
node --test extension/tests/   # 12 pass (Node 26.13.1)
make lint && make test         # ruff clean, 70 passed
```
Manual check: **not done by a person in a desktop browser.** It was run as a throwaway script
(not committed) in Playwright's headless Chromium 153 with the unpacked extension and a local
server. Passed:
- page with `<video src=clip.mp4>`: badge `1`, popup lists title, name, type and size
- popup button and floating button (real mouse click) both log through the stub, with 1 cookie
- reload keeps 1; a page without media and `chrome://version` clear the list
- direct navigation to the mp4, video in an iframe, and an HLS page (one `hls` item, segment
  counted on it, no entry of its own)
- Chrome reports no manifest errors, runtime errors or install warnings

The popup was opened as a tab with `chrome.tabs.query` replaced to point at the video tab, so the
real toolbar popup was not clicked. **Firefox, Brave and Google Chrome were not tried.**

Still to do by hand: chrome://extensions → Developer mode → Load unpacked → `extension/`, open a
page with a plain mp4 video, expect badge 1 and the item in the popup. Stub output is in the
service worker console (link on the extension's card).

## Files / modules added or changed
- `extension/manifest.json`: MV3 manifest, Chrome and Firefox
- `extension/detect.js`: pure logic: `classify`, `addItem`, `groupSegment`, `pickItem`, formatting
- `extension/background.js`: webRequest listener, per-tab store, badge, cookies, messages
- `extension/bridge.js`: `sendToApp(item)` stub
- `extension/content.js`: floating button
- `extension/popup.html`, `popup.js`: list of detected items
- `extension/package.json`: only marks the files as ES modules for Node
- `extension/tests/detect.test.js`
- removed `extension/.gitkeep`

## Decisions made (and why)
- Cookies are read when the user clicks Download, not at detection: they are fresher and never
  sit in extension storage. They come from the tab's own cookie store. Values are never logged.
- The list is cleared when a new main-frame response arrives (not on redirects, 204 or
  attachments), so it stays ordered with detection. Non-http tab URLs also clear it.
- `pageUrl` (the Referer) is the tab's URL, also for media inside iframes. For a media file
  opened directly it is the file's own URL.
- Segments are `.ts`/`.m4s`, `video/mp2t`, `video/iso.segment`, or names like `seg-12.mp4`.
  Each is counted (`segments`) on the manifest in the closest directory above it, else dropped.
- 206 responses use the Content-Range total as the size. Unknown sizes are kept.
- The floating button sends the item matching the video's `currentSrc`, else the first manifest,
  else the largest item. It ignores synthetic clicks from page scripts.
- At most 100 items per tab (oldest dropped).
- Firefox: manifest has both `service_worker` and `scripts`, `extraHeaders` is only passed where
  supported, gecko id is `grabbit@grabbit.local`, minimum version 128.

## Known issues / tech debt
- Sites that fetch one stream as many URLs without a segment-like name (for example YouTube's
  range parameters) will list many entries.
- A real file named like a segment (`chunk1.mp4`) is hidden. Segments on another host or path
  than their manifest are not counted on it.
- Big `application/octet-stream` responses without a media extension are not flagged (PLAN.md
  mentions them; the phase file does not).
- Master and variant playlists are listed separately. DRM is not detected yet.
- Referer is not the iframe's URL; partitioned (CHIPS) cookies are not collected.
- In-page (pushState) navigation does not clear the list. Navigations that make no network
  request (back/forward cache, a site's service worker) are expected to keep the old list too
  (not tested).
- A tab title that changes after detection is not updated.
- The floating button is hidden in fullscreen and repositions every 500 ms. Tabs open before
  the extension was installed or reloaded need a page reload.
- In one first run, a page opened immediately after a fresh install was not detected within 2 s;
  with a 3 s pause after install it was. Likely listener startup; not investigated further.
- No toolbar icon yet.

## What's next
- **Next phase:** 4 (Native messaging bridge + IPC), after phases 2 and 3 are merged
- **Prerequisites it can rely on:** replace the body of `sendToApp(item)` in `bridge.js`.
  `item` = `{url, kind: "video"|"audio"|"hls"|"dash", contentType, size|null, tabTitle, pageUrl,
  userAgent, segments?, cookies: chrome.cookies.Cookie[]}`. Return `{ok: true}` or
  `{ok: false, error}`; drop `stub` so the popup and button say "Sent".
- **Watch out for:** map `pageUrl`/`userAgent`/`tabTitle` to the host's `referer`/`user_agent`/
  `title`, and build the Cookie header from `cookies`. The core rejects non-ASCII header values,
  so encode the Referer. The floating button shows only "Failed, reload page" on any error and
  needs the planned toast. `nativeMessaging` is already in the manifest; Chrome's extension ID
  for `allowed_origins` depends on the load path unless a `key` is added to the manifest.

## Dependencies added
- None.
