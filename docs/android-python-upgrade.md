# Plan: move the Android app off Python 3.11

Written 2026-12-09. Nothing in this plan is built yet.

## Why

The Android app runs yt-dlp on the Python that youtubedl-android bundles, and updates yt-dlp from GitHub at every start. It uses library 0.17.4, which bundles **Python 3.11**.

- yt-dlp 2026.10.26 removed Python 3.10 the month 3.10 reached end of life ([release notes](https://github.com/yt-dlp/yt-dlp/releases/tag/2026.10.26)). yt-dlp now requires 3.11 or later.
- Python 3.11 reaches end of life in **October 2027**. If yt-dlp repeats the pattern, a release around then stops running on 3.11.
- When that happens, the update at start installs a yt-dlp that cannot run, and **every download in the app fails**, not just new sites.

So there are two jobs: stop a bad update from breaking the app, and move to a newer Python.

## What the libraries bundle (checked in the AARs from Maven Central)

| youtubedl-android | Python | OpenSSL | curl_cffi (impersonation) | Status in Grabbit |
|---|---|---|---|---|
| 0.17.4 | 3.11 | 3.x (2024 build) | no | In use |
| 0.18.1 (latest, Nov 2025) | 3.12 (end of life Oct 2028) | 3.x (2025 build) | no | Rejected 2026-12-04: one site answered HTTP 403 to every video |

Neither version bundles curl_cffi, so the 403 is not about yt-dlp's impersonation. The difference is the Python and OpenSSL build, which points at the TLS handshake. That is still a guess (see `handoff/android-antigravity.md`). Upstream tracks the same 403 symptom in [issue 356](https://github.com/yausername/youtubedl-android/issues/356), still open.

## Plan

### Step 1: safety net (small, do first, well before mid 2027)

After the update at start, run the updated yt-dlp once (`--version`). If it does not run, delete it, fall back to the yt-dlp bundled in the APK, and show "The download engine needs an app update" in Settings. The pieces already exist in `GrabbitApp.dropStaleYtDlp()` and `updateYoutubeDl()`.

Result: when yt-dlp drops 3.11, the app keeps working on its last good yt-dlp instead of breaking, and the user is told why.

Test: unit-test the decision ("ran" / "did not run" → keep / roll back) with a fake runner, like `YtDlpEngineTest`.

### Step 2: find the real cause of the 403 (on a phone, about an hour)

1. Install a debug build on library 0.18.1 beside the real app (`-PappIdSuffix=.py312`).
2. Run the failing site's page with `-v` on both builds and keep both logs.
3. Compare what each Python sends: cipher list and TLS versions (`python -c "import ssl; print(ssl.OPENSSL_VERSION, ssl.create_default_context().get_ciphers())"` through the library's Python).

### Step 3: pick the fix from what step 2 shows

| If the cause is | Then |
|---|---|
| A TLS setting yt-dlp or Python can change (ciphers, TLS 1.3, ALPN) | Move to 0.18.1 (Python 3.12) and pass the setting per request. Smallest change; good until Oct 2028 |
| Something only impersonation fixes | Wait for upstream's impersonation work in issue 356, or add curl_cffi ourselves (heavy native build). Keep step 1 in place meanwhile |
| Unclear, and upstream ships a newer release | Try the newer release with the same phone test |
| None of the above by summer 2027 | Fork youtubedl-android's Python package build at 3.12 or 3.13. Most work; last resort |

### Step 4: release

Same checks as the 2026-12-04 report: unit tests, then on the phone the failing site, one YouTube video, one HLS stream, and an upgrade over the installed app (the app keeps the old yt-dlp across upgrades unless `dropStaleYtDlp` clears it).

## Watch

- yt-dlp release notes for a 3.11 deprecation warning; yt-dlp usually warns before removing.
- youtubedl-android releases and issue 356.
