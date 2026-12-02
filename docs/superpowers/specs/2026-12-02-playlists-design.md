# Playlist downloads: short design

## Intent
Download all or part of a playlist from as many sites as possible, without logging in.

## Goals
- Give Grabbit a playlist link; pick videos from a checklist; each becomes a normal download.
- No per-site code in Grabbit.

## Not goals
Logins or browser cookies, DRM, subscriptions/auto-sync, audio-only conversion, grouped rows in the main list.

## Approaches
| Approach | Trade-off |
|---|---|
| **yt-dlp lists, Grabbit queues (picked: widest site coverage)** | Needs yt-dlp installed |
| One yt-dlp job for the whole playlist | Little code, but no picking, one progress bar, awkward retry |
| Our own reader per site | Few sites, constant breakage |

## How it works
1. **List:** `yt-dlp --ignore-config --flat-playlist -J --playlist-end 201 -- URL`, with a timeout and
   cancel. Downloads no media. No cookies.
2. **Pick:** dialog with titles and durations, select all/none, quality (Best, 1080p, 720p, 480p),
   save folder. All selected by default. Only the first 200 are shown, and it says so if there are more.
3. **Queue:** into `<save folder>/<playlist title>/`, files named `NN - title`.
   - Entry that is itself a media file or manifest: ordinary file/stream job.
   - Entry that is a page: existing `ytdlp` job, with the entry URL as its page URL.
   Seen on a local test page: yt-dlp returns direct media URLs for pages holding several videos,
   so those entries must not be sent back through the page URL.
4. Pause, retry, cancel and concurrency limits are the existing per-job ones. No database change.

## Where you start it
- App: an "Add playlist" button next to "Add download".
- Extension popup: "Get playlist from this page", which opens the same dialog in the app.

## Safety and errors
- Playlist and video titles come from web pages: sanitised like other file names.
- Only http(s) entry URLs are accepted.
- Clear messages for: yt-dlp not installed; no playlist found; needs a login or private; protected content (DRM).
- A single video is reported as "not a playlist", with the normal add offered.

## Constraints
- yt-dlp is not bundled; the user installs it (as today).
- "Most sites" means what the installed yt-dlp supports. Sites change; updating yt-dlp is the fix.
- Tests use fake yt-dlp output and the local test server, never real sites.
- The extension change needs a version bump and a new Mozilla signature before Firefox users get it.

## Left to the builder
Module layout, dialog styling (follow the current theme), exact message wording.
