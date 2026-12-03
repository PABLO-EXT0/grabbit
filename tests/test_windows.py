"""Windows-only behaviour, exercised on any OS by switching the flag."""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from grabbit.core import osutil, update
from grabbit.core.probe import safe_name
from grabbit.host import host
from scripts import build_extension


@pytest.fixture
def windows(monkeypatch, tmp_path):
    monkeypatch.setattr(osutil, "WINDOWS", True)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    for number, name in enumerate(
        ("CREATE_NEW_PROCESS_GROUP", "CREATE_NO_WINDOW", "CREATE_BREAKAWAY_FROM_JOB")
    ):
        monkeypatch.setattr(subprocess, name, 1 << number, raising=False)
    return tmp_path / "local" / "Grabbit"


def test_data_lives_under_local_app_data(windows, monkeypatch):
    monkeypatch.delenv("GRABBIT_HOME", raising=False)
    assert osutil.data_dir() == windows / "data"


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ('a: "b"? <c>|*.mp4', "a_ _b__ _c___.mp4"),
        ("CON", "_CON"),
        ("nul.tar.gz", "_nul.tar.gz"),
        ("Com1 .txt", "_Com1 .txt"),
        ("console.log", "console.log"),
        ("trailing. . ", "trailing"),
        ("x" * 199 + ".  " + "y" * 40, "x" * 199),
    ],
)
def test_names_windows_would_refuse(windows, name, expected):
    assert safe_name(name) == expected


def test_names_are_left_alone_elsewhere(monkeypatch):
    monkeypatch.setattr(osutil, "WINDOWS", False)
    assert safe_name("a:b?.mp4") == "a:b?.mp4"


def test_writes_at_offsets_without_pwrite(windows, tmp_path):
    path = tmp_path / "f"
    fd = os.open(path, os.O_CREAT | os.O_WRONLY | osutil.BINARY)
    try:
        osutil.pwrite_all(fd, b"\nworld", 5)
        osutil.pwrite_all(fd, b"hello", 0)
    finally:
        os.close(fd)
    assert path.read_bytes() == b"hello\nworld"


def test_replace_waits_for_a_scanner(windows, monkeypatch, tmp_path):
    real, failures = os.replace, [PermissionError(), PermissionError()]

    def busy(source, target):
        if failures:
            raise failures.pop()
        real(source, target)

    monkeypatch.setattr(os, "replace", busy)
    (tmp_path / "a").write_text("x")
    osutil.replace(tmp_path / "a", tmp_path / "b")
    assert (tmp_path / "b").read_text() == "x"


def test_tools_are_found_in_the_tools_folder(windows, monkeypatch):
    monkeypatch.setattr(osutil.shutil, "which", lambda name: None)
    assert osutil.find_tool("ffmpeg") is None
    (windows / "tools").mkdir(parents=True)
    (windows / "tools" / "ffmpeg.exe").write_bytes(b"")
    assert osutil.find_tool("ffmpeg") == str(windows / "tools" / "ffmpeg.exe")


def test_detaching_leaves_the_browsers_job_when_it_may(windows, monkeypatch):
    flags = []

    def popen(command, creationflags, **options):
        flags.append(creationflags)
        if creationflags & subprocess.CREATE_BREAKAWAY_FROM_JOB:
            raise PermissionError

    monkeypatch.setattr(subprocess, "Popen", popen)
    osutil.start_detached(["x"])
    assert flags == [7, 3]


def test_packaged_host_starts_the_app_beside_it(monkeypatch, tmp_path):
    started = []
    monkeypatch.setattr(host, "WINDOWS", True)
    monkeypatch.setattr(host, "start_detached", started.append)
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(tmp_path / "grabbit-host.exe"))
    host.start_app()
    assert started == [[str(tmp_path / "Grabbit.exe"), "--background"]]


def test_packaged_host_reads_who_is_allowed_from_beside_it(monkeypatch, tmp_path):
    monkeypatch.delenv("GRABBIT_ALLOWED_ORIGINS", raising=False)
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(tmp_path / "grabbit-host.exe"))
    assert host.allowed_origins() is None
    (tmp_path / "allowed-origins.txt").write_bytes(b"\xef\xbb\xbfone two\r\n")
    assert host.allowed_origins().split() == ["one", "two"]


def test_the_installer_agrees_with_the_rest():
    """It cannot run here: at least its names must be the ones used everywhere else."""
    script = (build_extension.ROOT / "scripts" / "install_windows.ps1").read_bytes()
    text = script.decode("ascii")  # Windows PowerShell reads a file without a BOM as ANSI
    manifest = json.loads((build_extension.SOURCE / "manifest.json").read_text(encoding="utf-8"))
    assert f'$ChromeId = "{build_extension.CHROME_ID}"' in text
    assert f'$FirefoxId = "{manifest["browser_specific_settings"]["gecko"]["id"]}"' in text
    assert '$HostName = "com.grabbit.host"' in text
    for browser in ("Mozilla", r"Google\Chrome", "Chromium", r"Microsoft\Edge", "Brave-Browser"):
        assert browser in text, browser


@pytest.mark.skipif(not osutil.WINDOWS, reason="Windows PowerShell")
@pytest.mark.parametrize(
    ("ids", "stops_at"),
    [
        ("", "Missing "),
        (f"{'a' * 32} {'b' * 32}", "Missing "),
        (f"{'a' * 32} nope", "Not a Chrome extension ID"),
    ],
)
def test_the_install_script_takes_the_ids_as_the_update_helper_hands_them_over(
    tmp_path, ids, stops_at
):
    # alone in a folder the script has no build: it stops there, past the IDs, touching nothing
    source = Path(__file__).parent.parent / "scripts" / "install_windows.ps1"
    script = shutil.copy(source, tmp_path)
    call = f'& "{script}" -ExtensionId "$env:GRABBIT_UPDATE_IDS"'
    done = subprocess.run(
        ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", call],
        env=update.child_env(GRABBIT_UPDATE_IDS=ids),
        capture_output=True,
        text=True,
    )
    assert done.returncode and stops_at in done.stderr, done.stderr
