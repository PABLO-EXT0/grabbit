# Handoff: active-first fix (Downloads Active tab)

Branch: `claude/project-thread-tq7sr6`
Commits: `d3338a2` (tests), `e181e0c` (fix)

## Problem

On Android, the Downloads Active tab ignored "active first". `DownloadsScreen` re-sorted the already ordered list by site priority and id. That dropped the `activeFirst` ordering, so running and queued rows could sink below finished ones.

## Fix

- New pure function `JobList.activeTabOrder(jobs, siteOrder, activeFirst)` in `android/app/src/main/java/com/grabbit/android/core/JobList.kt`.
  - With `activeFirst` on: running, queued and paused rows come first. Site priority is the tie-breaker.
  - With `activeFirst` off: the order is unchanged.
- `DownloadsScreen.kt` (around line 233) now calls `JobList.activeTabOrder`.
- `activeFirst` is included in the `remember` keys, so toggling it re-sorts the list.

## Tests

File: `android/app/src/test/java/com/grabbit/android/core/JobListTest.kt`

- `activeTabPutsActiveRowsFirstWithoutSiteOrder` (line 43)
- `activeTabKeepsSitePriorityAsSecondaryKey` (line 51)

The placeholder URLs in these tests use reserved `.test` names. They are not real sites.

## NOT RUN: Android unit tests

- Gradle 8.14.3 is on PATH, but there is no Android SDK (`ANDROID_HOME` and `ANDROID_SDK_ROOT` are unset), and `android/` has no `gradlew` script. The wrapper properties exist, but the wrapper jar and script do not.
- Verified by reading only.
- `d3338a2` alone will not compile, because it calls a function that does not exist yet. `e181e0c` makes it build.

## Desktop

- Not reproduced. The desktop Active ordering already keeps active rows on top.
- Verified: `QT_QPA_PLATFORM=offscreen uv run pytest tests/test_joblist.py tests/test_gui_list.py -q` gives 15 passed. Plain `python -m pytest` fails to collect because `httpx` is not installed in the system Python, so use `uv run`.
- Minor drift, left alone: `grabbit/app/window.py` (around line 1196) ranks all active statuses equally when a site order is set. Running, queued and paused therefore lose the `_ACTIVE_RANK` order in `grabbit/app/joblist.py` (line 22) among themselves. Active rows still stay on top.

## Open

- Ask Pablo to confirm on a real phone and on desktop, with a queued job added while active-first is on.
- Run the Android unit tests in CI. They cannot run on this machine.
