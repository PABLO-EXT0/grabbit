"""Update an install that claims to be old to a real release archive, from a local server.

uv run python -m tests.update_e2e dist/grabbit-linux-x64.tar.gz    # Windows: the zip, CI only

Everything after the click is real: the check, the checksum, unpacking, the new program's
`--version`, the helper, the release's install script and the restart. Only GitHub is local.
"""

# ruff: noqa: ASYNC220, ASYNC240 - a script: nothing else runs on the loop

import asyncio
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

from grabbit import __version__
from grabbit.core import osutil, signature, update
from tests import signing
from tests.conftest import FileServer
from tests.e2e import isolate, listening, send, wait
from tests.test_update import plain

OLD = "0.0.1"
OWN_ID = "a" * 32  # an extension ID the user allowed, which an update must keep


def install(root: Path) -> None:
    if osutil.WINDOWS:
        command = ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass"]
        command += ["-File", str(root / "install_windows.ps1"), "-ExtensionId", OWN_ID]
    else:
        command = ["bash", str(root / "scripts" / "install.sh"), OWN_ID]
    subprocess.run(command, check=True, env=update.child_env(), timeout=300)


def stop(program: Path) -> None:
    if osutil.WINDOWS:
        subprocess.run(["taskkill", "/F", "/IM", program.name], check=False)
    else:
        subprocess.run(["pkill", "-f", str(program)], check=False)


async def run(home: Path, archive: Path) -> None:
    server = FileServer({update.ASSET: archive.read_bytes()})
    threading.Thread(target=server.serve_forever, daemon=True).start()
    digest = hashlib.sha256(server.files[update.ASSET]).hexdigest()
    server.files["SHA256SUMS"] = f"{digest}  {update.ASSET}\n".encode()
    server.files["SHA256SUMS.sig"] = signing.sign(server.files["SHA256SUMS"])
    signature.PUBLIC_KEY = signing.public_key()  # this run only: the check itself stays real
    names = (update.ASSET, "SHA256SUMS", "SHA256SUMS.sig")
    assets = [{"name": n, "browser_download_url": server.url(n)} for n in names]
    latest = {"tag_name": f"v{__version__}", "assets": assets}
    server.files["latest"] = json.dumps(latest).encode()

    profile = os.environ.get("USERPROFILE")
    isolate(home)
    if osutil.WINDOWS:  # the install script finds the Start menu through it
        os.environ["USERPROFILE"] = profile
    os.environ["LOCALAPPDATA"] = str(home / "local")  # Windows: where it installs
    first = home / "first"
    first.mkdir()
    install(update.unpack(archive, first / "files"))
    program = update.install_target()
    # make the install look old: an old extension, and a file the new program does not have
    extension = program.parents[1] / "extension" / "manifest.json"  # beside the program's folder
    manifest = json.loads(extension.read_text("utf-8"))
    extension.write_text(json.dumps(manifest | {"version": OLD}), "utf-8")
    leftover = program.with_name("old-version")
    leftover.write_text(OLD)

    async with plain() as client:
        release = await update.check(client, OLD, server.url("latest"))
    assert release and release.version == __version__, release
    work, root = await update.download(release, connect=plain)
    print(f"ok  downloaded and verified {release.version}")
    old_app = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(3)"])
    update.apply(root, work, program, old_app.pid)
    assert osutil.updating() and leftover.exists(), "it did not wait for the old app to quit"
    old_app.wait()
    log = home / "data" / "logs" / "update.log"
    try:
        wait(lambda: not osutil.updating(), "the helper", Nothing, 240)
        assert (failure := update.take_failure()) is None, failure
        assert not leftover.exists() and not work.exists()
        wait(listening, "the new version to start", Nothing, 90)
        # ask as a browser does: what it would start, naming the user's own extension
        host = (
            program.with_name("grabbit-host.exe")
            if osutil.WINDOWS
            else program.parents[1] / "grabbit-host"
        )
        reply = send([str(host), f"chrome-extension://{OWN_ID}/"], {"type": "version"})
        assert reply == {"ok": True, "extension": __version__}, reply
        assert OWN_ID in update.allowed_ids(), update.allowed_ids()
        if osutil.WINDOWS:
            origins = program.with_name("allowed-origins.txt").read_text("utf-8").split()
            assert len(origins) == len(set(origins)), origins
        print(f"ok  installed over {OLD}, restarted, extension {__version__}, own ID kept")
    except BaseException:
        if log.is_file():
            print(log.read_text("utf-8", errors="replace")[-4000:], file=sys.stderr)
        raise
    finally:
        stop(program)
        server.shutdown()


class Nothing:  # `wait` gives up when the process it watches dies; the new app is not our child
    @staticmethod
    def poll():
        return None


def main() -> None:
    if osutil.WINDOWS and not os.environ.get("CI"):
        sys.exit("On Windows this registers a throwaway install in HKCU: only for CI.")
    archive = Path(sys.argv[1]).resolve()
    with tempfile.TemporaryDirectory(prefix="grabbit-update-", ignore_cleanup_errors=True) as home:
        asyncio.run(run(Path(home), archive))
    print("update end to end: all passed")


if __name__ == "__main__":
    main()
