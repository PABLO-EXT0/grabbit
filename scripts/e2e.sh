#!/usr/bin/env bash
# End-to-end test: headless app + native host, a plain file, HLS and DASH. See tests/e2e.py.
#   scripts/e2e.sh                          from this checkout
#   scripts/e2e.sh dist/grabbit/grabbit     against the packaged build
set -euo pipefail
if (($#)); then set -- "$(realpath -- "$1")"; fi
cd -- "$(dirname -- "$0")/.."
exec uv run python -m tests.e2e "$@"
