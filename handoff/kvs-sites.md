# Handoff: KVS (kt_player) site support

**Status:** DONE
**Branch:** claude/project-thread-cid7io (released as 1.5.0)
**Date:** 2026-12-19

## Finished goal (restated so a fresh session has the full picture)
GrabBit is an IDM-style download manager (Python core + PySide6 app), an MV3 browser extension that detects playing media and sends it to the app, and an Android app. This work adds sites built on Kernel Video Sharing (KVS, `kt_player`): single videos, model/creator profiles, playlists and other listings with pagination.

## What was done
- Desktop: `grabbit/core/streams/kvs.py` parses the player's flashvars (variable name is random, found from the `kt_player(...)` call), decodes `function/0/` URLs with `license_code` (port of yt-dlp's `_kvs_get_real_url`), lists video links across pages (rel=next links and KVS ajax `data-block-id`/`data-parameters`), and detects bot-challenge pages. `playlist.list_playlist` and `ytdlp.download_ytdlp` try it for KVS-shaped URLs and fall back to yt-dlp otherwise.
- Extension: `extension/kvs.js` (same parser) plus a "Download all videos" control on listing pages and best-quality per-video buttons on video pages. The crawl runs inside the user's tab, so sites behind a browser check (e.g. Bunny Shield) work there. `background.js` handles `kvsBatch` / `kvs` messages.
- Android: `core/KvsResolver.kt`, used by `PlaylistExtractor` and `YtDlpEngine` (direct MP4 with Referer + WebView cookies).

## How to verify
```
QT_QPA_PLATFORM=offscreen uv run pytest -q tests/test_kvs.py
node --test extension/tests/*.test.js
cd android && gradle testDebugUnitTest
```

## Decisions made (and why)
- No challenge solving or bypass. A challenge page gives a clear message pointing to the extension button / GrabBit's Android browser, where the user's own session has already passed it.
- Downloads need `Referer` = video page URL and the session cookies from the page fetch (kvs-demo.com MP4 returns 403 without them).
- Extension sends only cookies for the MP4 host, and only when it shares the page's registrable domain (last two labels).

## Known issues / tech debt
- Not tried on a real browser or phone. Verified live only against kvs-demo.com (desktop resolve + ranged GET 206). playlist-site.example returns a Bunny Shield challenge to plain fetches, so desktop direct resolve can't work there; use the extension.
- Real-page fixtures are duplicated in three test dirs (~1.3 MB total).
- Desktop re-resolve of an expired extension-sent MP4 (kind=file with page_url) isn't implemented; only kind=ytdlp KVS jobs re-resolve.

## What's next
- Test on a real KVS site in Chrome and on the phone.
