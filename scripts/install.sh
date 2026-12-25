#!/usr/bin/env bash
# Install the packaged Grabbit for this user (Linux) and register it with the browsers.
#
#   scripts/package.sh                                      # builds dist/grabbit
#   scripts/install.sh [BUILD_FOLDER] [CHROME_EXTENSION_ID...]
#
# Running it again upgrades. Downloads, the job list and settings are not touched.
set -euo pipefail
export LC_ALL=C

die() { echo "install: $*" >&2; exit 1; }

root=$(cd -- "$(dirname -- "$0")/.." && pwd -P)
build=$root/dist/grabbit
if [[ ${1-} == */* ]]; then
  build=$1
  shift
fi
[[ -x $build/grabbit ]] || die "no build in $build: run scripts/package.sh first"

share=${XDG_DATA_HOME:-$HOME/.local/share}
data=$share/grabbit
mkdir -p "$data" "$HOME/.local/bin" "$share/applications" "$share/icons/hicolor/256x256/apps"

# Copy beside the old version first, so that a failed copy leaves it working.
replace() { # source folder, target folder
  rm -rf -- "$2.new"
  cp -R -- "$1" "$2.new"
  rm -rf -- "$2"
  mv -- "$2.new" "$2"
}
replace "$build" "$data/app"
replace "$root/extension" "$data/extension"
rm -rf -- "$data/extension/tests"
program=$data/app/grabbit
ln -sfn -- "$program" "$HOME/.local/bin/grabbit"
cp -- "$root/grabbit/app/icon.png" "$share/icons/hicolor/256x256/apps/grabbit.png"

# Desktop entry quoting: backslash-escape inside quotes, escape that again for the file, %% for %.
exec=${program//\\/\\\\\\\\}
for char in '"' '`' '$'; do
  exec=${exec//"$char"/"\\\\$char"}
done
exec=${exec//%/%%}
cat >"$share/applications/grabbit.desktop" <<DESKTOP
[Desktop Entry]
Type=Application
Name=Grabbit
Comment=Download manager with video detection
Exec="$exec" %U
MimeType=x-scheme-handler/magnet;application/x-bittorrent;
Icon=grabbit
Categories=Network;FileTransfer;
StartupWMClass=grabbit
DESKTOP

# Magnet links and .torrent files clicked anywhere open Grabbit.
if command -v xdg-mime >/dev/null; then
  xdg-mime default grabbit.desktop x-scheme-handler/magnet application/x-bittorrent ||
    echo "install: warning: could not make Grabbit the app for torrent links" >&2
fi

# Chrome's ID for the extension folder installed here comes from its path. The second ID is the
# fixed one of the folder that scripts/build_extension.py makes.
if (($# == 0)); then
  set -- "$(printf %s "$data/extension" | sha256sum | cut -c1-32 | tr 0-9a-f a-p)" \
    pfjkjiofebbihjobolidpbeombgkfgpn
fi
"$root/scripts/install_host.sh" --app "$program" "$@"

for tool in ffmpeg ffprobe; do
  command -v "$tool" >/dev/null || echo "install: warning: $tool not found; streams need it" >&2
done
echo "Installed Grabbit. Start it from the application menu or with $HOME/.local/bin/grabbit"
echo "Browser extension folder: $data/extension"
