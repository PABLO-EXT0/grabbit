# Desktop test (2026-12-01)

Installed build of `main` at `9989ecd`, on Hyprland 0.57.2 (Wayland), Firefox 161.0 with a
new throwaway profile, empty workspace 9. No code changed, nothing committed.

**Result: every tried item passed. Nothing failed.** Untried items and two observations are below.

## Passed

| Item | Evidence |
|---|---|
| `scripts/package.sh`, `scripts/install.sh` | Both completed; `desktop-file-validate` ok; four native host manifests written; `git status` clean afterwards |
| Launch the installed app | `gtk-launch grabbit` (the menu entry, not a click in the launcher); log "Grabbit starting" 20:03:49; tray item registered. The window opened on the active workspace and was moved to 9 |
| Extension in Firefox | Temporary add-on loaded from `~/.local/share/grabbit/extension` through Marionette; native host ping `ok: true`; all permissions including `<all_urls>` granted |
| Normal page: detect, video button, popup | [w3.org media events page](https://www.w3.org/2010/05/video/mediaevents.html), Sintel trailer (Blender, CC BY). Detected as video, 4372373 B. Button over the video (WebDriver click): "Sent to Grabbit." Real toolbar popup (Download pressed by script): "sent to Grabbit." Files `HTML5 Video.mp4` and `HTML5 Video (1).mp4`: same sha256 (`b670602fa00934ca…`) |
| HLS | hls.js demo page with Shaka `angel-one-hls`. `hls.js demo.mp4`, 11795122 B |
| DASH | DASH-IF reference player with Shaka `angel-one` MPD. `DASH-IF Reference Client.mp4`, 11792032 B |
| Take-over, save without asking | `BigBuckBunny_320x180.mp4.zip`, 64657225 B. Firefox entry cancelled, no partial file left, no take-over error; `unzip -t` ok; inner video H.264 + AAC, 596.46 s |
| Take-over, "ask where to save" | `big_buck_bunny_720p_h264.mov.zip`, 416751396 B. User clicked Save; Grabbit job started 20:08:29, Firefox entry cancelled, Firefox folder empty. Done 20:13:24; `unzip -t` ok |
| Close to tray | Compositor close request during a download: window gone, process alive, download completed |
| Notification "Grabbit is still running" | Seen on D-Bus at first close (20:08:46); not repeated on the second close |
| Notification "Download finished" | Seen on D-Bus with the window hidden (20:13:24) |
| Notification "Download failed" | Add URL (Ctrl+N), missing file: "does-not-exist.bin: HTTP 404 Not Found. The file isn't there. …"; row shows `failed` |
| Tray icon restores the window | User left-clicked it: window came back. Menu over D-Bus: Show Grabbit, separator, Quit |
| Second launch | `~/.local/bin/grabbit` showed the hidden window; same process |
| Open file | Ctrl+Shift+O on a finished row: mpv opened that file |
| Open folder | Ctrl+O: Dolphin opened `~/Downloads/grabbit-test` |
| Quit from the tray | User chose Quit: process gone, tray item unregistered |
| Send while the app is closed | Popup download started `grabbit --background` (tray only, no window); job done in 2 s; "Download finished" notification; same sha256 |
| Quit with Ctrl+Q | Process gone |

`ffprobe`, plus a full `ffmpeg -xerror` decode with exit 0:

| File | Video | Audio | Duration |
|---|---|---|---|
| `HTML5 Video.mp4`, `(1)`, `(2)` | H.264 854x480 | AAC | 52.208 s |
| `hls.js demo.mp4` | H.264 768x576 | AAC (eng) | 60.0 s (source 60) |
| `DASH-IF Reference Client.mp4` | H.264 720x576 | Opus (eng) | 60.0 s (MPD `PT60S`) |

## Not tried

- Chrome, Chromium, Brave (only their host manifests were written).
- Loading the add-on by hand through `about:debugging`.
- Clicking the entry in the application launcher; double-clicking a row to open it.
- Take-over when Firefox finishes the download before the user picks a save location. In one
  attempt Firefox fetched the whole 121 MB file while the dialog was open and Grabbit took
  nothing over; the dialog was then closed, which discarded the download.
- Pause, resume, cancel, remove, settings, yt-dlp, and Quit during a running download
  (outside this test's list).

## Observations (not failures, not investigated)

1. **Noisy popup on streams.** HLS page: badge 20, listing variant and audio playlists, a WebVTT
   subtitle playlist as "HLS · stream" and single segment `.mp4` files as "video" (the master is
   first). DASH page: the raw video and audio `.webm` files are also listed, audio as "video".
2. **Slow tail on the 416 MB download.** About 389.5 MB was done around 20:11; the remaining
   27 MB took until 20:13:24. Whole job: about 1.4 MB/s with 8 segments. It finished correctly.
   Possibly one slow segment or the server; not measured further.

## Installed, and how to remove it

Left installed. Grabbit and the test Firefox are closed.

| What | Where |
|---|---|
| App, extension, host wrapper, database, logs, `gui.ini` (240 MB) | `~/.local/share/grabbit/` |
| Command | `~/.local/bin/grabbit` (symlink) |
| Menu entry | `~/.local/share/applications/grabbit.desktop` |
| Icon | `~/.local/share/icons/hicolor/256x256/apps/grabbit.png` |
| Native host manifests | `com.grabbit.host.json` in the four folders in the commands below |
| Test downloads (495 MB) | `~/Downloads/grabbit-test/` |
| Build output, git-ignored | `dist/` (240 MB), `build/` (18 MB) in the repo |

`~/.mozilla`, `~/.config/google-chrome`, `~/.config/chromium` and `~/.config/BraveSoftware`
**did not exist before** the install. The user's Firefox profile is in `~/.config/mozilla` and
is not affected.

Test leftovers: the database holds the 8 test jobs (with the headers and cookies sent by the
test profile). The download folder was set to `grabbit-test` for the test; that line has been
removed from `gui.ini`, so new downloads go to `~/Downloads`. The "still running" notification
is marked as already shown.

Downloaded tools: only PyInstaller's package group, into the project `.venv` by
`scripts/package.sh`, from PyPI (`uv` reported 4 packages installed; it may have used its
cache). Sizes as listed in `handoff/phase-6.md`: pyinstaller 6.22.3 (764,974 B),
pyinstaller-hooks-contrib 2026.10 (463,652 B), altgraph 0.17.5 (21,228 B), setuptools 84.2.1
(876,263 B).

Remove the installation:

```bash
rm -rf ~/.local/share/grabbit ~/.local/bin/grabbit ~/.local/share/applications/grabbit.desktop ~/.local/share/icons/hicolor/256x256/apps/grabbit.png
```

```bash
rm -f ~/.mozilla/native-messaging-hosts/com.grabbit.host.json ~/.config/{google-chrome,chromium,BraveSoftware/Brave-Browser}/NativeMessagingHosts/com.grabbit.host.json
```

Then remove the folders the install created (`rmdir` leaves anything that is no longer empty):

```bash
rmdir ~/.mozilla/native-messaging-hosts ~/.mozilla ~/.config/{google-chrome,chromium,BraveSoftware/Brave-Browser}/NativeMessagingHosts ~/.config/{google-chrome,chromium,BraveSoftware/Brave-Browser,BraveSoftware}
```

Test downloads and build output, if no longer wanted: `~/Downloads/grabbit-test`, `dist/`, `build/`.
