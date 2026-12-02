"""After scripts/install_windows.ps1, on Windows (CI): every browser finds a host that answers.

uv run python -m tests.windows_install
"""

import json
import os
import winreg
from pathlib import Path

from scripts.build_extension import CHROME_ID
from tests.e2e import send

BROWSERS = [
    "Mozilla",
    r"Google\Chrome",
    "Chromium",
    r"Microsoft\Edge",
    r"BraveSoftware\Brave-Browser",
]


def main() -> None:
    installed = Path(os.environ["LOCALAPPDATA"]) / "Grabbit"
    for browser in BROWSERS:
        key = rf"Software\{browser}\NativeMessagingHosts\com.grabbit.host"
        path = Path(winreg.QueryValue(winreg.HKEY_CURRENT_USER, key))
        manifest = json.loads(path.read_text(encoding="utf-8"))  # a BOM would fail here
        program = manifest["path"]
        if browser == "Mozilla":
            [addon] = manifest["allowed_extensions"]
            caller = [str(path), addon]
        else:
            assert f"chrome-extension://{CHROME_ID}/" in manifest["allowed_origins"], manifest
            caller = [f"chrome-extension://{CHROME_ID}/"]
        assert send([program, *caller], {"type": "ping"}) == {"ok": True}, browser
        print(f"ok  {browser}: {program}")
    stranger = send([program, "chrome-extension://" + "a" * 32 + "/"], {"type": "ping"})
    assert stranger["ok"] is False, stranger
    shortcut = Path(os.environ["APPDATA"]) / "Microsoft/Windows/Start Menu/Programs/Grabbit.lnk"
    assert shortcut.is_file()
    assert (installed / "chrome-extension" / "manifest.json").is_file()
    assert (installed / "extension" / "manifest.json").is_file()
    print("windows install: all passed")


if __name__ == "__main__":
    main()
