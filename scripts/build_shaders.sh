#!/usr/bin/env bash
# Bake the river's shaders (grabbit/app/river/shaders/*.vert, *.frag) into the .qsb files beside
# them, which the app loads: OpenGL, OpenGL ES, Direct3D 11 and Metal in one file. Run it after
# changing a shader and commit the result; the app itself never compiles any.
#
# The baker, qsb, comes with pyside6-addons, which Grabbit does not need otherwise. uv puts it in
# a throwaway environment.
set -euo pipefail
root=$(cd -- "$(dirname -- "$0")/.." && pwd -P)
cd -- "$root/grabbit/app/river/shaders"
version=$(cd -- "$root" && uv run python -c "import PySide6; print(PySide6.__version__)")
for source in *.vert *.frag; do
  uv run --no-project --with "pyside6==$version" pyside6-qsb --qt6 -s -o "$source.qsb" "$source"
done
sha256sum -- *.vert *.frag > SOURCES.sha256 # a test compares it: nobody forgets to bake
