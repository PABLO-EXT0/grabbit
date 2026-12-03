# Grabbit

A download manager for Linux and Windows, with a browser extension that finds the video and audio
playing on a page and sends it to the app in one click.

- Fast downloads over several connections; pause and resume survive a restart.
- HLS and DASH streams saved as a single mp4. `yt-dlp` fallback for pages it cannot read.
- A Download button on every video, and optional takeover of large browser downloads.
- Playlists: pick the videos a page lists and save them, numbered, in one folder (needs `yt-dlp`;
  no logins).

## Download

| | File |
|---|---|
| Windows app (`Grabbit.exe` + installer) | [Grabbit-windows-x64.zip](https://github.com/PABLO-EXT0/grabbit/releases/latest/download/Grabbit-windows-x64.zip) |
| Linux app (x86-64, glibc 2.35 or newer) | [grabbit-linux-x64.tar.gz](https://github.com/PABLO-EXT0/grabbit/releases/latest/download/grabbit-linux-x64.tar.gz) |
| Firefox extension (140+, signed) | [grabbit-firefox.xpi](https://github.com/PABLO-EXT0/grabbit/releases/latest/download/grabbit-firefox.xpi) |
| Chrome, Chromium, Brave, Edge extension | [grabbit-chrome-extension.zip](https://github.com/PABLO-EXT0/grabbit/releases/latest/download/grabbit-chrome-extension.zip) |

You need both the app and the extension. Streams also need `ffmpeg` and `ffprobe`; `yt-dlp` is
optional. Neither is bundled.

## Windows

Unzip, then run in that folder (no administrator needed):

```powershell
powershell -ExecutionPolicy Bypass -File install_windows.ps1
```

The build is not code-signed, so Windows may warn about it. To get ffmpeg and yt-dlp:

```powershell
winget install Gyan.FFmpeg
```
```powershell
winget install yt-dlp.yt-dlp
```

## Linux

```bash
tar -xzf grabbit-linux-x64.tar.gz
```
```bash
grabbit-linux-x64/scripts/install.sh
```

Installs into your home folder. Start Grabbit from the application menu. Install `ffmpeg` and
`yt-dlp` with your package manager.

## Extension

- **Firefox:** download the `.xpi`, open `about:addons`, click the gear → **Install Add-on From
  File…** and pick it.
- **Chrome and others:** unzip, open `chrome://extensions`, turn on **Developer mode**, click
  **Load unpacked** and choose the unzipped folder. Keep that folder where it is.

## Use

Play a video, then click the button over it, or open the Grabbit toolbar button and press
**Download**. The app starts by itself. In the app, `Ctrl+N` adds an address by hand and
`Ctrl+L` adds a playlist; the popup has **Get playlist from this page**.

## Good to know

- **No DRM.** Protected content is detected and refused. Live streams are not supported.
- To download what you see, the app receives the cookies for that address and keeps them with the
  job until you **Remove** it.
- If the extension cannot reach Grabbit, run the install script again. If Chrome shows an
  extension ID the script did not print, pass it: `install.sh <ID>`, or on Windows
  `install_windows.ps1 -ExtensionId <ID>`.
- Log: `~/.local/share/grabbit/logs/grabbit.log`, on Windows
  `%LOCALAPPDATA%\Grabbit\data\logs\grabbit.log`.
- Uninstall on Linux: delete `~/.local/share/grabbit`, `~/.local/bin/grabbit`,
  `~/.local/share/applications/grabbit.desktop` and the `com.grabbit.host.json` files the installer
  listed. On Windows: delete `%LOCALAPPDATA%\Grabbit` and the Start menu shortcut.

## Development

Needs [uv](https://docs.astral.sh/uv/).

```bash
make lint test
```
```bash
node --test extension/tests/
```
```bash
uv run python -m grabbit.app
```

`scripts/install_host.sh` registers a checkout with the browsers; `make extension` builds the
Chrome folder.

**Release:** raise `version` in `extension/manifest.json` and push a `v*` tag; GitHub Actions
builds and publishes the Windows, Linux and Chrome files. Then upload the Mozilla-signed add-on:
`gh release upload <tag> grabbit-firefox.xpi`.
