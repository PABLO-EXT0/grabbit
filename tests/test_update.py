"""grabbit.core.update: what may be installed, and that a bad update changes nothing."""

import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tarfile
import time
import zipfile
from pathlib import Path

import httpx
import pytest

from grabbit.core import osutil, signature, update

from . import signing

bash = pytest.mark.skipif(osutil.WINDOWS, reason="the Linux helper and install.sh")


@pytest.fixture(autouse=True)
def data(monkeypatch, tmp_path):
    monkeypatch.setattr(signature, "PUBLIC_KEY", signing.public_key())
    monkeypatch.setenv("GRABBIT_HOME", str(tmp_path / "data"))
    (tmp_path / "data").mkdir()
    return tmp_path / "data"


def release_on(server, version="9.0.0", archive=b"program", sums=None) -> update.Release:
    server.files[update.ASSET] = archive
    if sums is None:
        sums = f"{hashlib.sha256(archive).hexdigest()}  {update.ASSET}\n"
    server.files["SHA256SUMS"] = sums.encode()
    server.files["SHA256SUMS.sig"] = signing.sign(sums.encode())
    names = (update.ASSET, "SHA256SUMS", "SHA256SUMS.sig")
    return update.Release(version, {name: server.url(name) for name in names})


def plain() -> httpx.AsyncClient:
    """The local server has no TLS; `update.client` is what insists on it."""
    return httpx.AsyncClient(follow_redirects=True)


def test_only_a_higher_version_is_newer():
    assert update.newer("v0.10.0", "0.9.9")
    assert update.newer("1.0.0", "0.9.9")
    for other in ("v0.2.0", "v0.1.9", "v1.0.0-rc1", "nightly", "v1.0", ""):
        assert not update.newer(other, "0.2.0"), other


async def test_check_reports_a_newer_release_only(file_server):
    def answer(tag):
        assets = [{"name": "SHA256SUMS", "browser_download_url": "https://x.test/s"}]
        file_server.files["latest"] = json.dumps({"tag_name": tag, "assets": assets}).encode()

    async with plain() as client:
        answer("v0.3.0")
        found = await update.check(client, "0.2.0", file_server.url("latest"))
        assert found == update.Release("0.3.0", {"SHA256SUMS": "https://x.test/s"})
        for old in ("v0.2.0", "v0.1.2"):  # never a downgrade
            answer(old)
            assert await update.check(client, "0.2.0", file_server.url("latest")) is None
        # a repository without any release yet
        assert await update.check(client, "0.2.0", file_server.url("none")) is None
        file_server.files["latest"] = b"<html>"
        with pytest.raises(update.UpdateError):
            await update.check(client, "0.2.0", file_server.url("latest"))


async def test_the_check_sends_nothing_about_the_user():
    asked = []

    def answer(request):
        asked.append(request)
        return httpx.Response(200, json={"tag_name": "v0.2.0", "assets": []})

    async with update.client(transport=httpx.MockTransport(answer)) as client:
        await update.check(client, "0.2.0")
    [request] = asked
    assert (request.method, str(request.url)) == ("GET", update.LATEST)
    assert request.headers["user-agent"] == "Grabbit"
    assert not {"cookie", "authorization", "referer"} & set(request.headers)


async def test_plain_http_is_refused_before_anything_is_sent(file_server):
    async with update.client() as client:
        with pytest.raises(update.UpdateError):
            await client.get(file_server.url("1mb.bin"))
    assert file_server.requests == []


async def test_a_redirect_to_plain_http_is_refused():
    asked = []

    def answer(request):
        asked.append(str(request.url))
        return httpx.Response(302, headers={"Location": "http://evil.test/file"})

    async with update.client(transport=httpx.MockTransport(answer)) as client:
        with pytest.raises(update.UpdateError):
            await client.get("https://github.test/file")
    assert asked == ["https://github.test/file"]


async def test_fetch_saves_the_verified_asset(file_server, tmp_path):
    release, seen = release_on(file_server, archive=b"x" * 200_000), []
    async with plain() as client:
        path = await update.fetch(client, release, tmp_path, lambda *p: seen.append(p))
    assert path.read_bytes() == b"x" * 200_000
    assert seen[-1] == (200_000, 200_000)


@pytest.mark.parametrize(
    "sums",
    [
        "0" * 64 + "  {asset}\n",  # tampered or damaged
        "0" * 64 + "  something-else.zip\n",  # not listed
        "",
    ],
)
async def test_fetch_refuses_what_the_sums_do_not_vouch_for(file_server, tmp_path, sums):
    release = release_on(file_server, sums=sums.format(asset=update.ASSET))
    async with plain() as client:
        with pytest.raises(update.UpdateError):
            await update.fetch(client, release, tmp_path)
    assert not (tmp_path / update.ASSET).exists()


