# Playlist Downloads Implementation Plan

> **For agentic workers:** executed inline in the writing session (superpowers:executing-plans). Steps use checkboxes.

**Goal:** List a playlist with yt-dlp, let the user pick videos, queue each as a normal download.

**Architecture:** A new core module turns `yt-dlp --flat-playlist -J` output into entries that already say how to download them (`file`, `stream`, `ytdlp`). A new dialog picks them; the extension only sends the page address.

**Spec:** `docs/superpowers/specs/2026-12-02-playlists-design.md`

## Global Constraints

- Command: `yt-dlp --ignore-config --flat-playlist -J --playlist-end 201 -- URL`; timeout and cancel; no cookies.
- Show at most 200 entries and say when there are more.
- Only http(s) entry URLs. Titles are sanitised. No DRM circumvention. No database change, no new dependency.
- Files go to `<save folder>/<playlist title>/NN - title`.
- Tests use fake yt-dlp output and the local server only.

## Entry rules (from real yt-dlp 2026.11.23 output on local pages)

- `_type` `url`/`url_transparent` (flat entry): media suffix in `url` → file/stream, else `ytdlp` job on that URL.
- Resolved entry whose `webpage_url` differs from the listed page: same rule on `webpage_url`.
- Resolved entry sharing the listed page (several videos on one page): download its media URL, never the page. Best progressive format within the height limit, else its manifest, else skip. Only `Referer` is taken from its headers. No `page_url`, so "Use yt-dlp" is not offered for it.
- Nested playlists are flattened; DRM-only entries are skipped.

## Review Focus

- Hostile titles (`../x`, control characters, very long, ending in a dot suffix) → one safe file inside the playlist folder (Task 1).
- Entry URLs that are `file:`, `-option`, bare ids → dropped (Task 1).
- Dialog closed or app quit while listing → yt-dlp is killed (Tasks 1, 2).
- Category subfolders switched on → playlist files still go into the playlist folder (Task 2).
- Extension newer than the app → message says to update the app (Task 3).

### Task 1: core listing

**Files:** Create `grabbit/core/playlist.py`, `tests/test_playlist.py`.

**Produces:**
- `LIMIT = 200`, `MEDIA_SUFFIXES: set[str]`
- `Entry(url: str, kind: str, title: str, number: int, duration: float|None, ext: str, referer: str|None, variants: tuple)`
- `Playlist(title: str, entries: list[Entry], more: bool, single: bool = False)`
- `parse(data: dict, url: str, max_height: int|None = None) -> Playlist`
- `async list_playlist(url: str, *, timeout: float = 120) -> Playlist`; raises `PlaylistError(ValueError)`
- `choose(entry, max_height) -> tuple[str, str]` (url, ext) for direct entries with several heights
- `file_name(entry, numbered: bool) -> str`, `folder_name(title) -> str`

- [ ] Failing tests: flat entries; shared-page entries; single video → `single=True`; limit/more; bad URLs; DRM; nested; hostile titles; error messages (not installed, login/private, DRM, unsupported); timeout and cancel kill the fake program.
- [ ] `uv run pytest tests/test_playlist.py` fails, implement, passes. Commit `feat: list playlists with yt-dlp`.

### Task 2: app

**Files:** Modify `grabbit/app/service.py`, `window.py`, `__main__.py`, `ipc_server.py`; create `grabbit/app/playlist_dialog.py`; tests `tests/test_playlist_gui.py`, `tests/test_ipc.py`.

**Produces:** `AppService.add_download(..., max_height=None, categorize=None)`; `AppService.add_entry(entry, title|None, folder, max_height) -> int`; `PlaylistDialog(service, parent, url="")`; `MainWindow.open_playlist(url="")`, `async MainWindow.close_playlists()`; IPC `{"type": "playlist", "url": ...}`; `ipc_server.serve(service, show, playlist)`.

- [ ] Failing tests: all selected, select none disables add, add queues into the folder with numbers and `max_height`; single video offered; error shown; closing cancels; toolbar action; IPC opens the dialog and rejects non-http.
- [ ] Implement, pass, commit `feat: add playlist dialog`.

### Task 3: host and extension

**Files:** `grabbit/host/host.py`, `extension/{bridge.js,background.js,popup.html,popup.js,popup.css,manifest.json}`, tests `tests/test_host.py`, `extension/tests/bridge.test.js`.

- [ ] Failing tests: host forwards `playlist`; `toMessage({kind:"playlist", url})` is `{type:"playlist", url}` without userinfo; old app's "Unknown request." gets update advice.
- [ ] Button "Get playlist from this page", version 0.1.3, no new permissions. Pass, commit `feat: get a playlist from the popup`.

### Task 4: docs and verification

- [ ] README line, `handoff/playlists.md`; `make lint`, `QT_QPA_PLATFORM=offscreen make test`, `node --test extension/tests/`; local real-yt-dlp smoke run on a local page. Commit.
