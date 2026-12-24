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
  --add-data "$root/grabbit/app/river/qml:grabbit/app/river/qml" \
  --add-data "$root/grabbit/app/river/shaders/*.qsb:grabbit/app/river/shaders" \
  --additional-hooks-dir "$root/packaging/hooks" \
  "$root/packaging/entry.py"
echo "Built $root/dist/grabbit. Install it with scripts/install.sh"
