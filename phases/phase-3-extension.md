# Phase 3: Extension - media detection
**Goal:** An MV3 extension that reliably spots playing media and lists it. (Sending to the app comes in Phase 4; stub it.)

## Tasks (extension/)
- `manifest.json` (MV3): permissions `webRequest`, `tabs`, `storage`, `cookies`, `activeTab`, `scripting`, `nativeMessaging`; host permissions `<all_urls>`
- `background.js` service worker: `webRequest.onHeadersReceived` with `["responseHeaders","extraHeaders"]` (observe only)
  - Flag: `Content-Type` video/* or audio/*, URL ext `.mp4 .webm .mkv .mov .m4a .mp3`, manifests `.m3u8` and `.mpd` (also by content-type `application/vnd.apple.mpegurl`, `application/dash+xml`)
  - Ignore tiny responses (<100 KB) except manifests; ignore segment-like URLs (`.ts`, `.m4s`) as separate entries (group under their manifest when possible)
  - Per-tab store (`chrome.storage.session`), dedupe by URL, clear on navigation
  - Record: url, type, size, tab title, page URL (Referer), User-Agent
  - Collect cookies for the URL via `chrome.cookies.getAll`
- Toolbar badge with count of detected items per tab
- `popup.html/js`: list items (title, type, size), per-item "Download" button
- `content.js`: floating "Download" button over `<video>` elements when something was detected for that tab
- `sendToApp(item)` stub in `bridge.js` that currently just logs (Phase 4 replaces it)
- Unit tests for the detection logic (pure functions in `detect.js`, tested with Node's built-in test runner)

## Acceptance
```
node --test extension/tests/
# manual (record in handoff): load unpacked in chrome://extensions, open a page with a plain <video src=...mp4>, badge shows 1, popup lists it
```

## Out of scope
Native messaging, any downloading.
