"""Updating the installed program from a GitHub release.

Only the latest release's version and files are asked for. A download is installed after the
release's SHA256SUMS proves to be signed with Grabbit's release key and lists it, it unpacks
inside its own folder and answers `--version`; then a helper script waits for Grabbit to quit
and runs the release's own install script.
"""

import asyncio
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import zipfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

import httpx

from . import signature
from .osutil import WINDOWS, data_dir, quiet, start_detached, update_marker, windows_root

REPOSITORY = "PABLO-EXT0/grabbit"
LATEST = f"https://api.github.com/repos/{REPOSITORY}/releases/latest"
RELEASES_PAGE = f"https://github.com/{REPOSITORY}/releases/latest"
ASSET = "Grabbit-windows-x64.zip" if WINDOWS else "grabbit-linux-x64.tar.gz"
SUMS = "SHA256SUMS"
SIGNATURE = "SHA256SUMS.sig"
MAX_SIZE = 1 << 30  # far above any release
# What a release must hold before the installed program is touched.
NEEDED = (
    ("install_windows.ps1", "app/Grabbit.exe", "app/grabbit-host.exe", "chrome-extension")
    if WINDOWS
    else ("scripts/install.sh", "scripts/install_host.sh", "dist/grabbit/grabbit")
) + ("extension/manifest.json",)
NEW_PROGRAM = "app/Grabbit.exe" if WINDOWS else "dist/grabbit/grabbit"


class UpdateError(Exception):
    """Why there is no update; the installed program is as it was."""


@dataclass
class Release:
    version: str
    assets: dict[str, str]  # file name -> URL


def newer(candidate: str, current: str) -> bool:
    """Only a plain, higher version counts: never a downgrade, never a pre-release."""

    def parts(version: str) -> tuple[int, ...] | None:
        match = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)", version)
        return match and tuple(map(int, match.groups()))

    return bool(parts(candidate) and parts(current) and parts(candidate) > parts(current))


async def _https_only(request: httpx.Request) -> None:
    if request.url.scheme != "https":
        raise UpdateError(f"Refusing an update over {request.url.scheme}: only HTTPS is trusted.")


def client(**options) -> httpx.AsyncClient:
    """Every request, redirected ones too, must be HTTPS and says nothing about the user."""
    return httpx.AsyncClient(
        follow_redirects=True,
        timeout=30,
        headers={"User-Agent": "Grabbit"},
        event_hooks={"request": [_https_only]},
        **options,
    )


async def check(http: httpx.AsyncClient, current: str, url: str = LATEST) -> Release | None:
    """The latest release if it is newer than `current`, else None."""
    try:
        response = await http.get(url)
        if response.status_code == 404:  # nothing released yet
            return None
        response.raise_for_status()
        latest = response.json()
        tag = str(latest["tag_name"])
        assets = {str(a["name"]): str(a["browser_download_url"]) for a in latest["assets"]}
    except (httpx.HTTPError, ValueError, KeyError, TypeError) as error:
        raise UpdateError(f"Could not check for updates: {error}") from error
    return Release(tag.removeprefix("v"), assets) if newer(tag, current) else None


async def fetch(
    http: httpx.AsyncClient,
    release: Release,
    work: Path,
    report: Callable[[int, int], None] = lambda done, total: None,
) -> Path:
    """Download this platform's archive into `work`; it is kept only if it matches a
    SHA256SUMS that carries the release key's signature."""
    if missing := [name for name in (SUMS, SIGNATURE, ASSET) if name not in release.assets]:
        raise UpdateError(f"Release {release.version} has no {' or '.join(missing)}.")
    target = work / ASSET
    try:
        response = await http.get(release.assets[SUMS])
        response.raise_for_status()
        signed = await http.get(release.assets[SIGNATURE])
        signed.raise_for_status()
        if not signature.verify(response.content, signed.content):
            raise UpdateError(f"{SUMS} is not signed with Grabbit's release key: not installing.")
        sums = dict(re.findall(r"(?m)^([0-9a-fA-F]{64}) [ *](.+?)\r?$", response.text))
        wanted = next((digest for digest, name in sums.items() if name == ASSET), None)
        if wanted is None:
            raise UpdateError(f"{SUMS} does not list {ASSET}.")
        digest, done = hashlib.sha256(), 0
        async with http.stream("GET", release.assets[ASSET]) as response:
            response.raise_for_status()
            total = int(response.headers.get("Content-Length") or 0)
            with open(target, "wb") as file:  # noqa: ASYNC230 (short local writes)
                async for chunk in response.aiter_bytes():
                    done += len(chunk)
                    if done > MAX_SIZE:
                        raise UpdateError(f"{ASSET} is implausibly large.")
                    digest.update(chunk)
                    file.write(chunk)
                    report(done, total)
        if digest.hexdigest() != wanted.lower():
            raise UpdateError(f"{ASSET} does not match {SUMS}: it is damaged or not the original.")
    except (httpx.HTTPError, OSError, ValueError) as error:
        target.unlink(missing_ok=True)
        raise UpdateError(f"The download failed: {error}") from error
    except BaseException:
        target.unlink(missing_ok=True)
        raise
    return target


