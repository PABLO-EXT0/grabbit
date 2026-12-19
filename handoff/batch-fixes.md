# Handoff: batch download bugs after 1.5.9 (2026-12-19)

State: main = v1.5.9 (PR #31, released to updater feed). No code changes since; this branch only adds this handoff.
Shipped in 1.5.9: extension `K.sendAll` (extension/kvs.js) sends every video without status waits; app `finished_videos`
table + `dedupe` adds (grabbit/core/db.py page_key, queue.py, ipc_server.py); `_preview` clips filtered; Android listing-only
crawl (assets/kvs_page.js), permalink WEBVIEW jobs with 403 backoff, Browser WebView kept alive across tabs.

## Open bugs (PABLO, desktop 1.5.9, Chrome/Brave)
1. **Concurrent playlists clash.** "Download all" on 3 playlist-site profile tabs at once (136, 138, 48 videos): extension said
   sent 97/136, 106/138, and 19 sent + 28 "could not be sent"; the app showed only 56 jobs (stuck at 56 for a while, then 58, 59).
   Suspects (unverified): background.js `redirectOf` webRequest listeners not isolated per tab/request, so concurrent
   resolves steal or cancel each other's captured storage link; native host/ipc_server dropping concurrent adds; the
   extension counting "skipped" or error replies as "sent".
2. **Profiles that count but never send.** On another profile of the same site, Download all counts the videos but
   sends nothing to the app ("counts it and skips it"). Suspect: `page_key` collisions (db.py) so adds are answered
   `skipped: already downloaded` wrongly (e.g. page_url = profile URL, or keys collapse), or the extension treating them as sent.
3. **Re-queue does not skip downloaded videos.** PABLO wants a per-site "downloaded" marker so queuing the same
   playlist 3 times downloads each video once. Check that the extension sends the video permalink as page_url, `dedupe:true`
   reaches the app, and the key matches across runs. Show "sent / already had / failed" separately in the extension.
4. **Android:** check for the same dedupe/collision issues (MainViewModel permalink jobs, KvsPage) before PABLO tests.

## How to test
Real-browser harness idea (from 1.5.9 E2E, scratch not committed): Chromium + `--load-extension=extension`, xvfb,
real native host manifest, headless app (QT_QPA_PLATFORM=offscreen), fake playlist-site-shaped HTTPS site via
`--host-resolver-rules="MAP playlist-site.example 127.0.0.1:443, MAP st1.playlist-site.example 127.0.0.1:443"` + `--ignore-certificate-errors`.
Repro with 3 tabs/profiles at once; expect 322 jobs, then a re-run skipping all.
Suites: `node --test extension/tests/*.test.js`, `.venv/bin/python -m pytest -q`, `ruff check .`,
`cd android && gradle testDebugUnitTest` (SDK install to /tmp/android-sdk; no gradlew; Maven may 429).

## Release
Next version 1.5.10 (bump grabbit/__init__.py + extension/manifest.json; Android derives from it). Tag push v* needs PABLO's PC (Ryoku).
Rules: never solve/bypass Bunny Shield.

## Resolved (1.5.10)
- **Hypothesis "app reuses a job by storage URL" is NOT true:** `ipc_server._answer` already dedupes only on `page_key(page_url)`
  (`api.already_have`) and `db.add` never reuses a row by URL; a test now pins this (two pages sharing one file URL → two jobs).
  `redirectOf` listeners are already filtered by `tabId`.
- **Fixes anyway:** cross-tab lock (`extension/lock.js`, `kvsLock/kvsUnlock` in background.js; content.js `resolveFresh`)
  so only one video page is read at a time across tabs (concurrent runs hit the site's challenge → resolve failures);
  `sendAll` retries 4x with growing pause; `K.summary` shows "sent / already had / failed"; `page_key` unquotes (%-encoded
  permalinks matched plain ones). Android `downloadKvsFromPage` skips permalinks already in the jobs table.
- **Repro** (real Chromium + extension, 3 profiles at once 136/138/48 distinct videos): 322 ok adds → 322 jobs; re-run → 322 `skipped: already downloaded`, 0 new jobs.
- Tests: node (lock, summary, retries), pytest (dedupe by page, shared URL, %-encoding).
