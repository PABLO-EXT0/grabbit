# Grabbit

A download manager for Linux and Windows with a browser extension that finds the video and audio playing on
a page and sends it to the app with one click.

## Features

- Fast, resumable downloads over several connections. Pause and resume survive a restart.
- HLS and DASH streams saved as a single mp4 (needs `ffmpeg`). If a stream fails and `yt-dlp`
  is installed, you can try it on the page instead.
- Firefox, Chrome, Chromium, Brave and (on Windows) Edge extension: a list of detected media in the toolbar popup
  and a Download button over every visible video. If nothing was detected for a video
  (e.g. a custom player), the button hands the page to `yt-dlp` when it is installed.
- Optional "Take over browser downloads of 10 MB and more".
- Tray icon, notifications, Open file / Open folder, optional subfolders by file type.

## Install on Linux

For Windows, see [Windows](#windows). Needs `ffmpeg` and `ffprobe` (for streams), and `yt-dlp` if you want that fallback.
`notify-send` is only used for notifications when there is no system tray.
Building or running from a checkout needs [uv](https://docs.astral.sh/uv/).

### 1. App and native host

The native host is the small program the browser starts to talk to the app. Both ways below
register it for Firefox, Chrome, Chromium and Brave.

**Packaged** (installs into your home folder, no root):

```bash
scripts/package.sh
```
```bash
scripts/install.sh
```

Start Grabbit from the application menu or with `~/.local/bin/grabbit`. The build contains
Python and Qt, not ffmpeg, and is meant for the machine (distribution) it was built on. Running
the two commands again upgrades it.

**From the checkout:**

```bash
uv sync
```
```bash
scripts/install_host.sh
```
```bash
uv run python -m grabbit.app
```

Run `scripts/install_host.sh` again if you move the folder.

### 2. Extension

The extension folder is `~/.local/share/grabbit/extension` after a packaged install (under
`$XDG_DATA_HOME` if you set it), or `extension/` in the checkout.

**Firefox** (140 or newer):

1. Open `about:debugging#/runtime/this-firefox`.
2. Click **Load Temporary Add-on…** and choose `manifest.json` in the extension folder.
3. If a site's media is not detected, check that Grabbit has access to all websites in
   `about:addons` → Grabbit → Permissions.

The extension is not signed, so Firefox **forgets it when it closes**: repeat these steps after
a restart. A permanent install needs a copy signed by Mozilla, which this project does not do.

Firefox reads the host registration from `~/.mozilla/native-messaging-hosts/`, also when your
profile lives under `~/.config/mozilla/firefox`. Flatpak and Snap browsers are not covered.

**Chrome, Chromium, Brave:** build their folder, which leaves Firefox's settings out of the
manifest:

```bash
make extension
```

Then open `chrome://extensions` (or `brave://extensions`), turn on **Developer mode**, click
**Load unpacked** and choose `dist/chrome-extension` (the same files are zipped as
`dist/grabbit-chrome-extension-<version>.zip`; unzip before loading). The install scripts allow
its ID, `pfjkjiofebbihjobolidpbeombgkfgpn`. The plain extension folder loads in Chrome too, which
may warn about the settings meant for Firefox. If the ID on the extension's card is not one the install script printed,
register it: `scripts/install_host.sh <ID>` (packaged: `scripts/install.sh <ID>`).

## Windows

The build is made for 64-bit Windows 10 and 11 by GitHub Actions (see
[Releases](#cutting-a-release)). It is not code-signed, so Windows may warn about it.

### Install

1. Unzip `Grabbit-windows-x64.zip`.
2. In that folder, run (no administrator needed):

```powershell
powershell -ExecutionPolicy Bypass -File install_windows.ps1
```

This copies Grabbit to `%LOCALAPPDATA%\Grabbit`, adds a Start menu shortcut and registers the
native host for Firefox, Chrome, Chromium, Edge and Brave (under `HKEY_CURRENT_USER`). To
upgrade, quit Grabbit and run the new zip's script.

### ffmpeg and yt-dlp

Neither is in the zip: ffmpeg builds that can be passed on come with their own GPL or LGPL
duties and weigh about 100 MB, and yt-dlp is only useful while it is new. Streams need
`ffmpeg.exe` and `ffprobe.exe`; `yt-dlp.exe` is optional. Grabbit looks on `PATH`, then in its
program folder, then in `%LOCALAPPDATA%\Grabbit\tools`, which upgrades leave alone. Either copy
the programs into `tools`, or:

```powershell
winget install Gyan.FFmpeg
```
```powershell
winget install yt-dlp.yt-dlp
```

After changing `PATH`, quit Grabbit and the browser, then start them again.

### Browser extension

**Chrome, Edge, Brave, Chromium:** open `chrome://extensions` (`edge://extensions`,
`brave://extensions`), turn on **Developer mode**, click **Load unpacked** and choose
`%LOCALAPPDATA%\Grabbit\chrome-extension`. Its ID is always
`pfjkjiofebbihjobolidpbeombgkfgpn`, which the installer allows. After an upgrade, press the
reload button on the extension's card.

If you load a copy that shows another ID, allow it too:
`install_windows.ps1 -ExtensionId <ID>`.

**Firefox:** as [below](#2-extension), with `%LOCALAPPDATA%\Grabbit\extension\manifest.json`.

### Uninstall

Quit Grabbit and remove the extension. Delete `%LOCALAPPDATA%\Grabbit` (program, job list with
cookies, settings, logs), the Start menu shortcut `Grabbit`, and the key
`NativeMessagingHosts\com.grabbit.host` under `HKEY_CURRENT_USER\Software\` in `Mozilla`,
`Google\Chrome`, `Chromium`, `Microsoft\Edge` and `BraveSoftware\Brave-Browser`.

## Usage

- **From the browser:** play a video, then click the Grabbit toolbar button (in Firefox it is
  in the puzzle-piece menu until you pin it) and press **Download**, or use the button over the
  video. The app starts by itself if it is not running.
- **Take over downloads:** tick the box in the popup. A download of 10 MB or more moves to
  Grabbit once the app has accepted it; the entry in the browser shows as cancelled and can be
  retried there. If the app cannot take it, the browser carries on and the popup says why.
  Downloads of unknown size, from forms (POST), from private windows or started by other
  extensions stay in the browser.
- **In the app:** Add URL (`Ctrl+N`), Pause, Resume, Cancel, Remove, Open file, Open folder.
  Settings has the download folder, connections per file, downloads at once and subfolders.
  With a system tray, closing the window keeps downloads running; use **Quit** to stop.
- **Command line:** `uv run python -m grabbit.core add URL -o FOLDER` (also `list`, `pause`,
  `resume`, `cancel`; see `--help`).

**Privacy:** to download what you see, the app receives the cookies for that address and keeps
them with the job, including after it has finished, until you **Remove** it. Removing deletes
the record (finished files stay on disk). The database is readable only by you, and the log
leaves out cookies and the query part of addresses.

## Limitations

- **No DRM.** Protected content (Widevine, PlayReady, FairPlay, SAMPLE-AES) is detected and
  refused. Grabbit will not work around it.
- Live streams are not supported. Subtitles are ignored; one audio track is chosen.
- Pages that need a login usually fail with the yt-dlp fallback, which gets no cookies.
- Some sites list many entries for one video, or none until it plays.
- Servers without range support download over one connection and restart from zero on resume.
- A packaged install cannot appear in the application menu if your home path contains `%`.

## Troubleshooting

| Problem | What to do |
|---|---|
| "No such native application" / "Could not reach Grabbit" | Run `scripts/install_host.sh` (packaged: `scripts/install.sh`). In Chrome, check the extension ID. |
| "This extension is not allowed to use Grabbit" | Register the ID shown on the extension's card, as above. |
| "Grabbit did not start" | Read the log, or start the app in a terminal. |
| Nothing detected | Start the video, then reload the page. Pages opened before the extension was loaded need a reload. |
| Streams fail at once | Install `ffmpeg` and `ffprobe`. |
| 403 or "link expired" | Open the page again and send the media again. |

Log file: `~/.local/share/grabbit/logs/grabbit.log` (or under `$XDG_DATA_HOME` /
`$GRABBIT_HOME`); on Windows `%LOCALAPPDATA%\Grabbit\data\logs\grabbit.log`. On Windows, run
the installer where these say to run `install_host.sh`.

## Uninstall (Linux)

Quit Grabbit and remove the extension in the browser. Then delete:

- `~/.local/share/grabbit/` (program, job list with cookies, settings, logs)
- `~/.local/bin/grabbit`, `~/.local/share/applications/grabbit.desktop`,
  `~/.local/share/icons/hicolor/256x256/apps/grabbit.png`
- `com.grabbit.host.json` in `~/.mozilla/native-messaging-hosts/` and in
  `~/.config/{google-chrome,chromium,BraveSoftware/Brave-Browser}/NativeMessagingHosts/`

Downloaded files are not touched.

## Development

```bash
make lint
```
```bash
make test
```
```bash
node --test extension/tests/
```
```bash
scripts/e2e.sh
```

`scripts/e2e.sh dist/grabbit/grabbit` runs the same test against the packaged build.
`uv run python -m tests.firefox_e2e` checks the extension in your installed Firefox, headless,
with a temporary HOME and profile. All tests use local servers only.

### Cutting a release

`.github/workflows/windows.yml` tests and builds on Windows for every push, and attaches
`Grabbit-windows-x64.zip` and the Chrome extension zip to a GitHub release for a tag `v*`. This
repository has no remote yet: create one on GitHub and push first. Then raise `version` in
`extension/manifest.json`, commit, and:

```bash
git tag v0.1.2
```
```bash
git push origin main v0.1.2
```

To build on a Windows machine instead, with uv installed:

```powershell
uv run --group package pyinstaller --noconfirm --clean packaging/windows.spec
```
```powershell
uv run python scripts/build_extension.py
```
```powershell
powershell -ExecutionPolicy Bypass -File scripts/install_windows.ps1
```
