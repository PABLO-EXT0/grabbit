"""Prepare a signed .xpi for a release: grabbit-firefox.xpi and the updates.json Firefox reads.

    uv run python scripts/firefox_release.py SIGNED.xpi [--upload] [--out dist/firefox]

--upload puts both on this version's GitHub release (needs `gh`, signed in). The release
workflow runs this itself when it has the keys to sign.
"""

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))  # the workflow runs this without installing the project

from grabbit import __version__  # noqa: E402

REPOSITORY = "PABLO-EXT0/grabbit"
NAME = "grabbit-firefox.xpi"  # what the README links


def build(xpi: Path, out: Path) -> tuple[Path, Path]:
    with zipfile.ZipFile(xpi) as packed:
        manifest = json.loads(packed.read("manifest.json"))
        signed = {"META-INF/mozilla.rsa", "META-INF/cose.sig"} & set(packed.namelist())
    if not signed:
        sys.exit(f"{xpi} is not signed by Mozilla: Firefox would refuse it.")
    if manifest["version"] != __version__:
        sys.exit(f"{xpi} is version {manifest['version']}, this checkout is {__version__}.")
    gecko = manifest["browser_specific_settings"]["gecko"]
    update = {
        "version": __version__,
        "update_link": f"https://github.com/{REPOSITORY}/releases/download/v{__version__}/{NAME}",
        "update_hash": "sha256:" + hashlib.sha256(xpi.read_bytes()).hexdigest(),
        "applications": {"gecko": {"strict_min_version": gecko["strict_min_version"]}},
    }
    out.mkdir(parents=True, exist_ok=True)
    made, listing = out / NAME, out / "updates.json"
    shutil.copyfile(xpi, made)
    listing.write_text(
        json.dumps({"addons": {gecko["id"]: {"updates": [update]}}}, indent=2) + "\n", "utf-8"
    )
    return made, listing


def main(argv: list[str]) -> None:
    parser = argparse.ArgumentParser(description=__doc__.partition("\n")[0])
    parser.add_argument("xpi", type=Path)
    parser.add_argument("--out", type=Path, default=ROOT / "dist" / "firefox")
    parser.add_argument("--upload", action="store_true")
    args = parser.parse_args(argv)
    files = [str(file) for file in build(args.xpi, args.out)]
    print(*files, sep="\n")
    if args.upload:
        command = ["gh", "release", "upload", f"v{__version__}", *files, "--clobber"]
        subprocess.run([*command, "--repo", REPOSITORY], check=True)


if __name__ == "__main__":
    main(sys.argv[1:])
