#!/usr/bin/env bash
# Register Grabbit's native messaging host with Chrome, Chromium, Brave and Firefox (Linux).
#
#   scripts/install_host.sh [--app PACKAGED_GRABBIT] [CHROME_EXTENSION_ID...]
#
# The ID is shown on the extension's card at chrome://extensions (brave://extensions) with
# Developer mode on. Without an argument, two IDs are allowed: the one Chrome gives this folder's
# extension/ when it is added with "Load unpacked", and the fixed one of the folder that
# scripts/build_extension.py makes. Pass every ID if yours differ.
# Firefox needs no ID: the manifest fixes it.
#
# Without --app the host runs from this checkout: run `uv sync` first, and run this again after
# moving it. With --app (what scripts/install.sh does) the packaged program is the host.
set -euo pipefail
export LC_ALL=C

die() { echo "install_host: $*" >&2; exit 1; }

root=$(cd -- "$(dirname -- "$0")/.." && pwd -P)
if [[ ${1-} == --app ]]; then
  [[ -x ${2-} && -f $2 ]] || die "not a program: ${2-}"
  command=("$(realpath -- "$2")" --native-host)
  shift 2
else
  command=("$root/.venv/bin/python" "$root/grabbit/host/host.py")
  [[ -x ${command[0]} ]] || die "${command[0]} is missing: run 'uv sync' first"
fi

if (($# == 0)); then
  # Chrome derives an unpacked extension's ID from the SHA-256 of its path
  set -- "$(printf %s "$root/extension" | sha256sum | cut -c1-32 | tr 0-9a-f a-p)" \
    pfjkjiofebbihjobolidpbeombgkfgpn # the key in build_extension.py
fi
for id; do
  [[ $id =~ ^[a-p]{32}$ ]] || die "not a Chrome extension ID (32 letters a-p): $id"
done
firefox_id=grabbit-6e104b886eaf@grabbit.local

wrapper=${XDG_DATA_HOME:-$HOME/.local/share}/grabbit/grabbit-host
mkdir -p "$(dirname -- "$wrapper")"
allowed=$(printf 'chrome-extension://%s/ ' "$@")$firefox_id
{
  echo '#!/usr/bin/env bash'
  printf 'GRABBIT_ALLOWED_ORIGINS=%q exec' "$allowed"
  printf ' %q' "${command[@]}"
  echo ' "$@"'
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