async def test_fetch_refuses_a_half_download(file_server, tmp_path):
    release = release_on(file_server, archive=os.urandom(100_000))

    async def cut_off_the_archive(request):
        file_server.drops = int(request.url.path.endswith(update.ASSET))

    async with plain() as client:
        client.event_hooks = {"request": [cut_off_the_archive]}
        with pytest.raises(update.UpdateError):
            await update.fetch(client, release, tmp_path)
    assert not (tmp_path / update.ASSET).exists()


async def test_a_release_without_sums_is_refused(file_server, tmp_path):
    release = release_on(file_server)
    del release.assets["SHA256SUMS"]
    async with plain() as client:
        with pytest.raises(update.UpdateError):
            await update.fetch(client, release, tmp_path)


@pytest.mark.parametrize(
    "damage",
    [
        lambda f: f.update({"SHA256SUMS.sig": b""}),
        lambda f: f.update({"SHA256SUMS.sig": b"\0" * len(f["SHA256SUMS.sig"])}),
        lambda f: f.update({"SHA256SUMS.sig": f["SHA256SUMS.sig"][1:]}),
        # whoever controls the release swaps the program and its checksum
        lambda f: f.update(
            {
                update.ASSET: b"evil",
                "SHA256SUMS": f"{hashlib.sha256(b'evil').hexdigest()}  {update.ASSET}\n".encode(),
            }
        ),
    ],
)
async def test_fetch_refuses_an_unsigned_or_tampered_release(file_server, tmp_path, damage):
    release = release_on(file_server)
    damage(file_server.files)
    async with plain() as client:
        with pytest.raises(update.UpdateError, match="not signed"):
            await update.fetch(client, release, tmp_path)
    assert not (tmp_path / update.ASSET).exists()


async def test_a_release_without_a_signature_is_refused(file_server, tmp_path):
    release = release_on(file_server)
    del release.assets["SHA256SUMS.sig"]
    async with plain() as client:
        with pytest.raises(update.UpdateError, match="SHA256SUMS.sig"):
            await update.fetch(client, release, tmp_path)


def test_another_keys_signature_is_refused(monkeypatch):
    good = signing.sign(b"sums")
    assert signature.verify(b"sums", good)
    assert not signature.verify(b"sumz", good)
    monkeypatch.undo()  # the real release key
    assert signature.PUBLIC_KEY[0].bit_length() == 4096
    assert not signature.verify(b"sums", good)


def make_tar(path: Path, entries: dict[str, str], links: dict[str, str] | None = None) -> Path:
    with tarfile.open(path, "w:gz") as tar:
        for name, text in entries.items():
            info = tarfile.TarInfo(name)
            info.size, info.mode = len(text.encode()), 0o755
            tar.addfile(info, io.BytesIO(text.encode()))
        for name, target in (links or {}).items():
            info = tarfile.TarInfo(name)
            info.type, info.linkname = tarfile.SYMTYPE, target
            tar.addfile(info)
    return path


def make_zip(path: Path, entries: dict[str, str]) -> Path:
    with zipfile.ZipFile(path, "w") as archive:
        for name, text in entries.items():
            archive.writestr(zipfile.ZipInfo(name), text)
    return path


def test_unpack_finds_the_release_folder(tmp_path):
    tar = make_tar(tmp_path / "a.tar.gz", {"grabbit-linux-x64/scripts/install.sh": "x"})
    assert update.unpack(tar, tmp_path / "t").name == "grabbit-linux-x64"
    zipped = make_zip(tmp_path / "b.zip", {"app/Grabbit.exe": "x", "install_windows.ps1": "x"})
    root = update.unpack(zipped, tmp_path / "z")
    assert (root / "app" / "Grabbit.exe").read_text() == "x"


@pytest.mark.parametrize("name", ["../evil", "a/../../evil", "/tmp/evil", "C:/evil", "..\\evil"])
def test_unpack_keeps_a_zip_inside_the_folder(tmp_path, name):
    archive = make_zip(tmp_path / "b.zip", {"ok": "x", name: "evil"})
    with pytest.raises(update.UpdateError):
        update.unpack(archive, tmp_path / "out")
    assert not (tmp_path / "evil").exists()


@pytest.mark.parametrize(
    "entries, links",
    [({"../evil": "x"}, None), ({}, {"link": "/etc/passwd"}), ({}, {"link": "../../evil"})],
)
def test_unpack_keeps_a_tarball_inside_the_folder(tmp_path, entries, links):
    archive = make_tar(tmp_path / "a.tar.gz", entries, links)
    with pytest.raises(update.UpdateError):
        update.unpack(archive, tmp_path / "out")
    assert not (tmp_path / "evil").exists()


def test_a_damaged_archive_is_an_update_error(tmp_path):
    for name in ("a.tar.gz", "b.zip"):
        (tmp_path / name).write_bytes(b"not an archive")
        with pytest.raises(update.UpdateError):
            update.unpack(tmp_path / name, tmp_path / f"{name}.out")


