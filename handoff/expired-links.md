# Handoff: Expired links (refetch a fresh link)

**Status:** PARTIAL (desktop done and tested; Android written but not compiled)
**Branch / last commit:** claude/project-thread-9a32al @ see `git log`
**Date:** 2026-12-19

## Finished goal (restated so a fresh session has the full picture)
IDM-style manager with segmented, resumable downloads and a browser extension that detects playing media and sends it to the app. A link that expired mid-queue should be refetched, not left failed.

## What was done in this phase
- Desktop `queue._link_expired`: jobs with `link_state=""`, kind file/stream, and a `page_url` (different from `url`) now go back to `need` on 401/403/404/410, so the existing links_wanted/attach_link path re-resolves them. Shares `LINK_TRIES` (3) with link-ask failures.
- StreamError without a status (yt-dlp text such as "HTTP Error 403") is classified by that text.
- Rate limits and challenge-403s still go through `_requeue_limited` first: never counted as expiry, never re-asked.
- Android FILE: `SegmentedDownloader.withFreshLink` re-reads the video page (KvsResolver) on LINK_EXPIRED, max 2 times, only with a pageUrl. A bot check surfaces as ChallengeException.
- Android YTDLP/STREAM: `retryDeadLinks` also retries "HTTP Error 403" (not sign-in / bot-check text). Still 3 attempts total. `RetryPolicy` unchanged.

## How to verify
```
uv run pytest tests/test_links.py tests/test_streams.py tests/test_download.py   # 114 passed
uv run ruff check .
cd android && gradle testDebugUnitTest --tests '*DeadLinkRetryTest' --tests '*SegmentedDownloaderTest'   # NOT RUN: no Android SDK here
```

## Files / modules added or changed
- grabbit/core/queue.py: expiry gate widened (`_has_page`, status from stream text)
- tests/test_links.py: refetch, cap, no-page, stream text, challenge tests
- android/.../engine/SegmentedDownloader.kt, YtDlpEngine.kt and their tests

## Decisions made (and why)
- Only file/stream jobs with a distinct page_url re-ask; typed-page and yt-dlp kinds keep their own retry.
- Android FILE re-resolve only works for KVS-style pages (KvsResolver); other pages return null and fail as before. The new URL is not saved to the DB.

## Known issues / tech debt
- The extension resolver may not resolve non-KVS pages: such jobs fail after 3 link tries with "The browser could not get this video's link".
- A re-resolved link for a stream job replaces `url`; if the page yields a non-manifest link the stream engine will fail on it.
- Android code is uncompiled and its tests unrun.

## What's next
- **Next phase:** none planned
- **Watch out for:** `link_tries` is shared between ask failures and expiries.

## Dependencies added
- None
