"""One version for the app and the extension, and a release tag that matches it."""

import json
import tomllib
from importlib.metadata import version
from pathlib import Path

import grabbit
from scripts import check_version

ROOT = Path(__file__).parent.parent


def test_the_app_and_the_extension_share_a_version():
    manifest = json.loads((ROOT / "extension" / "manifest.json").read_text())
    assert manifest["version"] == grabbit.__version__ == version("grabbit")
    project = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]
    assert "version" not in project  # read from grabbit/__init__.py


def test_only_the_matching_tag_is_accepted():
    assert check_version.problem(f"v{grabbit.__version__}") is None
    for tag in (grabbit.__version__, "v0.0.1", f"v{grabbit.__version__}-rc1", ""):
        assert check_version.problem(tag), tag


def test_an_extension_left_behind_fails_the_check(monkeypatch):
    monkeypatch.setattr(check_version, "manifest_version", lambda: "0.0.1")
    assert "0.0.1" in check_version.problem(f"v{grabbit.__version__}")
