"""Prepare a signed .xpi for a release: grabbit-firefox.xpi and the updates.json Firefox reads.

    uv run python scripts/firefox_release.py SIGNED.xpi [--upload] [--out dist/firefox]
    python3 scripts/firefox_release.py --ci

--upload puts both on this version's GitHub release (needs `gh`, signed in). --ci is what the
`firefox` job of the release workflow runs: it submits this version to Mozilla unless that
already happened, waits a while for approval, and adds the signed add-on to the release.
Running it again after a timeout or a partial upload carries on from where it stopped.
"""

import argparse
import base64
import hashlib
import hmac
import json
import os
import secrets
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))  # the workflow runs this without installing the project

from grabbit import __version__  # noqa: E402

REPOSITORY = "PABLO-EXT0/grabbit"
NAME = "grabbit-firefox.xpi"  # what the README links
LISTING = "updates.json"
AMO = "https://addons.mozilla.org"
WAIT = 15 * 60  # seconds to wait for Mozilla; the job can be re-run for more


def build(xpi: Path, out: Path) -> tuple[Path, Path]:
    with zipfile.ZipFile(xpi) as packed:
        manifest = json.loads(packed.read("manifest.json"))
        signed = {"META-INF/mozilla.rsa", "META-INF/cose.sig"} & set(packed.namelist())
    if not signed:
        sys.exit(f"{xpi} is not signed by Mozilla: Firefox would refuse it.")
    if manifest["version"] != __version__:
        sys.exit(f"{xpi} is version {manifest['version']}, this checkout is {__version__}.")
    gecko = manifest["browser_specific_settings"]["gecko"]
    update = {
        "version": __version__,
        "update_link": f"https://github.com/{REPOSITORY}/releases/download/v{__version__}/{NAME}",
        "update_hash": "sha256:" + hashlib.sha256(xpi.read_bytes()).hexdigest(),
        "applications": {"gecko": {"strict_min_version": gecko["strict_min_version"]}},
    }
    out.mkdir(parents=True, exist_ok=True)
    made, listing = out / NAME, out / "updates.json"
    shutil.copyfile(xpi, made)
    listing.write_text(
        json.dumps({"addons": {gecko["id"]: {"updates": [update]}}}, indent=2) + "\n", "utf-8"
    )
    return made, listing


def listed(sums: str) -> set[str]:
    """The file names a SHA256SUMS lists (`hash  name` lines)."""
    return {
        line.split(None, 1)[1].strip().lstrip("*") for line in sums.splitlines() if line.strip()
    }


def state(info: dict | None) -> str:
    """Where Mozilla has got to with this version: missing, pending, approved or rejected."""
    if info is None:
        return "missing"
    status = (info.get("file") or {}).get("status")
    if status == "public":
        return "approved"
    if status == "disabled" or info.get("is_disabled"):
        return "rejected"
    return "pending"  # "unreviewed", or anything new: not for us to call a failure


def decide(assets: set[str], sums: str, lookup) -> str:
    """done, use-published (the .xpi is on the release already), or Mozilla's state."""
    if {NAME, LISTING} <= assets and {NAME, LISTING} <= listed(sums):
        return "done"
    if NAME in assets:
        return "use-published"
    return state(lookup())


def jwt(key: str, secret: str) -> str:
    def part(data: dict) -> str:
        return base64.urlsafe_b64encode(json.dumps(data).encode()).rstrip(b"=").decode()

    now = int(time.time())
    head = part({"alg": "HS256", "typ": "JWT"})
    body = part({"iss": key, "jti": secrets.token_hex(16), "iat": now, "exp": now + 60})
    sig = hmac.new(secret.encode(), f"{head}.{body}".encode(), hashlib.sha256).digest()
    return f"{head}.{body}.{base64.urlsafe_b64encode(sig).rstrip(b'=').decode()}"


def amo_get(url: str, key: str, secret: str):
    """GET from addons.mozilla.org as the add-on's owner; the token is never printed."""
    if not url.startswith(AMO + "/"):
        sys.exit(f"Refusing to ask {url.split('?')[0]} for anything.")
    request = urllib.request.Request(url, headers={"Authorization": "JWT " + jwt(key, secret)})
    return urllib.request.urlopen(request, timeout=60)


def amo_version(gecko_id: str, key: str, secret: str) -> dict | None:
    url = f"{AMO}/api/v5/addons/addon/{urllib.parse.quote(gecko_id)}/versions/v{__version__}/"
    try:
        with amo_get(url, key, secret) as response:
            return json.load(response)
    except urllib.error.HTTPError as error:
        if error.code == 404:  # never submitted (or the add-on is new)
            return None
        sys.exit(f"addons.mozilla.org answered {error.code} to the version lookup.")


