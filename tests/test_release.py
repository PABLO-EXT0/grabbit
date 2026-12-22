"""One version for the app and the extension, and a release tag that matches it."""

import base64
import hashlib
import json
import shutil
import subprocess
import sys
import tomllib
import zipfile
from importlib.metadata import version
from pathlib import Path

import pytest

import grabbit
from grabbit.core import signature
from scripts import check_version, firefox_release, sign_sums

from . import signing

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


def xpi(path, version=grabbit.__version__, signed=True):
    manifest = json.loads((ROOT / "extension" / "manifest.json").read_text())
    with zipfile.ZipFile(path, "w") as packed:
        packed.writestr("manifest.json", json.dumps(manifest | {"version": version}))
        if signed:
            packed.writestr("META-INF/mozilla.rsa", "signature")
    return path


def test_updates_json_names_the_released_xpi(tmp_path):
    source = xpi(tmp_path / "abc-0.0.0.xpi")
    made, listing = firefox_release.build(source, tmp_path / "out")
    assert [made.name, listing.name] == ["grabbit-firefox.xpi", "updates.json"]
    assert made.read_bytes() == source.read_bytes()
    gecko = json.loads((ROOT / "extension" / "manifest.json").read_text())
    gecko = gecko["browser_specific_settings"]["gecko"]
    [entry] = json.loads(listing.read_text())["addons"][gecko["id"]]["updates"]
    version = grabbit.__version__
    assert entry == {
        "version": version,
        "update_link": "https://github.com/PABLO-EXT0/grabbit/releases/download/"
        f"v{version}/grabbit-firefox.xpi",
        "update_hash": "sha256:" + hashlib.sha256(source.read_bytes()).hexdigest(),
        "applications": {"gecko": {"strict_min_version": gecko["strict_min_version"]}},
    }
    assert gecko["update_url"].endswith(f"/latest/download/{listing.name}")


@pytest.mark.parametrize(("version", "signed"), [("0.0.1", True), (grabbit.__version__, False)])
def test_an_old_or_unsigned_xpi_is_refused(tmp_path, version, signed):
    with pytest.raises(SystemExit):
        firefox_release.build(xpi(tmp_path / "a.xpi", version, signed), tmp_path / "out")
    assert not (tmp_path / "out").exists()


def test_the_upload_goes_to_this_versions_release(monkeypatch, tmp_path):
    ran = []
    monkeypatch.setattr(subprocess, "run", lambda command, **kw: ran.append(command))
    out = tmp_path / "out"
    firefox_release.main([str(xpi(tmp_path / "a.xpi")), "--out", str(out)])
    assert ran == []
    firefox_release.main([str(tmp_path / "a.xpi"), "--out", str(out), "--upload"])
    [command] = ran
    assert command[:4] == ["gh", "release", "upload", f"v{grabbit.__version__}"]
    assert str(out / "grabbit-firefox.xpi") in command and str(out / "updates.json") in command


HAVE = {"grabbit-firefox.xpi", "updates.json", "SHA256SUMS"}
LISTS = "abc  Grabbit-windows-x64.zip\ndef  grabbit-firefox.xpi\n123  updates.json\n"


@pytest.mark.parametrize(
    ("info", "expected"),
    [
        (None, "missing"),
        ({"file": {"status": "unreviewed"}}, "pending"),
        ({"file": None}, "pending"),
        ({"file": {"status": "public"}}, "approved"),
        ({"file": {"status": "disabled"}}, "rejected"),
        ({"is_disabled": True, "file": {"status": "unreviewed"}}, "rejected"),
    ],
)
def test_what_mozilla_has_done_with_a_version(info, expected):
    assert firefox_release.decide(set(), "", lambda: info) == expected


def test_a_release_with_the_addon_listed_is_left_alone():
    def never():
        raise AssertionError("asked Mozilla")

    assert firefox_release.decide(HAVE, LISTS, never) == "done"


def test_a_partial_upload_is_finished_from_the_published_xpi():
    assets = {"grabbit-firefox.xpi", "SHA256SUMS"}
    assert firefox_release.decide(assets, LISTS, lambda: None) == "use-published"
    assert (
        firefox_release.decide(HAVE, "abc  Grabbit-windows-x64.zip\n", lambda: None)
        == "use-published"
    )


def test_sums_are_vouched_for_again_only_if_they_were_good(monkeypatch):
    monkeypatch.setattr(signature, "PUBLIC_KEY", signing.public_key())
    sums = "abc  Grabbit-windows-x64.zip\n"
    sig = signing.sign(sums.encode())
    assert firefox_release.trusted(sums, sig)
    # the add-on's lines were uploaded, the new signature was not
    assert firefox_release.trusted(sums + "1  grabbit-firefox.xpi\n2  updates.json\n", sig)
    for tampered in ("def  Grabbit-windows-x64.zip\n", sums + "1  grabbit-linux-x64.tar.gz\n"):
        assert not firefox_release.trusted(tampered, sig)
    assert not firefox_release.trusted("", b"")


