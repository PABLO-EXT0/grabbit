#!/usr/bin/env bash
# Register Grabbit's native messaging host with Chrome, Chromium, Brave and Firefox (Linux).
#
#   scripts/install_host.sh [CHROME_EXTENSION_ID...]
#
# The ID is shown on the extension's card at chrome://extensions (brave://extensions) with
# Developer mode on. Without an argument, the ID that Chrome gives this folder's extension/
# when it is added with "Load unpacked" is used. Pass every ID if yours differ.
# Firefox needs no ID: the manifest fixes it.
#
# Run `uv sync` first. The host points into this checkout: run this again after moving it.
set -euo pipefail
export LC_ALL=C

die() { echo "install_host: $*" >&2; exit 1; }

root=$(cd -- "$(dirname -- "$0")/.." && pwd -P)
python=$root/.venv/bin/python
host=$root/grabbit/host/host.py
[[ -x $python ]] || die "$python is missing: run 'uv sync' first"

if (($# == 0)); then
  # Chrome derives an unpacked extension's ID from the SHA-256 of its path
  set -- "$(printf %s "$root/extension" | sha256sum | cut -c1-32 | tr 0-9a-f a-p)"
fi
for id; do
  [[ $id =~ ^[a-p]{32}$ ]] || die "not a Chrome extension ID (32 letters a-p): $id"
done
firefox_id=grabbit@grabbit.local

chmod +x "$host"
wrapper=${XDG_DATA_HOME:-$HOME/.local/share}/grabbit/grabbit-host
mkdir -p "$(dirname -- "$wrapper")"
allowed=$(printf 'chrome-extension://%s/ ' "$@")$firefox_id
{
  echo '#!/usr/bin/env bash'
  printf 'GRABBIT_ALLOWED_ORIGINS=%q exec %q %q "$@"\n' "$allowed" "$python" "$host"
} >"$wrapper"
chmod 755 "$wrapper"

path=${wrapper//\\/\\\\}
path=${path//\"/\\\"}

write_manifest() { # directory, key, JSON list
  mkdir -p "$1"
  cat >"$1/com.grabbit.host.json" <<JSON
{
  "name": "com.grabbit.host",
  "description": "Grabbit download manager",
  "path": "$path",
  "type": "stdio",
  "$2": [$3]
}
JSON
  echo "wrote $1/com.grabbit.host.json"
}

origins=$(printf '"chrome-extension://%s/", ' "$@")
config=${XDG_CONFIG_HOME:-$HOME/.config}
for browser in google-chrome chromium BraveSoftware/Brave-Browser; do
  write_manifest "$config/$browser/NativeMessagingHosts" allowed_origins "${origins%, }"
done
write_manifest "$HOME/.mozilla/native-messaging-hosts" allowed_extensions "\"$firefox_id\""
echo "Chrome extension IDs allowed: $*"
