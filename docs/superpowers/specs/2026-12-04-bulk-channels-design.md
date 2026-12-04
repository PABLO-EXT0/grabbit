# Channels, profiles and bulk downloads: short design

## Intent
Download a whole channel, model, profile or playlist page, on more sites, without logging in.
Builds on `2026-12-02-playlists-design.md`.

## Diagnosis (yt-dlp 2026.11.23, listing only)
| Page | Result before this change |
|---|---|
| `de.pornhub.org/model/crystal-lust/videos` | Listed (83). No title (folder "Playlist"), HTML entities in titles |
| `de.pornhub.org/pornstar/lexi-luna/videos/upload` | Listed (22). Same two flaws |
| `eporner.com/profile/…/playlist/…` | "Unsupported URL": yt-dlp reads only single Eporner videos |

The eporner page is plain HTML: thumbnail links to `/video-…/` pages and `<link rel="next">`.

## Approaches
| Approach | Trade-off |
|---|---|
| **Generic page reader when yt-dlp can't list (picked)** | Helps any site with that common shape; a guess, so the user reviews the checklist |
| An Eporner scraper | Exact, helps one site, breaks with it |
| Read links in the extension from the open tab | Sees script-built pages, but needs new permissions, a signed release and a second path |

## Design
1. **Page reader** (`core/pagelinks.py`), used only when yt-dlp says "Unsupported URL" or finds no
   videos. Takes links that have a thumbnail, stay on the same site and have a video-like path
   (`/video…`, `/watch…`, `/v/…`, `/view_video…`, `/hd-porn/…`, `/clip…`, `/movie…`).
   Follows `rel="next"` on the same site, pausing between pages. No cookies. A refused page
   (401, 403, 429, login redirect) is reported, never worked around. Each link becomes a `ytdlp`
   job, so yt-dlp still does the download and its DRM refusal applies.
2. **Names:** no title from yt-dlp → take the channel's name from the address
   (`/model/crystal-lust/videos` → `crystal-lust`), so each channel gets its folder.
   HTML entities are decoded. Numbers are padded to the width of the list.
3. **Large lists:** "List up to" 200 (default), 500, 1000 or 5000, with a longer timeout for
   longer lists. A title filter; only shown and checked videos are added.
4. **Already downloaded:** a video whose address is already in the download list starts unchecked
   and says so. Entries removed from the list are forgotten.
5. **Queue:** unchanged limit of parallel jobs. yt-dlp waits longer between retries; "429" is
   explained. The main window must stay responsive with thousands of rows.

## Not goals
Logins, cookies, DRM or other access controls; pages that build their list with scripts only;
subscriptions; a list of pasted addresses. No extension change, no database change, no dependency.

## Decisions without a question to the user
The task asked for routine calls to be made here; this document records them.
