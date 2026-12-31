# Grabbit

A download manager for Linux, Windows and Android, with a browser extension that finds the video and audio
playing on a page and sends it to the app in one click.

- Fast downloads over several connections; pause and resume survive a restart.
- HLS and DASH streams saved as a single mp4. `yt-dlp` fallback for pages it cannot read.
- A Download button on every video, and optional takeover of large browser downloads. When a
  taken-over file finishes, Grabbit says which folder it is in, with a button that opens it.
- Playlists, channels and profiles: pick the videos a page lists (up to 5000) and save them,
  numbered, in one folder (needs `yt-dlp`).
- Sites that ask you to sign in or prove you are not a robot (YouTube does, now and then): off by
  default, Settings has "Use browser's sign-in", and yt-dlp then reads that browser's cookies on your
  computer and sends them only to the site they belong to. In Firefox, use a normal tab to sign in, not a
  container or private one. YouTube can restrict an account used for downloading. On Android, sign in once in the app's Browser tab and download from there.

## Download

| | File |
|---|---|
| Windows app (10 or newer, 64-bit) | [Grabbit-Setup.exe](https://github.com/PABLO-EXT0/grabbit/releases/latest/download/Grabbit-Setup.exe) |
| Linux app (x86-64, glibc 2.35 or newer) | [grabbit-linux-x64.tar.gz](https://github.com/PABLO-EXT0/grabbit/releases/latest/download/grabbit-linux-x64.tar.gz) |
| Firefox extension (140+, signed) | [grabbit-firefox.xpi](https://github.com/PABLO-EXT0/grabbit/releases/latest/download/grabbit-firefox.xpi) |
| Chrome, Chromium, Brave, Edge extension | [grabbit-chrome-extension.zip](https://github.com/PABLO-EXT0/grabbit/releases/latest/download/grabbit-chrome-extension.zip) |
| Android app (8.0 or newer, 64-bit ARM) | [Grabbit-android-arm64.apk](https://github.com/PABLO-EXT0/grabbit/releases/latest/download/Grabbit-android-arm64.apk) |

On a computer you need both the app and the [extension](#extension). Windows needs nothing
more. On Linux, streams also need `ffmpeg`, and playlists and video pages `yt-dlp` with
[Deno](https://deno.com).

## Torrents (Linux and Android)

Click a magnet link or a `.torrent` file, pick the files, and it joins the list. Torrents
download only while [Underpass](https://github.com/PABLO-EXT0/Underpass) is connected, pause
when it disconnects, and stop sharing as soon as they are done. Before and
while it downloads, Grabbit shows how many seeders a torrent has and what is holding its speed.

On Linux, a torrent with a video in it downloads in playing order. **Watch** appears once its start and end
are here and opens Grabbit's own player; jumping ahead fetches from there. The player reads from a
private address on this computer only.

## Windows

Open `Grabbit-Setup.exe`. It needs no administrator and nothing else to install: when Grabbit first
starts it downloads [ffmpeg](https://www.gyan.dev/ffmpeg/builds/) and Deno (about 160 MB, once), checks
them against fixed checksums and keeps them in `%LOCALAPPDATA%\Grabbit\tools`. Copies you already have
on `PATH` are used instead.

The setup is not code-signed, so Windows may warn about it.

## Linux

```bash
tar -xzf grabbit-linux-x64.tar.gz
```
```bash
grabbit-linux-x64/scripts/install.sh
```

Installs into your home folder. Start Grabbit from the application menu. Install `ffmpeg`,
`yt-dlp` and Deno with your package manager.

## Android

A standalone app with its own browser; it needs neither the computer app nor the extension. Open
the downloaded `.apk` and allow your browser or file manager to install apps when Android asks.
`ffmpeg` and `yt-dlp` are built in, and the app fetches the latest `yt-dlp` release when it starts.

Share a link to Grabbit, paste it, or play a video in the **Browser** tab and download what it
finds there.

Some sites check your browser before they show a page. On Android, when a pasted or shared video
link can't be read directly, Grabbit loads its page out of sight and lists the qualities where you
pasted it. If the site asks for something first, such as that check or a sign-in, the page is shown
so you can answer it. On desktop the link opens in your browser, where the extension reads the
qualities and Grabbit asks which one you want. If nothing is asked, use the extension's button on
the video.

On desktop, use **First N videos** or **Fit to storage budget** in the playlist dialog, then check
the size estimate before confirming. The download's **More** menu lets you change quality on an
unstarted queued download, or download a new copy of a finished video while keeping the original.

For Android playlists, select the first N listed videos or fit the selection to an approximate
storage budget. Review the estimate and confirm before downloading. For supported videos,
**More → Change quality** edits an unstarted queued or paused download in place. Select multiple
downloads (or **Select all**) and tap **Change quality** to set a quality for the selection. Running
downloads are skipped. For a partially downloaded paused item, you can explicitly queue a new copy
while keeping the original progress. **More → Download again** on a finished video keeps the original file.

## Extension

- **Firefox:** download the `.xpi`, open `about:addons`, click the gear → **Install Add-on From
  File…** and pick it.
- **Chrome, Edge, Brave on Windows:** nothing to download, the app brings it. Open
  `chrome://extensions`, turn on **Developer mode**, click **Load unpacked**, paste
  `%LOCALAPPDATA%\Grabbit\chrome-extension` as the folder and choose it.
- **Chrome and others elsewhere:** unzip, open `chrome://extensions`, turn on **Developer mode**,
  click **Load unpacked** and choose the unzipped folder. Keep that folder where it is.

## Updates

- **App:** Grabbit asks GitHub for the latest release at startup and once a day (nothing about you
  is sent; turn it off in **Settings**), or when you press **Check for updates**. **Install … and
  restart** downloads it, checks it against the release's `SHA256SUMS` and installs it. Running
  downloads are only stopped after you agree, and resume afterwards. A source checkout just links
  to the releases page.
- **Android:** the app asks GitHub for the latest release when it starts (turn it off in
  **Settings**), or when you press **Check for updates** there. It downloads the new `.apk`, checks
  it against `SHA256SUMS` and opens Android's installer, where you confirm. The first time, Android
  asks you to allow Grabbit to install apps. Running downloads stop; resume them afterwards.
- **Firefox:** the signed `.xpi` updates itself. A temporary add-on does not. To check by hand, press
  **Check for updates** at the bottom of the extension popup (its version shows next to the title): a newer signed add-on becomes
  **Update to …**, which opens a page whose **Install** link shows Firefox's install prompt.
- **Chrome and others:** if you loaded the folder the app installs
  (`~/.local/share/grabbit/extension`, on Windows `%LOCALAPPDATA%\Grabbit\chrome-extension`), it
  reloads itself after an app update. A folder you unzipped yourself from the extension zip
  **cannot update itself**: replace it and press reload on `chrome://extensions`. **Check for
  updates** in the popup reloads files the app already installed, and otherwise says whether
  to update the app or that folder.
- Versions before 0.2.0 do not update themselves: install 0.2.0 by hand once, app and extension.

## Use

Play a video, then click the button over it, or open the Grabbit toolbar button and press
**Download**. The app starts by itself. In the app, `Ctrl+N` adds addresses by hand (paste one or
many, and pick a quality down to **Audio only**) and `Ctrl+L` adds a playlist; the popup has
**Get playlist from this page**. A channel, model or
uploads page works the same way: raise **List up to** for a long one, narrow it with **Filter**.
Videos already in your downloads start unchecked. Where `yt-dlp` cannot list a page, Grabbit reads
the video links on it, which is a guess: check the selection.

## The window

**Now** is a river: every running download is a stream that flows from its site into its picture,
which fills as the file arrives. Swipe across a stream to pause it, pull the two banks together to
limit the speed, or pull the pebble on a stream to limit that download. Every gesture also has a
button. **Waiting** lies upstream and **Library** downstream; Playlists, Compress, Sites, Schedule
and Settings are in the menu at the top right. `Ctrl+K` searches every command. Grabbit is always
dark.

The pictures are the site's own preview picture (asked for, without cookies, only while the
download runs and never on a metered connection you are waiting out) or a frame of the finished
file. Set `GRABBIT_NO_PICTURE_LOOKUPS=1` to never ask a site for one.

## The list

`Ctrl+J`, or the menu at the top right, shows every download as a table. Filter it with the
**All**, **Active**, **Done** and **Failed** buttons, by type or site, or by searching; click
**Name**, **Size** or **Added** to sort. Right-click a download, or use **More**, to rename it, copy
its link, open the page it came from, download it again, or resume or pause one site only.
**Remove** keeps finished files unless you tick **Also delete the downloaded files**. In
**Settings** you can set the default quality and have downloads wait while the system calls the
connection metered. At most two video pages download at once, and H.264/AAC is preferred so files
play everywhere.

## Good to know

- **No DRM.** Protected content is detected and refused. Live streams are not supported.
- To download what you see, the app receives the cookies for that address and keeps them with the
  job until you **Remove** it.
- If the extension cannot reach Grabbit, run the setup (on Linux `install.sh`) again. If Chrome shows
  another extension ID than `pfjkjiofebbihjobolidpbeombgkfgpn`, pass it: `install.sh <ID>`, or on
  Windows `install_windows.ps1 -ExtensionId <ID>` from `Grabbit-windows-x64.zip`.
- Log: `~/.local/share/grabbit/logs/grabbit.log`, on Windows
  `%LOCALAPPDATA%\Grabbit\data\logs\grabbit.log`.
- Uninstall on Linux: delete `~/.local/share/grabbit`, `~/.local/bin/grabbit`,
  `~/.local/share/applications/grabbit.desktop` and the `com.grabbit.host.json` files the installer
  listed. On Windows: **Settings → Apps → Installed apps**.

## Development

Needs [uv](https://docs.astral.sh/uv/).

```bash
make lint test
```
```bash
node --test extension/tests/*.test.js
```
```bash
uv run python -m grabbit.app
```

`scripts/install_host.sh` registers a checkout with the browsers; `make extension` builds the
Chrome folder.

**Release:** raise the version in `grabbit/__init__.py` and `extension/manifest.json` and merge
into `main`. Once every check of that push has passed, GitHub Actions publishes the Windows,
Linux, Android and Chrome files (`Grabbit-windows-x64.zip` among them: installed copies update
from it) with `SHA256SUMS`, and tags the commit `vX.Y.Z`. A push whose version is already
released, or older than the latest release, releases nothing. Pushing the `v*` tag yourself
still works. The files go to a draft that is published only when it holds all of them, so a run
that failed halfway is repaired with **Re-run failed jobs**.

A second job, `firefox`, needs the repository secrets
`AMO_JWT_ISSUER` and `AMO_JWT_SECRET` (API keys from addons.mozilla.org): it submits the
extension to Mozilla unless that version was submitted already, waits about 15 minutes for the
approval, then adds `grabbit-firefox.xpi`, `updates.json` and their `SHA256SUMS` lines to the
release. If Mozilla is slower, that job fails; use **Re-run failed jobs** on the run later (not
**Re-run all jobs**, which on `main` sees the release and skips this job). It
finds the submission, waits again, and adds only what is missing (published files are never
replaced, and the lines already in `SHA256SUMS` stay as they are). A version Mozilla rejected
fails with its own message: release a new version. Without the keys, sign the extension
yourself (unlisted) and upload both with:

```bash
uv run python scripts/firefox_release.py path/to/signed.xpi --upload
```

Until the add-on is on the release, installed copies find no Firefox update.

**Android:** needs JDK 17 or newer, the Android SDK (platform 35) and Gradle 8.10.2:

```bash
cd android && gradle testDebugUnitTest assembleDebug
```

A release also builds the signed `Grabbit-android-arm64.apk`, from the repository secrets
`ANDROID_KEYSTORE_BASE64` (the keystore, base64) and `ANDROID_KEYSTORE_PASSWORD`; the key's alias
is `grabbit`. Android only installs an update signed with the same key: lose it, and every user has
to uninstall and start over.

## License

[GPL-3.0](LICENSE). The Android app includes
[youtubedl-android](https://github.com/yausername/youtubedl-android) (GPL-3.0), `yt-dlp`, FFmpeg
and QuickJS under their own licenses.

## Code signing policy

Windows releases are not signed yet. This project is applying to SignPath Foundation. Once accepted: free code
signing provided by [SignPath.io](https://about.signpath.io), certificate by [SignPath Foundation](https://signpath.org).

Author, reviewer and approver: [PABLO-EXT0](https://github.com/PABLO-EXT0)

## Privacy

Grabbit has no telemetry and no analytics. It connects to the sites you download from, and to GitHub to check for
updates (at startup and daily; you can turn this off in Settings). On Windows, the installed app also downloads ffmpeg
(from GitHub) and Deno (from files.pythonhosted.org) when it first starts, and again when a new version of Grabbit
asks for newer ones. The browser extension talks to the app on your own
computer. Browser cookies are used only for the downloads that need them, and are sent only to the site they belong
to. How to uninstall is under "Good to know".