def unpack(archive: Path, folder: Path) -> Path:
    """Extract into `folder`, which nothing may leave. Returns the release's top folder."""
    try:
        if archive.name.endswith(".zip"):
            with zipfile.ZipFile(archive) as zipped:
                for name in zipped.namelist():
                    path = PurePosixPath(name.replace("\\", "/"))
                    if path.is_absolute() or ".." in path.parts or ":" in name:
                        raise UpdateError(f"The archive has an unsafe path: {name}")
                zipped.extractall(folder)
        else:
            with tarfile.open(archive) as tar:
                # the data filter would only strip the slash of an absolute name
                if unsafe := [n for n in tar.getnames() if n.startswith("/")]:
                    raise UpdateError(f"The archive has an unsafe path: {unsafe[0]}")
                tar.extractall(folder, filter="data")
        entries = list(folder.iterdir())
    except (OSError, tarfile.TarError, zipfile.BadZipFile, EOFError) as error:
        raise UpdateError(f"Could not unpack the update: {error}") from error
    return entries[0] if len(entries) == 1 and entries[0].is_dir() else folder


def child_env(**extra: str) -> dict[str, str]:
    """The environment for starting another build of Grabbit from this one."""
    env = os.environ | {"PYINSTALLER_RESET_ENVIRONMENT": "1"} | extra
    if WINDOWS:  # PowerShell 7's module path breaks Windows PowerShell
        env.pop("PSModulePath", None)
    return env


def prepare(root: Path, version: str) -> None:
    """Refuse an unpacked release that could not replace the installed one."""
    if missing := [name for name in NEEDED if not (root / name).exists()]:
        raise UpdateError(f"The update is missing {', '.join(missing)}.")
    try:
        manifest = json.loads((root / "extension" / "manifest.json").read_text("utf-8"))
        if manifest["version"] != version:
            raise UpdateError(f"The update holds {manifest['version']}, not {version}.")
        subprocess.run(
            [str(root / NEW_PROGRAM), "--version"],
            check=True,
            timeout=60,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            env=child_env(),
            **quiet(),
        )
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
        raise UpdateError(f"The new version does not run here: {error}") from error


def install_target() -> Path:
    """Where the install script puts the program."""
    if WINDOWS:
        return windows_root() / "app" / "Grabbit.exe"
    share = os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share"
    return Path(share) / "grabbit" / "app" / "grabbit"


def installed() -> Path | None:
    """The installed program, if that is what is running; a checkout cannot update itself."""
    target = install_target()
    if getattr(sys, "frozen", False) and Path(sys.executable).resolve() == target.resolve():
        return target
    return None


def allowed_ids() -> list[str]:
    """The Chrome extension IDs the last install allowed, the user's own among them."""
    program = install_target()
    file = (
        program.with_name("allowed-origins.txt") if WINDOWS else program.parents[1] / "grabbit-host"
    )
    try:
        text = file.read_text("utf-8-sig")
    except (OSError, ValueError):
        return []
    return list(dict.fromkeys(re.findall(r"chrome-extension://([a-p]{32})/", text)))


def new_work_folder() -> Path:
    """An empty folder for one update, not /tmp: that may be small or forbid running programs."""
    data_dir().mkdir(parents=True, exist_ok=True)
    for old in data_dir().glob("update-*"):
        if old.is_dir():
            shutil.rmtree(old, ignore_errors=True)
    return Path(tempfile.mkdtemp(prefix="update-", dir=data_dir()))


async def download(
    release: Release,
    report: Callable[[int, int], None] = lambda done, total: None,
    *,
    connect: Callable[[], httpx.AsyncClient] = client,
) -> tuple[Path, Path]:
    """Fetch, verify and unpack a release. Returns (work folder, release folder)."""
    work = new_work_folder()
    try:
        async with connect() as http:
            archive = await fetch(http, release, work, report)
        root = await asyncio.to_thread(unpack, archive, work / "files")
        await asyncio.to_thread(prepare, root, release.version)
    except BaseException:
        shutil.rmtree(work, ignore_errors=True)
        raise
    return work, root


