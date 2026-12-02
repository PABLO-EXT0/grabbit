"""scripts/build_extension.py: what Chrome is given."""

import base64
import hashlib
import json
import zipfile

from scripts import build_extension as builder


def test_builds_a_folder_and_a_zip_for_chrome(tmp_path):
    folder, archive = builder.build(tmp_path)
    source = json.loads((builder.SOURCE / "manifest.json").read_text())
    manifest = json.loads((folder / "manifest.json").read_text())
    assert manifest["background"] == {"service_worker": "background.js", "type": "module"}
    assert "browser_specific_settings" not in manifest
    assert manifest["permissions"] == source["permissions"]
    assert archive.name == f"grabbit-chrome-extension-{source['version']}.zip"
    files = {p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file()}
    assert files == set(zipfile.ZipFile(archive).namelist())
    assert {"manifest.json", "background.js", "popup.html", "icons/icon-48.png"} <= files
    assert not [f for f in files if f == "package.json" or f.startswith("tests/")]
    assert "browser_specific_settings" in source  # Firefox's own is untouched


def test_the_id_is_the_one_of_the_key():
    digest = hashlib.sha256(base64.b64decode(builder.KEY)).hexdigest()[:32]
    assert digest.translate(str.maketrans("0123456789abcdef", "abcdefghijklmnop")) == (
        builder.CHROME_ID
    )


def test_the_installers_allow_that_id():
    for name in ("install_host.sh", "install.sh"):
        assert builder.CHROME_ID in (builder.ROOT / "scripts" / name).read_text(), name
