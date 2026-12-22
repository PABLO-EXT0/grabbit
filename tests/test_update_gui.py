"""The app's side of updating: what is said, what is asked, and when it quits."""

# ruff: noqa: F401, F811 - imported fixtures, named again as test arguments

import asyncio
import io
import json
import os
import tarfile
from contextlib import suppress

import pytest
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QMessageBox

from grabbit import __version__
from grabbit.app.__main__ import main
from grabbit.app.dialogs import SettingsDialog
from grabbit.app.updates import Updater
from grabbit.core import osutil, signature, update
from tests import signing
from tests.helpers import until
from tests.test_gui import qapp, service, settings, window  # fixtures
from tests.test_update import bash, linux_release, plain, release_on


@pytest.fixture(autouse=True)
def data(monkeypatch, tmp_path):
    monkeypatch.setattr(signature, "PUBLIC_KEY", signing.public_key())
    monkeypatch.setenv("GRABBIT_HOME", str(tmp_path / "data"))
    monkeypatch.delenv("GRABBIT_NO_UPDATE_CHECK")  # the server here is the local one
    return tmp_path / "data"


def publish(server, tmp_path, version="9.0.0", sums=None):
    """A release on the local server; returns the URL that stands in for GitHub's API."""
    packed = io.BytesIO()
    with tarfile.open(fileobj=packed, mode="w:gz") as tar:
        tar.add(linux_release(tmp_path / "release", version), "grabbit-linux-x64")
    release = release_on(server, version, packed.getvalue(), sums)
    assets = [{"name": n, "browser_download_url": u} for n, u in release.assets.items()]
    latest = {"tag_name": f"v{version}", "assets": assets}
    server.files["latest"] = json.dumps(latest).encode()
    return server.url("latest")


@pytest.fixture
def make(window, service, file_server, tmp_path):
    made = []

    def make(program=tmp_path / "installed", version="9.0.0", sums=None, **options):
        applied = []
        updater = Updater(
            window,
            service,
            program,
            url=publish(file_server, tmp_path, version, sums),
            client=plain,
            apply=lambda *args: applied.append(args),
            **options,
        )
        updater.applied = applied
        updater.said = []
        window.notify.connect(lambda title, text: updater.said.append(title))
        made.append(updater)
        return updater

    yield make
    for updater in made:
        updater.cancel()


def boxes(window):
    return [box for box in window.findChildren(QMessageBox) if box.isVisible()]


def asked(file_server):
    return [path for _, path, _ in file_server.requests]


async def test_a_newer_release_is_announced_once(make):
    updater = make()
    assert not updater.button.isVisible()
    await updater.check()
    await updater.check()
    assert updater.button.isVisible()
    assert updater.button.text() == "Install Grabbit 9.0.0 and restart"
    assert updater.said == ["Grabbit 9.0.0 is available"]


async def test_nothing_newer_is_only_said_when_asked(make, window):
    updater = make(version=__version__)
    await updater.check()
    assert not updater.button.isVisible() and not window.statusBar().currentMessage()
    await updater.check(asked=True)
    assert "up to date" in window.statusBar().currentMessage()


async def test_a_failed_check_is_only_said_when_asked(make, window, file_server):
    updater = make()
    file_server.files["latest"] = b"<html>"
    await updater.check()
    assert not window.statusBar().currentMessage()
    await updater.check(asked=True)
    assert "Could not check" in window.statusBar().currentMessage()


async def test_the_toolbar_has_the_check(make, file_server):
    updater = make()
    updater.action.trigger()
    await until(updater.button.isVisible)
    assert updater.action.text() == "Check for updates"


async def test_a_checkout_only_links_to_the_releases(make, monkeypatch, file_server):
    opened = []
    monkeypatch.setattr(QDesktopServices, "openUrl", lambda url: opened.append(url) or True)
    updater = make(program=None)
    await updater.check()
    assert updater.button.text() == "Grabbit 9.0.0 is available"
    updater.button.click()
    assert opened[0].toString() == update.RELEASES_PAGE
    assert asked(file_server) == ["/latest"]