def _failure_file() -> Path:
    return data_dir() / "update-failed"


def take_failure() -> str | None:
    """What the helper of the last update complained about, once."""
    try:
        text = _failure_file().read_text("utf-8-sig").strip()
        _failure_file().unlink()
    except (OSError, ValueError):
        return None
    return text


_LINUX_HELPER = """#!/usr/bin/env bash
exec >>"$GRABBIT_UPDATE_LOG" 2>&1
for ((i = 0; i < 600; i++)); do
  kill -0 "$GRABBIT_UPDATE_PID" 2>/dev/null || break
  sleep 0.1
done
problem=
if kill -0 "$GRABBIT_UPDATE_PID" 2>/dev/null; then
  problem="Grabbit did not quit."
elif ! bash "$GRABBIT_UPDATE_ROOT/scripts/install.sh" $GRABBIT_UPDATE_IDS; then
  problem="The install script failed."
fi
[[ -z $problem ]] || echo "$problem See $GRABBIT_UPDATE_LOG." >"$GRABBIT_UPDATE_FAILED"
program=$GRABBIT_UPDATE_PROGRAM
rm -rf -- "$GRABBIT_UPDATE_WORK"
rm -f -- "$GRABBIT_UPDATE_MARKER" # last: once it is gone, the update is over
exec "$program"
"""

_WINDOWS_HELPER = r"""$ErrorActionPreference = "Stop"
Start-Transcript -LiteralPath $env:GRABBIT_UPDATE_LOG -Append | Out-Null
$app = Split-Path -Parent $env:GRABBIT_UPDATE_PROGRAM
try {
    Wait-Process -Id $env:GRABBIT_UPDATE_PID -Timeout 60 -ErrorAction SilentlyContinue
    if (Get-Process -Id $env:GRABBIT_UPDATE_PID -ErrorAction SilentlyContinue) {
        throw "Grabbit did not quit."
    }
    # a browser may start the native host at any moment, and it holds the folder
    for ($attempt = 1; ; $attempt++) {
        Get-Process grabbit-host -ErrorAction SilentlyContinue |
            Where-Object { $_.Path -like "$([WildcardPattern]::Escape($app))\*" } |
            Stop-Process -Force -ErrorAction SilentlyContinue
        try {
            & "$env:GRABBIT_UPDATE_ROOT\install_windows.ps1" -ExtensionId "$env:GRABBIT_UPDATE_IDS"
            break
        } catch {
            if ($attempt -ge 5) { throw }
            Start-Sleep -Seconds 2
        }
    }
} catch {
    [IO.File]::WriteAllText($env:GRABBIT_UPDATE_FAILED, "$_ See $env:GRABBIT_UPDATE_LOG.")
}
Stop-Transcript | Out-Null
Remove-Item -LiteralPath $env:GRABBIT_UPDATE_WORK -Recurse -Force -ErrorAction SilentlyContinue
# last: once it is gone, the update is over
Remove-Item -LiteralPath $env:GRABBIT_UPDATE_MARKER -Force -ErrorAction SilentlyContinue
Start-Process -FilePath $env:GRABBIT_UPDATE_PROGRAM
"""


def apply(root: Path, work: Path, program: Path, pid: int) -> None:
    """Start the helper that installs `root` once process `pid` is gone, then starts `program`."""
    try:
        if WINDOWS:
            script = work / "helper.ps1"
            script.write_text(_WINDOWS_HELPER, "ascii")
            command = ["powershell.exe", "-NoProfile", "-NonInteractive"]
            command += ["-ExecutionPolicy", "Bypass", "-File", str(script)]
        else:
            script = work / "helper.sh"
            script.write_text(_LINUX_HELPER, "utf-8")
            command = ["bash", str(script)]
        log = data_dir() / "logs" / "update.log"
        log.parent.mkdir(parents=True, exist_ok=True)
        env = child_env(
            GRABBIT_UPDATE_PID=str(pid),
            GRABBIT_UPDATE_ROOT=str(root),
            GRABBIT_UPDATE_WORK=str(work),
            GRABBIT_UPDATE_PROGRAM=str(program),
            GRABBIT_UPDATE_IDS=" ".join(allowed_ids()),
            GRABBIT_UPDATE_LOG=str(log),
            GRABBIT_UPDATE_FAILED=str(_failure_file()),
            GRABBIT_UPDATE_MARKER=str(update_marker()),
        )
        update_marker().write_text("")
        # not inside the program's folder, which Windows could then not replace
        start_detached(command, env=env, cwd=data_dir())
    except OSError as error:
        update_marker().unlink(missing_ok=True)
        raise UpdateError(f"Could not start the update: {error}") from error