def linux_release(root: Path, version="9.0.0", program="#!/bin/sh\nexit 0\n") -> Path:
    files = {
        "scripts/install.sh": "",
        "scripts/install_host.sh": "",
        "dist/grabbit/grabbit": program,
        "grabbit/app/icon.png": "",
        "extension/manifest.json": json.dumps({"version": version}),
    }
    for name, text in files.items():
        file = root / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(text)
        file.chmod(0o755)
    return root


@bash
def test_prepare_accepts_a_whole_release(tmp_path):
    update.prepare(linux_release(tmp_path), "9.0.0")


@bash
@pytest.mark.parametrize(
    "damage",
    [
        lambda root: (root / "scripts" / "install.sh").unlink(),
        lambda root: linux_release(root, version="0.0.1"),  # an old build under a new tag
        lambda root: linux_release(root, program="#!/bin/sh\nexit 1\n"),  # does not start
        lambda root: linux_release(root, program="garbage"),
    ],
)
def test_prepare_refuses_a_release_that_would_break_the_install(tmp_path, damage):
    linux_release(tmp_path)
    damage(tmp_path)
    with pytest.raises(update.UpdateError):
        update.prepare(tmp_path, "9.0.0")


def test_only_the_installed_build_updates_itself(monkeypatch, tmp_path):
    assert update.installed() is None  # a checkout
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "share"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "share"))
    program = update.install_target()
    program.parent.mkdir(parents=True)
    program.write_text("x")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(program))
    assert update.installed() == program
    monkeypatch.setattr(sys, "executable", str(tmp_path / "Downloads" / "grabbit"))
    assert update.installed() is None  # unpacked but never installed


def test_chrome_ids_the_user_added_are_remembered(monkeypatch, tmp_path):
    mine, default = "a" * 32, "pfjkjiofebbihjobolidpbeombgkfgpn"
    origins = f"chrome-extension://{default}/ chrome-extension://{mine}/ x@grabbit.local"
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    assert update.allowed_ids() == []
    if osutil.WINDOWS:
        file = update.install_target().with_name("allowed-origins.txt")
    else:  # the wrapper escapes the spaces
        file = tmp_path / "grabbit" / "grabbit-host"
        origins = "GRABBIT_ALLOWED_ORIGINS=" + origins.replace(" ", "\\ ") + " exec x"
    file.parent.mkdir(parents=True)
    file.write_text(origins)
    assert update.allowed_ids() == [default, mine]


def test_the_marker_says_an_update_is_running(data):
    assert not osutil.updating()
    osutil.update_marker().write_text("")
    assert osutil.updating()
    old = time.time() - osutil.MARKER_LIFE - 1
    os.utime(osutil.update_marker(), (old, old))
    assert not osutil.updating()  # a helper that died must not block Grabbit for good


def test_a_failure_is_reported_once(data):
    assert update.take_failure() is None
    (data / "update-failed").write_text("The install script failed.\n")
    assert update.take_failure() == "The install script failed."
    assert update.take_failure() is None


@bash
@pytest.mark.parametrize("code", [0, 1])
def test_the_helper_installs_after_the_app_has_gone(data, tmp_path, monkeypatch, code):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "share"))
    work = data / "update-x"
    root = linux_release(work / "files")
    log = tmp_path / "log"
    (root / "scripts" / "install.sh").write_text(
        f'#!/usr/bin/env bash\necho "install $*" >>{log}\nexit {code}\n'
    )
    program = update.install_target()
    program.parent.mkdir(parents=True)
    program.write_text(f"#!/bin/sh\necho restarted >>{log}\n")
    program.chmod(0o755)
    wrapper = tmp_path / "share" / "grabbit" / "grabbit-host"
    wrapper.write_text(f"chrome-extension://{'a' * 32}/")
    shim = tmp_path / "bin" / "rm"  # notes whether the work folder goes while still marked
    shim.parent.mkdir()
    shim.write_text(
        '#!/bin/sh\nfor a; do [ "$a" = "$GRABBIT_UPDATE_WORK" ] && '
        f'[ -e "$GRABBIT_UPDATE_MARKER" ] && echo marked >>{log}; done\n'
        f'exec {shutil.which("rm")} "$@"\n'
    )
    shim.chmod(0o755)
    monkeypatch.setenv("PATH", f"{shim.parent}{os.pathsep}{os.environ['PATH']}")
    app = subprocess.Popen(["sleep", "30"])
    try:
        update.apply(root, work, program, app.pid)
        time.sleep(0.5)
        assert osutil.updating() and not log.exists()  # still waiting for the app
    finally:
        app.kill()
        app.wait()
    deadline = time.monotonic() + 15
    while not (log.exists() and "restarted" in log.read_text()):
        assert time.monotonic() < deadline, "the helper did not finish"
        time.sleep(0.1)
    assert log.read_text().splitlines() == [f"install {'a' * 32}", "marked", "restarted"]
    assert not osutil.updating() and not work.exists()
    assert (update.take_failure() is None) == (code == 0)
