# Handoff: Channels, profiles and bulk downloads

**Status:** DONE (listing verified on the three example pages; no media downloaded from real sites)
**Branch / last commit:** claude/brave-wing-5ffeeb (code complete at the `feat: filter, longer
lists and known videos in the playlist dialog` commit; docs follow it)
**Date:** 2026-12-04

## Finished goal (restated so a fresh session has the full picture)
Grabbit is a desktop download manager (segmented, resumable) with a browser extension that detects
playing media and sends it to the app. This task widened playlist support to channel, model, profile
and uploads pages, designed in `docs/superpowers/specs/2026-12-04-bulk-channels-design.md`.

## The example pages
Checked with the new code against the real sites, listing metadata only (yt-dlp 2026.11.23).

| Page | Before | Now |
|---|---|---|
| `eporner.com/profile/Moto1180/playlist/…/Cut-Seance-Makings/` | "No playlist or video was found" | Read from the page's links: **514 videos**, all unique, the number the page itself states (about 15 s at "List up to 1000"; the default shows the first 200 and says there are more) |
| `de.pornhub.org/model/crystal-lust/videos` | 83 listed, folder "Playlist" | 83 listed by yt-dlp, folder `crystal-lust` |
| `de.pornhub.org/pornstar/lexi-luna/videos/upload` | 22 listed, folder "Playlist", `&quot;` in names | 22 listed, folder `lexi-luna`, entities decoded |

**Not verified:** downloading any of those videos (so neither yt-dlp's single-video download for
these sites nor the quality choice); whether the two Pornhub counts match what the site shows; the
dialog driven by hand against a real site; a real "429" answer.

## What was done
- `core/pagelinks.py`: when yt-dlp says "Unsupported URL" or finds nothing, read the page's
  thumbnail links to video-like addresses and follow `rel="next"`. No cookies; 401/403/429/login
  redirects are reported.
- List up to 200 (default), 500, 1000 or 5000; title filter; only shown **and** checked videos are
  added.
- A video already in the download list starts unchecked and says so.
- Folder named after the channel when yt-dlp gives no title; HTML entities decoded; numbers padded
  to the list's length.
- yt-dlp backs off between retries; "429" is explained.
- Main window: 5000 new rows took 58 s to appear, now about 2 s.

## How to verify
```
make lint                                  # clean
QT_QPA_PLATFORM=offscreen make test        # 509 passed, 7 skipped
node --test extension/tests/               # 44 passed
uv run python -m tests.firefox_e2e         # firefox: all passed (Firefox 161)
```

## Files / modules added or changed
- `grabbit/core/pagelinks.py` (new): the page reader.
- `grabbit/core/playlist.py`: fallback, `list_playlist(url, limit)`, names, `Playlist.guessed/note`,
  `Entry.digits`.
- `grabbit/core/streams/ytdlp.py`: `--retry-sleep`.
- `grabbit/app/playlist_dialog.py`, `service.py` (`listed`, `has_entry`), `window.py` (redraw only
  changed rows; no repaint per new row).
- `tests/test_pagelinks.py` (new), `tests/test_playlist.py`, `tests/test_playlist_gui.py`,
  `README.md`.

## Decisions made (and why)
- A generic page reader, not an Eporner scraper: it helps any site with that page shape, and the
  user reviews the checklist because it is a guess.
- It runs only after yt-dlp fails, so sites yt-dlp knows behave as before.
- "Already downloaded" means "in the download list"; removing an entry forgets it. No database
  change.
- No extension change: **Get playlist from this page** already sends any page.

## Known issues / tech debt
- The page reader misses pages built by scripts, video addresses outside the known words
  (`shortcut:` comment in `pagelinks.py`) and video links without a thumbnail. It can include
  recommended videos shown on the same page.
- Adding 5000 videos blocks the window for a second or two.
- Not built: pasting a list of addresses; subscriptions; logins.

## What's next
- **Next:** review and merge; a release is needed for users to get it (app only, no new extension).
- **Watch out for:** sites change their markup; a report of "wrong videos listed" starts at
  `pagelinks.parse`.

## Dependencies added
None.