@bash
async def test_one_click_installs_and_quits(make, window, tmp_path):
    updater = make()
    await updater.check()
    updater.button.click()
    await until(lambda: not window.isVisible())
    [(root, work, program, pid)] = updater.applied
    assert (program, pid) == (tmp_path / "installed", os.getpid())
    assert root.parent.parent == work and (root / "scripts" / "install.sh").is_file()


@bash
async def test_a_tampered_download_changes_nothing(make, window, data):
    updater = make(sums="0" * 64 + f"  {update.ASSET}\n")
    await updater.check()
    updater.button.click()
    await until(lambda: boxes(window))
    assert "does not match" in boxes(window)[0].text()
    assert updater.applied == [] and window.isVisible() and updater.button.isEnabled()
    assert not list(data.glob("update-*"))


async def start_download(service, file_server, tmp_path):
    file_server.delay = 0.2
    job_id = service.manager.add(file_server.url("50mb.bin"), None, tmp_path / "d")
    await until(lambda: service.manager.get(job_id).status == "running")
    return job_id


@bash
@pytest.mark.parametrize("answer", ["Yes", "Cancel"])
async def test_running_downloads_are_not_stopped_unasked(
    make,
    window,
    service,
    file_server,
    tmp_path,
    answer,
):
    updater = make()
    await updater.check()
    await start_download(service, file_server, tmp_path)
    updater.button.click()
    await until(lambda: boxes(window))
    [box] = boxes(window)
    assert "1 download is running" in box.text() and "resume" in box.text()
    assert asked(file_server).count("/SHA256SUMS") == 0
    box.button(getattr(QMessageBox.StandardButton, answer)).click()
    if answer == "Yes":
        await until(lambda: updater.applied)
    else:
        await asyncio.sleep(0.3)
        assert updater.applied == [] and window.isVisible()
        assert asked(file_server).count("/SHA256SUMS") == 0


@bash
async def test_a_download_started_meanwhile_is_asked_about(
    make,
    window,
    service,
    file_server,
    tmp_path,
):
    updater = make()
    await updater.check()
    updater.button.click()
    await asyncio.sleep(0)  # the update looks for running downloads: none yet, no question
    assert not boxes(window)
    await start_download(service, file_server, tmp_path)
    await until(lambda: boxes(window))
    assert updater.applied == [] and window.isVisible()
    boxes(window)[0].button(QMessageBox.StandardButton.Cancel).click()
    await until(updater.button.isEnabled)
    assert updater.applied == [] and not list((tmp_path / "data").glob("update-*"))


@pytest.mark.parametrize("on", [True, False])
async def test_the_automatic_check_can_be_turned_off(make, settings, file_server, on):
    settings.auto_update = on
    updater = make()
    task = asyncio.create_task(updater.watch(every=0.05, tick=0.01))
    if on:  # at the start and then again each period, however slow a check is
        await until(lambda: len(file_server.requests) >= 3)
    else:
        await asyncio.sleep(0.5)
        assert file_server.requests == []
    task.cancel()
    with suppress(asyncio.CancelledError):
        await task


async def test_the_environment_can_turn_it_off_too(make, monkeypatch, file_server):
    monkeypatch.setenv("GRABBIT_NO_UPDATE_CHECK", "1")
    task = asyncio.create_task(make().watch(every=0.05, tick=0.01))
    await asyncio.sleep(0.2)
    task.cancel()
    assert file_server.requests == []


async def test_a_failed_update_is_reported_at_the_next_start(make, window, data):
    data.mkdir(exist_ok=True)
    (data / "update-failed").write_text("The install script failed.")
    updater = make(version=__version__)
    task = asyncio.create_task(updater.watch(every=60, tick=60))
    await until(lambda: boxes(window))
    task.cancel()
    assert "The install script failed." in boxes(window)[0].text()


async def test_the_setting_is_kept(service, settings):
    assert settings.auto_update
    dialog = SettingsDialog(service)
    assert dialog.auto_update.isChecked() and __version__ in dialog.version.text()
    dialog.auto_update.setChecked(False)
    dialog.accept()
    assert not settings.auto_update


def test_version_flag_needs_no_window(monkeypatch, capsys):
    monkeypatch.setattr("sys.argv", ["grabbit", "--version"])
    assert main() == 0
    assert capsys.readouterr().out == f"{__version__}\n"
    assert not osutil.updating()