def test_the_addon_lines_are_signed_and_both_files_uploaded(monkeypatch, tmp_path):
    uploaded = []
    monkeypatch.setattr(sign_sums, "sign", lambda path: b"signed " + path.read_bytes())
    monkeypatch.setattr(firefox_release, "gh", lambda *args, **kw: uploaded.append(args))
    firefox_release.sign_and_upload("v1.0.0", "a  b\n", tmp_path)
    [command] = uploaded
    assert command == (
        "release", "upload", "v1.0.0",
        str(tmp_path / "SHA256SUMS"), str(tmp_path / "SHA256SUMS.sig"), "--clobber",
    )  # fmt: skip
    assert (tmp_path / "SHA256SUMS.sig").read_bytes() == b"signed a  b\n"


def test_mozillas_tool_never_sees_the_signing_key(monkeypatch, tmp_path):
    seen = {}
    monkeypatch.setenv("ANDROID_KEYSTORE_BASE64", "key")
    monkeypatch.setenv("GRABBIT_KEYSTORE_PASSWORD", "password")
    monkeypatch.setattr(subprocess, "run", lambda command, **kw: seen.update(kw["env"]))
    firefox_release.submit("k", "s", tmp_path)
    assert "ANDROID_KEYSTORE_BASE64" not in seen and "GRABBIT_KEYSTORE_PASSWORD" not in seen
    assert seen["WEB_EXT_API_KEY"] == "k"


needs_tools = pytest.mark.skipif(
    sys.platform == "win32" or not (shutil.which("keytool") and shutil.which("openssl")),
    reason="needs keytool and openssl, on the release runner's Linux",
)


@needs_tools
@pytest.mark.parametrize("trusted", [True, False])
def test_signing_with_a_java_keystore(monkeypatch, tmp_path, trusted):
    """A throwaway keystore like the release one: what openssl signs, the app's check accepts."""
    store, password = tmp_path / "test.jks", "throwaway-test"
    subprocess.run(
        ["keytool", "-genkeypair", "-keystore", str(store), "-storepass", password,
         "-keypass", password, "-alias", "grabbit", "-keyalg", "RSA", "-keysize", "2048",
         "-dname", "CN=test", "-validity", "1"],
        check=True, capture_output=True,
    )  # fmt: skip
    certificate = subprocess.run(
        ["keytool", "-exportcert", "-rfc", "-keystore", str(store), "-storepass", password,
         "-alias", "grabbit"],
        check=True, capture_output=True,
    ).stdout  # fmt: skip
    modulus = subprocess.run(
        ["openssl", "x509", "-noout", "-modulus"], input=certificate, check=True,
        capture_output=True,
    ).stdout.decode()  # fmt: skip
    if trusted:
        key = (int(modulus.strip().split("=")[1], 16), 65537)
        monkeypatch.setattr(signature, "PUBLIC_KEY", key)
    monkeypatch.setenv("ANDROID_KEYSTORE_BASE64", base64.b64encode(store.read_bytes()).decode())
    monkeypatch.setenv("GRABBIT_KEYSTORE_PASSWORD", password)
    monkeypatch.delenv("GRABBIT_KEY_PASSWORD", raising=False)
    monkeypatch.delenv("GRABBIT_KEY_ALIAS", raising=False)
    sums = tmp_path / "SHA256SUMS"
    sums.write_bytes(b"abc  file\n")
    if trusted:
        sign_sums.main([str(sums)])
        assert signature.verify(sums.read_bytes(), (tmp_path / "SHA256SUMS.sig").read_bytes())
    else:  # a key the app would refuse never ships
        with pytest.raises(SystemExit, match="not the one the app trusts"):
            sign_sums.main([str(sums)])
        assert not (tmp_path / "SHA256SUMS.sig").exists()


def test_every_build_carries_the_app_s_pictures_and_fonts():
    """The app runs without them, only looking wrong, so nothing else notices one left out."""
    files = {p.relative_to(ROOT / "grabbit" / "app") for p in (ROOT / "grabbit/app").rglob("*.*")}
    data = {p.parts[0] for p in files if p.suffix in (".png", ".ttf")}
    assert data == {"icon.png", "icons", "fonts"}
    linux = (ROOT / "scripts" / "package.sh").read_text()
    windows = (ROOT / "packaging" / "windows.spec").read_text()
    for name in data:
        assert f"grabbit/app/{name}:" in linux, name
        assert f'"app" / "{name}"' in windows, name
