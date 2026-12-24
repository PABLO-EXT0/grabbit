"""Grabbit-Setup.exe on Windows (CI): installs, refuses while Grabbit runs, uninstalls.

uv run python -m tests.windows_setup install dist/Grabbit-Setup.exe
uv run python -m tests.windows_setup uninstall
"""

import os
import subprocess
import sys
import time
import winreg
from pathlib import Path

from grabbit import __version__
from grabbit.core.update import child_env, install_target
from tests import windows_install

LISTED = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\Grabbit"
HOST = r"Software\Google\Chrome\NativeMessagingHosts\com.grabbit.host"
ROOT = install_target().parents[1]


def listed(name: str) -> str:
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, LISTED) as key:
        return winreg.QueryValueEx(key, name)[0]


def exists(path: str) -> bool:
    try:
        winreg.OpenKey(winreg.HKEY_CURRENT_USER, path).Close()
    except FileNotFoundError:
        return False
    return True


def run(program: Path) -> int:
    # not child_env: a user starts it from the browser or the Explorer
    return subprocess.run([program, "/S"], timeout=600).returncode


def install(setup: Path) -> None:
    assert run(setup) == 0, "the setup failed"
    windows_install.main()
    assert listed("DisplayVersion") == __version__

    app = subprocess.Popen([install_target(), "--background"], env=child_env())
    try:
        time.sleep(5)
        assert app.poll() is None, "the app did not stay open"
        assert run(setup) == 3, "installed over a running Grabbit"
        assert app.poll() is None, "the setup closed Grabbit"
    finally:
        app.kill()
        app.wait()

    # an update goes through the install script alone, and must keep the listed version right
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, LISTED, 0, winreg.KEY_SET_VALUE) as key:
        winreg.SetValueEx(key, "DisplayVersion", 0, winreg.REG_SZ, "0.0.1")
    command = ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File"]
    subprocess.run([*command, "dist/package/install_windows.ps1"], check=True, env=child_env())
    assert listed("DisplayVersion") == __version__
    print("windows setup: installed")


def uninstall() -> None:
    kept = ROOT / "data" / "kept.txt"
    kept.parent.mkdir(exist_ok=True)
    kept.write_text("the user's")
    assert run(ROOT / "uninstall.exe") == 0
    deadline = time.monotonic() + 60  # it carries on from a copy of itself
    while (ROOT / "uninstall.exe").exists():
        assert time.monotonic() < deadline, "the uninstaller did not finish"
        time.sleep(0.5)
    left = [str(p) for p in ROOT.rglob("*") if p.relative_to(ROOT).parts[0] != "data"]
    assert not left, left[:20]
    assert kept.exists()
    assert not exists(LISTED) and not exists(HOST)
    shortcut = Path(os.environ["APPDATA"]) / "Microsoft/Windows/Start Menu/Programs/Grabbit.lnk"
    assert not shortcut.exists()
    print("windows setup: uninstalled, data kept")


if __name__ == "__main__":
    if not os.environ.get("CI"):
        sys.exit("This installs and removes the real Grabbit of this computer: only for CI.")
    if sys.argv[1] == "install":
        install(Path(sys.argv[2]).resolve())
    else:
        uninstall()
