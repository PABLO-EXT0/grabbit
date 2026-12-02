"""scripts/install_host.sh, run only against a temporary HOME."""

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from scripts.build_extension import CHROME_ID
from tests.test_host import frame, unframe

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="bash scripts")

ROOT = Path(__file__).parent.parent
SCRIPT = ROOT / "scripts" / "install_host.sh"
BROWSERS = [
    ".config/google-chrome/NativeMessagingHosts",
    ".config/chromium/NativeMessagingHosts",
    ".config/BraveSoftware/Brave-Browser/NativeMessagingHosts",
]
FIREFOX = ".mozilla/native-messaging-hosts"


def install(home, *args):
    env = {"HOME": str(home), "PATH": os.environ["PATH"]}  # no XDG_*: they could leave HOME
    return subprocess.run([SCRIPT, *args], env=env, capture_output=True, text=True, timeout=60)


def manifest(home, folder):
    return json.loads((home / folder / "com.grabbit.host.json").read_text())


def test_writes_a_manifest_for_every_browser(tmp_path):
    home = tmp_path / "it's a home"
    ids = ["a" * 32, "p" * 32]
    result = install(home, *ids)
    assert result.returncode == 0, result.stderr
    wrapper = home / ".local/share/grabbit/grabbit-host"
    assert os.access(wrapper, os.X_OK)
    for folder in BROWSERS:
        data = manifest(home, folder)
        assert data["name"] == "com.grabbit.host" and data["type"] == "stdio"
        assert data["path"] == str(wrapper)
        assert data["allowed_origins"] == [f"chrome-extension://{i}/" for i in ids]
        assert "allowed_extensions" not in data
    data = manifest(home, FIREFOX)
    assert data["allowed_extensions"] == ["grabbit-6e104b886eaf@grabbit.local"]
    assert "allowed_origins" not in data


@pytest.mark.parametrize(
    ("caller", "ok"),
    [
        (["chrome-extension://" + "a" * 32 + "/"], True),
        (["/x/com.grabbit.host.json", "grabbit-6e104b886eaf@grabbit.local"], True),
        (["chrome-extension://" + "b" * 32 + "/"], False),
    ],
)
def test_installed_host_serves_only_allowed_extensions(tmp_path, caller, ok):
    assert install(tmp_path, "a" * 32).returncode == 0
    wrapper = manifest(tmp_path, FIREFOX)["path"]
    result = subprocess.run(
        [wrapper, *caller], input=frame({"type": "ping"}), capture_output=True, timeout=30
    )
    assert result.returncode == 0, result.stderr
    assert unframe(result.stdout)[0]["ok"] is ok


def test_without_an_id_allows_the_unpacked_and_the_built_extension(tmp_path):
    assert install(tmp_path).returncode == 0
    origin, built = manifest(tmp_path, BROWSERS[0])["allowed_origins"]
    assert built == f"chrome-extension://{CHROME_ID}/"
    # Chrome: SHA-256 of the folder path, first 32 hex digits written as a-p
    digest = hashlib.sha256(str((ROOT / "extension").resolve()).encode()).hexdigest()[:32]
    expected = digest.translate(str.maketrans("0123456789abcdef", "abcdefghijklmnop"))
    assert origin == f"chrome-extension://{expected}/"


@pytest.mark.parametrize("bad", ["short", "q" * 32, "a" * 32 + '","x', "--help-me"])
def test_bad_extension_id_writes_nothing(tmp_path, bad):
    result = install(tmp_path, bad)
    assert result.returncode != 0 and "extension ID" in result.stderr
    assert list(tmp_path.iterdir()) == []


def test_a_packaged_app_serves_as_the_host_itself(tmp_path):
    app = tmp_path / "an app" / "grabbit"
    app.parent.mkdir()
    app.write_text('#!/bin/sh\necho "$@"\necho "$GRABBIT_ALLOWED_ORIGINS"\n')
    app.chmod(0o755)
    home = tmp_path / "home"
    result = install(home, "--app", str(app), "a" * 32)
    assert result.returncode == 0, result.stderr
    wrapper = manifest(home, FIREFOX)["path"]
    out = subprocess.run(
        [wrapper, "caller"], capture_output=True, text=True, check=True, timeout=30
    ).stdout.splitlines()
    assert out == [
        "--native-host caller",
        f"chrome-extension://{'a' * 32}/ grabbit-6e104b886eaf@grabbit.local",
    ]


def test_a_missing_packaged_app_writes_nothing(tmp_path):
    result = install(tmp_path, "--app", str(tmp_path / "nope"))
    assert result.returncode != 0 and "nope" in result.stderr
    assert list(tmp_path.iterdir()) == []
