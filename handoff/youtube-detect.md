# Handoff: YouTube detection (2026-12-01)

**Status:** DONE (yt-dlp route; raw streams only for older players)
**Branch / last commit:** youtube-detect (see `git log`), from main @ 4f44583. Not merged, not pushed.
**Date:** 2026-12-01

## Finished goal
IDM-style manager with segmented downloads and a browser extension that detects playing media and sends it to the app.

## Root cause
Reproduced in a fresh headless Firefox 161 profile. The current YouTube web player (SABR) does
**not** fetch `videoplayback?mime=…&range=…` chunks. It POSTs to `*.googlevideo.com/videoplayback`
with response type `application/vnd.yt-ump`: one interleaved, token-bound stream, no `itag`,
no `mime`, no `range`. `classify()` saw an unknown type and no media extension, so every
YouTube video returned `null` and the popup stayed empty. Only the other requests appear:
`generate_204`, `/api/stats/*` (204) and the UMP POSTs. UMP cannot be saved by URL, and
reimplementing it/ciphers is out of scope, so the fix is the existing yt-dlp "page" fallback.

## What was done
- `detect.js`: `googlevideo()` for host + `/videoplayback`: UMP -> `{sabr: true}`; GET with `mime=`
  -> item typed by `mime`, `range/rn/rbuf` stripped, size from `clen`, `itag`, `key = id:itag`
  (`addItem` dedupes on `key`); live segments (`live=1`/`yt_live_broadcast`) ignored.
  `pickItem` prefers a page item (video and audio are separate; yt-dlp merges).
- `background.js`: SABR -> one `kind: "page"` item per page (embed player URL when the request
  comes from a `/embed/` document); tab attribution for `tabId === -1` googlevideo requests
  (matching YouTube tab by `documentUrl`/`originUrl`, else the active one);
  `webNavigation.onHistoryStateUpdated` clears when the watch id / shorts path changes, and a
  committed URL change drops stale page items; debug flag.
- `content.js`: one line, re-places the button on `yt-navigate-finish`.
- `popup.js`: page item shows as "Download via yt-dlp".
- `manifest.json`: version 0.1.1, `webNavigation` permission. Gecko block untouched.
- Tests in `extension/tests/detect.test.js`.

## Messaging format
Unchanged. The page item is the existing `{kind: "page", url, tabTitle}` message.

## How to verify
```
node --test extension/tests/
make lint && QT_QPA_PLATFORM=offscreen make test
```
Manual: `about:debugging` -> This Firefox -> Load Temporary Add-on -> `extension/manifest.json`
(use a spare profile). Debug: on the add-on's background console run
`browser.storage.local.set({debug: true})`; every request the filter sees is then logged.

## Decisions
- `host_permissions` is already `<all_urls>`, which covers youtube.com and googlevideo.com.
- Raw `itag` items are only listed for players that still use GET chunks; downloading them
  one stream at a time gives video-only or audio-only files. No merge instruction was added to
  the message (needs app change); the page item (yt-dlp) is the merged route.
- `signatureCipher` in the player response is not read; a ciphered video never produces a
  direct URL, so it is only reachable through yt-dlp, which is the fallback anyway.

## Known issues / tech debt
- Needs yt-dlp installed; protected/age-restricted videos may fail there with yt-dlp's message.
- A page item appears once playback starts, not on page load.
- Live: manifests (`.m3u8`/`.mpd`) go through the existing manifest path; untested against a
  real HLS live stream (the live player used SABR in the test, so the page item was offered).
