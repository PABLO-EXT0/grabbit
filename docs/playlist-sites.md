# Playlist sites Grabbit can list

Grabbit lists a playlist, channel, album or profile page with `yt-dlp --flat-playlist -J`
(`grabbit/core/playlist.py`). Any site that yt-dlp has a playlist or channel extractor for works
through that path. Pages it does not know fall back to reading the page's own video links
(`grabbit/core/pagelinks.py`), which is a guess and is shown as such in the dialog.

Checked against the yt-dlp `--list-extractors` output of 2026.12.12 (1756 extractors). These are
the extractor names that list several videos. They were **not** run against live sites in this
change; the tests use fake yt-dlp output only.

| Site | Playlist-style extractors (yt-dlp names) |
|------|------------------------------------------|
| YouTube | `youtube:playlist`, `youtube:tab` (channels, `/videos`), `youtube:user`, `youtube:search` |
| SoundCloud | `soundcloud:set`, `soundcloud:user`, `soundcloud:playlist`, `soundcloud:search` |
| Vimeo | `vimeo:album`, `vimeo:channel`, `vimeo:user` |
| Bandcamp | `Bandcamp:album`, `Bandcamp:user` |
| Dailymotion | `dailymotion:playlist`, `dailymotion:user`, `dailymotion:search` |
| Mixcloud | `mixcloud:playlist`, `mixcloud:user` |
| PeerTube | `PeerTube:Playlist` (any instance) |
| TikTok | `tiktok:user` |
| Bilibili | `BilibiliPlaylist` |
| Niconico | `niconico:playlist`, `niconico:channel` |
| Newgrounds | `Newgrounds:playlist`, `Newgrounds:user` |
| Imgur | `imgur:album` |
| LBRY | `lbry:playlist`, `lbry:channel` |
| Nebula | `nebula:channel` |
| VK | `vk:uservideos` |
| ARD Audiothek, Arte, TED, Vevo | `ARDAudiothekPlaylist`, `ArteTVPlaylist`, `TedPlaylist`, `VevoPlaylist` |

Known gaps:

- Instagram profiles: yt-dlp lists `instagram:user` but marks it as currently broken upstream.
- Spotify and other DRM-only services are not listed; Grabbit does not download DRM content.
- Sites that need a login for their lists are refused with the usual sign-in message.
- yt-dlp is not bundled with Grabbit. It must be installed and on `PATH`.

If an extractor cannot list a page, Grabbit can also read public media links and static
HTML players on the listing. Direct files and HLS/DASH manifests use their normal download
engines. A playlist generated only in the browser may still need the sniffer;
this fallback does not unlock private or DRM-protected media.

## KVS sites (Kernel Video Sharing)

Grabbit reads KVS sites itself, without yt-dlp. A video page (`/videos/<id>/<slug>/`, optional
`/xx/` prefix) is recognised by its `kt_player` and `flashvars`; the MP4 links (plain or
`function/0/` scrambled with the licence code) become quality choices, and the MP4 is fetched with
the page as Referer. Listing pages (`creators`, `models`, `playlists`, `categories`, `tags`,
`search`, ...) are followed through `rel="next"`, pagination links and KVS ajax pagers
(`data-block-id` / `data-parameters="...;from:N"`), up to the requested limit and 100 pages.
Pages that put a browser check in the way are reported, never solved: open the page in your
browser and use the Download button there. Only addresses shaped like KVS video or list pages are
read this way; everything else goes to yt-dlp as before.
