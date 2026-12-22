#!/usr/bin/env bash
# Build dist/grabbit/, a self-contained folder with Python and Qt (not ffmpeg).
set -euo pipefail
root=$(cd -- "$(dirname -- "$0")/.." && pwd -P)
cd -- "$root"
uv run --group package pyinstaller --noconfirm --clean --log-level WARN \
  --name grabbit --onedir --distpath "$root/dist" --workpath "$root/build" \
  --specpath "$root/build" --paths "$root" \
  --add-data "$root/grabbit/app/icon.png:grabbit/app" \
  --add-data "$root/grabbit/app/icons:grabbit/app/icons" \
  --add-data "$root/grabbit/app/fonts:grabbit/app/fonts" \
  "$root/packaging/entry.py"
echo "Built $root/dist/grabbit. Install it with scripts/install.sh"
