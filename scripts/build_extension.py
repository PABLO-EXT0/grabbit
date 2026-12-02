"""Build the Chrome flavour of extension/: an unpacked folder and a zip of it.

    uv run python scripts/build_extension.py [OUTPUT_FOLDER]     # default: dist/

extension/manifest.json is the only manifest to edit. It is Firefox's as it stands.
"""

import json
import shutil
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "extension"
# A public key. Chrome derives the extension's ID from it, so the ID is the same wherever the
# folder lies, and the installers can allow it. Nothing needs the private key.
KEY = (
    "MIIBIjANBgkqhkiG9w0BAQEFAAOCAQ8AMIIBCgKCAQEAs1/Em9fQZKK2albeq4nSHcxA6ozsNE7eX0E5joNgID9b"
    "rpncu6Gq6EpHacIhI21i2QCQEpzO1a4USO7bhUV1KC7LPgHw3DuMjLTiv9KNS03568Nk9gdmbMMyggpZm7/JXexW"
    "lASKnmLBCxOu20cNDbXOjIM99U2+qQjhyxjsmU7XCO3Q/DOupzTg6oMjDRR8F9JWr23z40QikhHiOhbkL+IRpskQ"
    "i37ZjDNCfkSTK5sLCx2PrIimwnkeYtebH/YlElvvxNzTQHwDGBBtB0Qqis86NpvbU2+ZsJk0XQbZ/Mlz39WOIJXM"
    "IzykXjZlj6Ei71GLFq6chhbN0Tfw4+1yCQIDAQAB"
)
CHROME_ID = "pfjkjiofebbihjobolidpbeombgkfgpn"
LEFT_OUT = ("package.json", "tests", "previews", "__pycache__", ".*")


def chrome_manifest(manifest):
    manifest = dict(manifest, key=KEY)
    del manifest["browser_specific_settings"]
    # Chrome warns about the event page that Firefox uses instead of a service worker.
    manifest["background"] = {k: v for k, v in manifest["background"].items() if k != "scripts"}
    return manifest


def build(out):
    folder = out / "chrome-extension"
    shutil.rmtree(folder, ignore_errors=True)
    shutil.copytree(SOURCE, folder, ignore=shutil.ignore_patterns(*LEFT_OUT))
    path = folder / "manifest.json"
    manifest = chrome_manifest(json.loads(path.read_text(encoding="utf-8")))
    path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    archive = out / f"grabbit-chrome-extension-{manifest['version']}.zip"
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as bundle:
        for file in sorted(folder.rglob("*")):
            if file.is_file():
                bundle.write(file, file.relative_to(folder).as_posix())
    return folder, archive


if __name__ == "__main__":
    for made in build(Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "dist"):
        print(made)
