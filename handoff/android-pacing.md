# Handoff: Android pacing and lazy links

**Status:** PARTIAL (code written and read through; Gradle tests NOT RUN, no Android SDK in the sandbox)
**Branch / last commit:** claude/android-pacing @ see `git log -1`
**Date:** 2026-12-20

## Finished goal (restated so a fresh session has the full picture)
An IDM-style download manager (segmented, resumable) with a browser extension that detects media and sends it to the app. This work gives the Android app the desktop's gentle request pacing, so big batches rate-limit less.

## What was done in this phase
- `core/HostPacer.kt` (new, pure): `HostPacer` with injectable clock and rng, one state per host (`www.` ignored). Gap jitter +-30%, gap x2 on 429/403/challenge (min 2 s, max 60 s), x1.5 on slow replies (> 4x average, >= 1 s), Retry-After honoured (up to 10 min), gap halves its excess after 5 good replies, `cap()` = 1 while widened. `reserve()` books the next slot, so concurrent callers queue up without a mutex. `Pacing` object: shared instance, `pass()`, `report()`, `succeeded()`, `isPushback()`.
- Replaced `SpacedGate` (5 s, deleted) in `DownloadManager`: yt-dlp page jobs now wait per host (base 5 s, jittered). Replaced `InBrowser.START_GAP_MS` gate in `InBrowserDownloader` the same way (base 3 s). File jobs are paced with base 0, so they only wait while their host is backed off.
- `DownloadManager.pickStarts`: page jobs are capped at 2 per host (was 2 overall); any job is capped at 1 per host while that host is widened.
- Outcomes reported: `SegmentedDownloader` (429/403/503 incl. Retry-After; success), `YtDlpEngine.retryDeadLinks` (new `host` param), `InBrowserDownloader` (rate-limited resolve, storage 429/503, storage 403, success), and `runJob` (failures and success).
- Lazy links: `SegmentedDownloader.needsFreshLinkAtStart`: a queued job that keeps its page URL, has not started and waited >= 60 s is re-read from the page (paced on the page host) right before it starts; on any failure the queued link is used and the PR 35 refetch still applies.

## How to verify
```
cd android && gradle testDebugUnitTest --offline   # NOT RUN here: no SDK
```
New tests: `core/HostPacerTest.kt` (jitter bounds, widen/decay, per-host isolation, Retry-After, per-host start caps, stale-link rule). The old `startsAreSpacedApart` test moved there as `passSleepsTheReservedWait`.

## Files / modules added or changed
- core/HostPacer.kt (new), service/SpacedGate.kt (deleted)
- service/DownloadManager.kt, engine/SegmentedDownloader.kt, engine/YtDlpEngine.kt, engine/InBrowserDownloader.kt
- tests: core/HostPacerTest.kt (new), engine/BatchAndSniffTest.kt

## Decisions made (and why)
- Per-host split is automatic (state keyed by host), no setting.
- Playlist and KVS listing entries already queue the page URL and resolve at job start (YtDlpEngine/downloadKvs, InBrowserDownloader), so only batches that carry decoded direct links (Browser tab "download all") needed the stale-link refresh.
- The pacer lives in memory only, like on desktop.
- The in-browser rate-limit waits (30 s ... 5 min) are unchanged; they also feed the pacer so other jobs on that host hold back.

## Known issues / tech debt
- Not compiled or run. Check `HostPacer` and the engine edits first in CI.
- Slow-reply detection is only fed by the stale-link page read; no time-to-first-byte measurement in the downloaders yet.
- Cookies were left to another builder; the handoff `rate-limit-pacing.md` note about SpacedGate is now out of date.
- Link refresh threshold (60 s) is a constant, not a setting.

## What's next
- **Prerequisites it can rely on:** `Pacing.shared`, `Pacing.pass/report/succeeded`.
- **Watch out for:** tests asserting exact gaps must inject `rng = { 0.5 }`.

## Dependencies added
- None.
