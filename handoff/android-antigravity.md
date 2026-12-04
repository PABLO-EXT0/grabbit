# Android backend fix report (2026-12-04)

Sources: `android/`. The original code this started from is not in this repository.

## Build

No Gradle wrapper script is included; use Gradle 8.10.2 with a JDK (21 works) and the Android SDK:

    cd android && ANDROID_HOME=/path/to/sdk gradle testDebugUnitTest assembleDebug

Debug APK: `android/app/build/outputs/apk/debug/app-debug.apk` (about 235 MB). Without `android/keystore.properties`, release builds are signed with the debug key.

## Install

    adb install -r android/app/build/outputs/apk/debug/app-debug.apk

If a phone refuses because of a different signature, do not uninstall without first saving what you need: uninstalling deletes the app's data.

## Found and fixed

| Cause | How it was shown | Fix |
|---|---|---|
| Bundled yt-dlp was from September 2024 | Public test URL on the host printed your "HTTP 412" m3u8 warnings with the old version | Newer bundled yt-dlp plus an update at every start |
| "HTTP 403 Forbidden" on every video page of one site, caused by my first upgrade to library 0.18.1 | Phone job list (49 failures); same symptom in [youtubedl-android issue 356](https://github.com/yausername/youtubedl-android/issues/356) | Library set to 0.17.4 (Python 3.11); QuickJS and yt-dlp from 0.18.1 kept in the app so YouTube still works |
| "Unable to open fragment 0" | Traced to the aria2c downloader in the older installed APK (not reproduced directly) | aria2c removed |
| A refused fragment was skipped, leaving a video with a hole | Local server | The download now fails with a clear error |
| Link shared right after launch failed with "instance not initialized" | Emulator, old build | Downloads wait for the engine |
| Direct downloads could save short or damaged files, web pages as videos, or stale partial data | Local server tests | Rewritten checks: ranges verified, retries, resume only when the data matches |
| Wrong or missing file names and extensions, long names | Tests | Fixed; "1 B / 1 B" size also fixed |
| Saving to Downloads could fail silently and delete the file | Code reading | Failure is reported and the source is kept |
| Sniffed videos lost the page's headers and cookies | Code reading | They are passed on |
| After an app upgrade, yt-dlp could stay on the bundled version (a bug in my first version of the update fix) | Emulator | Remembered version is cleared too; verified on your phone |
| Pausing, cancelling and error states could get mixed up | Code reading | Job handling fixed; errors show the real ERROR line, DRM shows "Protected content" |

## Improvements you asked for

| Change | What it does | Limit |
|---|---|---|
| Gentler batch downloads | At most 2 page downloads run at once, starting at least 5 s apart; direct file links are not held back | The "concurrent downloads" setting above 2 now only adds direct files. Whether this stops a site refusing a large list was not tested |
| Fewer junk entries in the sniffer | Stream pieces, byte-range chunks, init files and files named preview/thumbnail/sprite are not listed | Judged by the address alone, so oddly named teasers still show; a real video named "preview" would be hidden |
| Playable files | H.264 and AAC are preferred (yt-dlp's own "mp4" sort order) | Where a site has H.264 only up to 1080p (YouTube), "Best" stops at 1080p. A site with H.264 only in low quality gives the low quality. Direct files and already finished downloads are unchanged |

## Verified

- 18 unit tests pass (local server or no network); debug APK builds.
- Format choice checked offline with the bundled yt-dlp on a made-up format list: it picks H.264 1080p + AAC where it used to pick VP9 2160p + Opus.
- The build with the three improvements is installed on your phone and starts. Nothing was downloaded with it there.
- You confirmed that the videos downloaded after the 403 fix all play.
- Emulator: HLS stream, direct file (byte-identical), page with a video tag, refused fragment, link at cold start, pause and resume of a stream (output decodes, 20 s), direct file resumed after the app was killed (byte-identical).
- Phone: app starts, yt-dlp 2026.11.23 on Python 3.11. After your retry, 5 videos from the site that refused them (480p) and 1 YouTube video finished with the expected file sizes.

## Not verified

- 75 queued videos were paused and not yet downloaded.
- Why the newer Python gets 403 (probably its TLS handshake) was not confirmed.
- Other sites, HLS-only videos on the phone, and high YouTube resolutions.
- In-app browser sniffer, "Download Page Video" and playlist/channel lists were not run end to end.
- One test file was saved as "... (1).mp4" with no visible original. The server saw one run in the logged period; the reason is unknown.
- The old build sat on "Loading engine" for over 3 minutes on the emulator; reason unknown.

## Known risks, not fixed

- Python 3.11 is the oldest version current yt-dlp supports. When yt-dlp drops it, updates stop and this choice must be revisited.
- Android 8 and 9: the storage permission is never requested.
- A site that offers no H.264 or AAC still gives VP9/Opus inside MP4.

## Downloads and side effects

- From repo1.maven.org: youtubedl-android library 0.18.1 (59 MB) and ffmpeg 0.18.1 (139 MB), then library 0.17.4 (47 MB, twice), ffmpeg 0.17.4 (73 MB) and common 0.17.4 (small), plus small test libraries.
- The app now downloads the official yt-dlp release from GitHub at startup and runs it.
- One command of mine (downloading a newer yt-dlp and running old and new in test mode against a public URL) was blocked by the permission check; I did not retry it.
- To find the 403 I read the app's job list and log from your phone over USB; those copies are deleted. A test request with the app's Python was blocked by the permission check and not retried.
- Emulator keeps test files in Downloads/Grabbit and has "stay awake on USB" set.
