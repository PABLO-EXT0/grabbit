"""Fail a release whose tag is not the version of both the app and the extension.

uv run python scripts/check_version.py v1.2.3
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))  # the workflow runs this without installing the project

from grabbit import __version__  # noqa: E402


def manifest_version() -> str:
    return json.loads((ROOT / "extension" / "manifest.json").read_text("utf-8"))["version"]


def problem(tag: str) -> str | None:
    app, extension = __version__, manifest_version()
    if tag == f"v{app}" == f"v{extension}":
        return None
    return f"Tag {tag!r} does not match the app ({app}) and the extension ({extension})."


if __name__ == "__main__":
    sys.exit(problem(sys.argv[1] if len(sys.argv) > 1 else ""))
