# Handoff: Playlist sites (thread "Add playlist downloads for many sites")

**Status:** PR #14 open, not merged (per instructions).
**Branch:** claude/project-thread-8ytyde

## Findings
- Playlist downloads were already built (see handoff/playlists.md).
- Listing and downloading go through yt-dlp, which has playlist/channel extractors for many sites.
- Added docs/playlist-sites.md with the extractor names. No live sites were tested.

## Open decisions for Pablo
- Bundle or pin yt-dlp, or keep it as a user-installed tool.
- Send the error screenshot so the failing site or step can be fixed.
