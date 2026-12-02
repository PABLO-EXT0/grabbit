"""scripts/install.sh, run with a stand-in for the packaged build, into a temporary HOME."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="bash scripts")

ROOT = Path(__file__).parent.parent
SCRIPT = ROOT / "scripts" / "install.sh"


def install(home, build):
    env = {"HOME": str(home), "PATH": os.environ["PATH"]}
    return subprocess.run([SCRIPT, build], env=env, capture_output=True, text=True, timeout=60)


def fake_build(folder, version):
    folder.mkdir(parents=True)
    program = folder / "grabbit"
    program.write_text(f"#!/bin/sh\necho {version}\n")
    program.chmod(0o755)
    return folder


def test_installs_and_upgrades_without_touching_downloads_data(tmp_path):
    home = tmp_path / 'my "home" %f'
    data = home / ".local/share/grabbit"
    data.mkdir(parents=True)
    (data / "grabbit.db").write_text("jobs")
    for version in ("one", "two"):
        result = install(home, fake_build(tmp_path / version, version))
        assert result.returncode == 0, result.stderr
    command = home / ".local/bin/grabbit"
    assert subprocess.run([command], capture_output=True, text=True).stdout == "two\n"
    assert (data / "grabbit.db").read_text() == "jobs"
    assert sorted(p.name for p in data.iterdir()) == [
        "app",
        "extension",
        "grabbit-host",
        "grabbit.db",
    ]
    assert (data / "extension" / "manifest.json").is_file()
    entry = (home / ".local/share/applications/grabbit.desktop").read_text()
    quoted = str(data / "app" / "grabbit").replace('"', r'\\"').replace("%", "%%")
    assert f'Exec="{quoted}"' in entry
    assert (home / ".local/share/icons/hicolor/256x256/apps/grabbit.png").is_file()
    host = home / ".mozilla/native-messaging-hosts/com.grabbit.host.json"
    assert json.loads(host.read_text())["path"] == str(data / "grabbit-host")


def test_a_missing_build_installs_nothing(tmp_path):
    result = install(tmp_path / "home", tmp_path / "nothing")
    assert result.returncode != 0 and "package.sh" in result.stderr
    assert not (tmp_path / "home").exists()