def gh(*args: str, **kw) -> str:
    done = subprocess.run(["gh", *args, "--repo", REPOSITORY], check=True, text=True, **kw)
    return done.stdout or ""


def release_state(tag: str, work: Path) -> tuple[set[str], str]:
    names = gh(
        "release", "view", tag, "--json", "assets", "-q", ".assets[].name", capture_output=True
    )
    assets = set(names.split())
    sums = ""
    if "SHA256SUMS" in assets:
        gh("release", "download", tag, "-p", "SHA256SUMS", "-D", str(work), "--clobber")
        sums = (work / "SHA256SUMS").read_text("utf-8")
    return assets, sums


def submit(key: str, secret: str, work: Path) -> None:
    """Send the extension to Mozilla and come back at once: web-ext would only wait 15 minutes."""
    source = work / "extension"  # without what is not part of the extension
    shutil.copytree(
        ROOT / "extension", source, ignore=shutil.ignore_patterns("tests", "package.json")
    )
    command = [
        "npx",
        "--yes",
        "web-ext@10",
        "sign",
        "--channel",
        "unlisted",
        "--source-dir",
        str(source),
    ]
    command += ["--artifacts-dir", str(work / "signed"), "--approval-timeout", "0"]
    env = os.environ | {"WEB_EXT_API_KEY": key, "WEB_EXT_API_SECRET": secret}
    subprocess.run(command, check=True, env=env)


def ci() -> None:
    key, secret = os.environ.get("WEB_EXT_API_KEY", ""), os.environ.get("WEB_EXT_API_SECRET", "")
    if not key or not secret:
        print(
            "::notice::No AMO keys: sign by hand and run scripts/firefox_release.py (see README)."
        )
        return
    tag = f"v{__version__}"
    gecko = json.loads((ROOT / "extension" / "manifest.json").read_text("utf-8"))
    gecko_id = gecko["browser_specific_settings"]["gecko"]["id"]
    work = Path(tempfile.mkdtemp())
    assets, sums = release_state(tag, work)
    seen = {}

    def lookup():
        seen["info"] = amo_version(gecko_id, key, secret)
        return seen["info"]

    action = decide(assets, sums, lookup)
    if action == "done":
        print(f"{tag} already has the Firefox add-on and lists it in SHA256SUMS.")
        return
    if action == "missing":
        print(f"{tag} was not submitted to Mozilla yet: submitting.")
        submit(key, secret, work)
    deadline = time.monotonic() + WAIT
    while action in ("pending", "missing") and time.monotonic() < deadline:
        print("Mozilla has not approved it yet; asking again in 20 seconds.")
        time.sleep(20)
        action = state(lookup())
    if action == "rejected":
        sys.exit(f"::error::Mozilla rejected or disabled {tag}. Fix it and release a new version.")
    if action in ("pending", "missing"):
        sys.exit(f"::error::Mozilla has not approved {tag} yet. Use 'Re-run failed jobs' later.")
    xpi = work / "signed.xpi"
    if action == "use-published":
        gh("release", "download", tag, "-p", NAME, "-O", str(xpi))
    else:
        with amo_get(seen["info"]["file"]["url"], key, secret) as response:
            xpi.write_bytes(response.read())
    made = build(xpi, work / "firefox")
    # Only what is missing, and never over a published file; SHA256SUMS only ever gains lines.
    gh("release", "upload", tag, *[str(f) for f in made if f.name not in assets])
    lines = [f"{hashlib.sha256(f.read_bytes()).hexdigest()}  {f.name}" for f in made]
    added = [line for line in lines if line.split("  ", 1)[1] not in listed(sums)]
    if added:
        text = sums + ("" if sums.endswith("\n") or not sums else "\n") + "\n".join(added) + "\n"
        (work / "SHA256SUMS").write_text(text, "utf-8")
        gh("release", "upload", tag, str(work / "SHA256SUMS"), "--clobber")
    print(f"Added the Firefox add-on to {tag}.")


def main(argv: list[str]) -> None:
    parser = argparse.ArgumentParser(description=__doc__.partition("\n")[0])
    parser.add_argument("xpi", type=Path, nargs="?")
    parser.add_argument("--ci", action="store_true")
    parser.add_argument("--out", type=Path, default=ROOT / "dist" / "firefox")
    parser.add_argument("--upload", action="store_true")
    args = parser.parse_args(argv)
    if args.ci:
        return ci()
    if not args.xpi:
        parser.error("give the signed .xpi, or --ci")
    files = [str(file) for file in build(args.xpi, args.out)]
    print(*files, sep="\n")
    if args.upload:
        command = ["gh", "release", "upload", f"v{__version__}", *files, "--clobber"]
        subprocess.run([*command, "--repo", REPOSITORY], check=True)


if __name__ == "__main__":
    main(sys.argv[1:])
