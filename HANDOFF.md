# Handoff: Grabbit backend fixes (target release 1.6.5)

Branch `claude/project-thread-v9d8ww`. Not merged into main yet.

## Done
All findings of the 1.6.3 backend review (D1-D28, D30-D33, H1-H6, M1-M15, and the Low bullets; D29 was already fixed) have fixes with tests.
main (1.6.4 and the new icon) is merged into this branch.

## Left
1. Run the full suites on the combined branch (not yet run since the second round and the main merges).
2. Independent review of the diff (`git diff origin/main...HEAD`), mainly: updater signing, data safety (resume, compression, DB migrations), Android browser bridge.
3. Version 1.6.5 in grabbit/__init__.py and extension/manifest.json; mention SHA256SUMS.sig in README.
4. Delete this file, open a PR, merge into main.
5. PABLO pushes the tag (cloud sessions get 403): `git fetch origin && git tag v1.6.5 origin/main && git push origin v1.6.5`
6. Watch the release run (it now signs SHA256SUMS with the Android keystore secrets) and check the feed serves 1.6.5.

## Test
- `QT_QPA_PLATFORM=offscreen uv run pytest -q`; `uv run ruff check .`; `uv run ruff format --check .`
- `node --test extension/tests/*.test.js`
- in android/: `ANDROID_HOME=<sdk 35> gradle :app:testDebugUnitTest --max-workers=2`
- Last results: after round one 947 py, 205 node, 339 Android passed. Round two, separately: 968 py passed + 1 racy new test (fixed, its file passed); Android 356 passed.

## Known limits / open notes (no review findings are open yet; the review has not run)
- Nothing tried on a real Android device, browser, Windows, real sites or real yt-dlp. Needs a device pass: compress, pause, 6-hour timeout, on-page download button (TalkBack may be ignored).
- First real run of release signing is the 1.6.5 release. Changing the Android keystore would strand installed desktop apps.
- Android backup/device transfer is now off entirely.
- The desktop database gains columns; older app versions cannot read it. Android database is version 3.
- A partial file whose server stops offering ranges or a validator now fails until re-added.
- 429 cools the whole job down; expired links fail after 5 minutes without the extension.
- yt-dlp speed cap is per process, fixed at start. 10,000-job first window fill is still 7-8 s.
- Android VideoCompressor does not check output duration (desktop does); a kill during auto-compress never re-compresses.
- Video links (not "next page" links) on an https list may still be http (kvs.py `_videos`).
