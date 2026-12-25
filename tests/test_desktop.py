"""Tray, notifications, opening files and the settings that came with them."""

import asyncio
import os
from contextlib import suppress

import pytest

os.environ["QT_QPA_PLATFORM"] = "offscreen"

from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QApplication, QSystemTrayIcon

from grabbit.app.dialogs import SettingsDialog
from grabbit.app.service import AppService, Settings
from grabbit.app.tray import Tray, app_icon
from grabbit.app.window import MainWindow
from grabbit.core import osutil
from grabbit.core.api import Manager
from tests.helpers import until


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
async def service(qapp, tmp_path):
    settings = Settings(tmp_path / "gui.ini")
    settings.folder = tmp_path / "downloads"
    async with Manager(tmp_path / "jobs.db", backoff=0.01, interval=0.05) as manager:
        yield AppService(manager, settings)


@pytest.fixture
async def window(service):
    window = MainWindow(service)
    told = []
    window.notify.connect(lambda title, body: told.append((title, body)))
    window.told = told
    window.show()
    watcher = asyncio.create_task(window.watch(interval=0.05))
    yield window
    watcher.cancel()
    with suppress(asyncio.CancelledError):
        await watcher
    window.quit()


async def test_notifies_once_when_a_download_finishes_or_fails(window, service, file_server):
    await asyncio.sleep(0.1)
    service.add_download(file_server.url("1mb.bin"))
    await until(lambda: window.told)
    service.add_download(file_server.url("missing.bin"))
    await until(lambda: len(window.told) == 2)
    await asyncio.sleep(0.2)
    (done, failed) = window.told
    assert done == ("Download finished", "1mb.bin")
    assert failed[0] == "Download failed"
    assert failed[1].startswith("missing.bin: HTTP 404")


async def test_old_downloads_are_not_announced_at_start(service, file_server):
    service.add_download(file_server.url("1mb.bin"))
    await until(lambda: service.manager.get(1).status == "done")
    window = MainWindow(service)
    told = []
    window.notify.connect(lambda *message: told.append(message))
    window.refresh()
    window.refresh()
    assert told == []
    window.quit()


async def test_open_file(window, service, file_server, tmp_path, monkeypatch):
    opened = []
    monkeypatch.setattr(
        QDesktopServices,
        "openUrl",
        lambda url: opened.append(os.path.normpath(url.toLocalFile())) or True,
    )
    file_server.delay = 0.05
    service.add_download(file_server.url("50mb.bin"))
    await until(lambda: window.table.rowCount() == 1)
    window.table.selectRow(0)
    assert not window.file_action.isEnabled()
    await service.manager.cancel(1)
    file_server.delay = 0
    service.add_download(file_server.url("1mb.bin"))
    await until(lambda: service.manager.get(2).status == "done")
    window.refresh()
    window.table.selectRow(0)  # newest first
    window.file_action.trigger()
    window.table.cellDoubleClicked.emit(0, 0)
    assert opened == [str(tmp_path / "downloads" / "1mb.bin")] * 2
    (tmp_path / "downloads" / "1mb.bin").unlink()
    window.file_action.trigger()
    assert len(opened) == 2 and "Could not open" in window.statusBar().currentMessage()


async def test_closing_hides_to_the_tray_and_quit_really_closes(service):
    window = MainWindow(service)
    tray = Tray(window, window.show)
    closed = []
    window.closed.connect(lambda: closed.append(True))
    told = []
    window.notify.connect(lambda *message: told.append(message))
    window.show()
    window.close()
    assert not window.isVisible() and closed == [] and len(told) == 1
    tray.activated(QSystemTrayIcon.ActivationReason.Trigger)
    assert window.isVisible()
    tray.activated(QSystemTrayIcon.ActivationReason.Trigger)
    assert not window.isVisible()
    assert [a.text() for a in tray.menu.actions() if a.text()] == [
        "Show Grabbit",
        "Add links from clipboard",
        "Speed profile",
        "Quit",
    ]
    tray.menu.actions()[-1].trigger()
    assert closed == [True]


def test_notification_falls_back_to_notify_send(monkeypatch):
    ran = []
    monkeypatch.setattr(osutil.shutil, "which", lambda name: f"/usr/bin/{name}")
    monkeypatch.setattr(osutil.subprocess, "Popen", lambda args, **kw: ran.append(args))
    osutil.notify("Title", "<b>-x</b>")
    assert ran == [["/usr/bin/notify-send", "--app-name=Grabbit", "--", "Title",
                    "&lt;b&gt;-x&lt;/b&gt;"]]  # fmt: skip


async def test_sorting_into_subfolders_is_a_setting(service, file_server, tmp_path):
    assert not service.settings.categorize
    dialog = SettingsDialog(service)
    dialog.categorize.setChecked(True)
    dialog.accept()
    assert Settings(tmp_path / "gui.ini").categorize
    job_id = service.add_download(file_server.url("1mb.bin"))
    await until(lambda: service.manager.get(job_id).status == "done")
    assert service.manager.get(job_id).path == tmp_path / "downloads" / "Other" / "1mb.bin"


async def test_jobs_hidden_by_older_versions_are_deleted(service, file_server, tmp_path):
    for _ in range(2):
        service.add_download(file_server.url("1mb.bin"), {"Cookie": "a=b"})
    await until(lambda: [j.status for j in service.jobs()] == ["done", "done"])
    first = service.jobs()[0]
    service.settings.store.setValue("hidden", f"{first.id}@{first.created_at} 99@never")
    await service.forget_hidden()
    assert [job.id for job in service.jobs()] == [2]
    assert not service.settings.store.contains("hidden")


def test_app_icon_has_its_own_small_drawings(qapp):
    sizes = {size.width() for size in app_icon().availableSizes()}
    assert {16, 24, 32, 256} <= sizes


def test_a_notice_through_notify_send_names_the_current_icon(monkeypatch):
    ran = []
    monkeypatch.setattr(osutil.shutil, "which", lambda name: "/usr/bin/notify-send")
    monkeypatch.setattr(osutil.subprocess, "Popen", lambda command, **kwargs: ran.append(command))
    osutil.notify("Title", "text", "/opt/grabbit/icon.png")
    assert "--icon=/opt/grabbit/icon.png" in ran[0]
