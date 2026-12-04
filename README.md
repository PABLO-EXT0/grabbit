# Grabbit

A download manager for Linux and Windows, with a browser extension that finds the video and audio
playing on a page and sends it to the app in one click.

- Fast downloads over several connections; pause and resume survive a restart.
- HLS and DASH streams saved as a single mp4. `yt-dlp` fallback for pages it cannot read.
- A Download button on every video, and optional takeover of large browser downloads.
- Playlists, channels and profiles: pick the videos a page lists (up to 5000) and save them,
  numbered, in one folder (needs `yt-dlp`; no logins).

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

## Updates

- **App:** Grabbit asks GitHub for the latest release at startup and once a day (nothing about you
  is sent; turn it off in **Settings**), or when you press **Check for updates**. **Install … and
  restart** downloads it, checks it against the release's `SHA256SUMS` and installs it. Running
  downloads are only stopped after you agree, and resume afterwards. A source checkout just links
  to the releases page.
- **Firefox:** the signed `.xpi` updates itself. A temporary add-on does not.
- **Chrome and others:** if you loaded the folder the app installs
  (`~/.local/share/grabbit/extension`, on Windows `%LOCALAPPDATA%\Grabbit\chrome-extension`), it
  reloads itself after an app update. A folder you unzipped yourself from the extension zip
  **cannot update itself**: replace it and press reload on `chrome://extensions`.
- Versions before 0.2.0 do not update themselves: install 0.2.0 by hand once, app and extension.

## Use

Play a video, then click the button over it, or open the Grabbit toolbar button and press
**Download**. The app starts by itself. In the app, `Ctrl+N` adds an address by hand and
`Ctrl+L` adds a playlist; the popup has **Get playlist from this page**. A channel, model or
uploads page works the same way: raise **List up to** for a long one, narrow it with **Filter**.
Videos already in your downloads start unchecked. Where `yt-dlp` cannot list a page, Grabbit reads
the video links on it, which is a guess: check the selection.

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

**Release:** raise the version in `grabbit/__init__.py` and `extension/manifest.json`, then push
the matching `v*` tag. GitHub Actions builds and publishes the Windows, Linux and Chrome files
with `SHA256SUMS`. With the repository secrets `AMO_JWT_ISSUER` and `AMO_JWT_SECRET` (API keys
from addons.mozilla.org) it also signs the Firefox extension and adds `grabbit-firefox.xpi` and
`updates.json`. Without them, sign the extension yourself (unlisted) and upload both with:

```bash
uv run python scripts/firefox_release.py path/to/signed.xpi --upload
```

Until then, that release has no Firefox download and installed copies find no update.
