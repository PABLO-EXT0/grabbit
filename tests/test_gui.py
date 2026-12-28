"""Headless GUI tests: real widgets, real Manager, local file server."""

import asyncio
import gc
import json
import os
import shutil
import signal
import subprocess
import sys
import threading
import time
import weakref
from contextlib import suppress
from dataclasses import replace
from pathlib import Path

import pytest

os.environ["QT_QPA_PLATFORM"] = "offscreen"  # forced: a desktop session may export another

import qasync
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QDialogButtonBox,
    QFileDialog,
    QMessageBox,
    QPushButton,
)

from grabbit.app import reveal
from grabbit.app import window as columns
from grabbit.app.__main__ import run
from grabbit.app.dialogs import (
    AddDialog,
    PageQualityDialog,
    QualityDialog,
    SettingsDialog,
)
from grabbit.app.ipc_server import _answer
from grabbit.app.service import AppService, Settings
from grabbit.app.window import MainWindow
from grabbit.core import segmenter
from grabbit.core.api import Manager
from grabbit.core.streams import DRM_MESSAGE, kvs
from tests.helpers import sha256, until


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def settings(qapp, tmp_path):
    settings = Settings(tmp_path / "gui.ini")
    settings.folder = tmp_path / "downloads"
    return settings


@pytest.fixture
async def service(tmp_path, settings):
    async with Manager(tmp_path / "jobs.db", backoff=0.01, interval=0.05) as manager:
        yield AppService(manager, settings)


@pytest.fixture
async def window(service):
    window = MainWindow(service)
    window.show()
    watcher = asyncio.create_task(window.watch(interval=0.05))
    yield window
    watcher.cancel()
    with suppress(asyncio.CancelledError):
        await watcher
    window.close()


def test_garbage_is_only_collected_on_the_main_thread(qapp):
    """Shiboken segfaults when other threads' collections find Qt objects (see conftest.py)."""
    collectors = []

    def collecting(phase, info):
        collectors.append(threading.current_thread())

    gc.callbacks.append(collecting)
    try:
        thread = threading.Thread(target=lambda: [[] for _ in range(100_000)])
        thread.start()
        thread.join()
    finally:
        gc.callbacks.remove(collecting)
    assert thread not in collectors


def text(window, column, row=0):
    return window.table.item(row, column).text()


def bar(window, row=0):
    return window.table.cellWidget(row, columns.PROGRESS).bar


def status_is(window, status):
    return window.table.rowCount() == 1 and text(window, columns.STATUS) == status.capitalize()


def text_starts(window, prefix):
    return window.table.rowCount() == 1 and text(window, columns.STATUS).startswith(
        prefix[:1].upper() + prefix[1:]
    )


# --- streams


@pytest.fixture
def idle(tmp_path, settings):
    """A window over a manager that runs nothing, to show jobs in a chosen state."""
    service = AppService(Manager(tmp_path / "idle.db"), settings)
    window = MainWindow(service)
    yield window
    window.close()


def stored(window, **fields):
    manager = window.service.manager
    job_id = manager.add("http://127.0.0.1:1/v/show.m3u8", page_url="http://127.0.0.1:1/p")
    manager._db.update(job_id, **fields)
    window.refresh()
    window.table.selectRow(0)


def test_a_stream_shows_segments(idle):
    stored(idle, status="paused", size=8, downloaded=2)
    assert text(idle, columns.NAME) == "show.mp4"
    assert text(idle, columns.SIZE) == "8 segments"
    assert bar(idle).text() == "2/8 segments"
    assert bar(idle).value() == bar(idle).maximum() // 4


def test_a_stream_not_yet_planned_has_unknown_progress(idle):
    stored(idle, status="queued")
    assert (text(idle, columns.SIZE), bar(idle).text()) == ("?", "?")


async def test_ytdlp_is_offered_for_a_failed_stream(idle, monkeypatch):
    monkeypatch.setattr(shutil, "which", lambda name, *a: f"/bin/{name}")
    stored(idle, status="failed", error="Could not read the stream manifest")
    assert idle.ytdlp_action.isEnabled()
    assert "yt-dlp" in idle.table.item(0, columns.STATUS).toolTip()
    idle.ytdlp_action.trigger()
    await until(lambda: idle.service.manager.get(1).kind == "ytdlp")
    assert idle.service.manager.get(1).status == "queued"
    assert not idle.ytdlp_action.isEnabled()


def test_ytdlp_is_not_offered_for_drm(idle, monkeypatch):
    monkeypatch.setattr(shutil, "which", lambda name, *a: f"/bin/{name}")
    stored(idle, status="failed", error=DRM_MESSAGE)
    assert not idle.ytdlp_action.isEnabled()
    assert "yt-dlp" not in idle.table.item(0, columns.STATUS).toolTip()


# --- service


async def test_add_download_uses_settings_and_keeps_hint_inside_folder(
    service, file_server, tmp_path
):
    service.settings.segments = 3
    job_id = service.add_download(
        file_server.url("1mb.bin"), {"Referer": "http://page/"}, "../../evil.mp4"
    )
    job = service.manager.get(job_id)
    assert job.segments == 3
    assert job.headers == {"Referer": "http://page/"}
    assert job.dest == str(tmp_path / "downloads" / "evil.mp4")
    await until(lambda: service.manager.get(job_id).status == "done")
    assert sha256(tmp_path / "downloads" / "evil.mp4") == sha256(file_server.files["1mb.bin"])


@pytest.mark.parametrize("hint", [None, "", "..", "/"])
async def test_add_download_without_usable_hint_treats_folder_as_directory(
    service, file_server, tmp_path, hint
):
    job_id = service.add_download(file_server.url("1mb.bin"), None, hint)
    await until(lambda: service.manager.get(job_id).status == "done")
    assert service.manager.get(job_id).path == tmp_path / "downloads" / "1mb.bin"


async def test_add_download_rejects_bad_url(service):
    with pytest.raises(ValueError):
        service.add_download("file:///etc/passwd")


async def test_remove_keeps_finished_file_and_stays_removed(service, file_server, tmp_path):
    job_id = service.add_download(file_server.url("1mb.bin"))
    await until(lambda: service.manager.get(job_id).status == "done")
    await service.remove(job_id)
    assert service.jobs() == []
    assert (tmp_path / "downloads" / "1mb.bin").exists()
    again = AppService(service.manager, Settings(tmp_path / "gui.ini"))
    assert again.jobs() == []


async def test_remove_unfinished_job_deletes_partial_file(service, file_server, tmp_path):
    file_server.delay = 0.05
    job_id = service.add_download(file_server.url("50mb.bin"))
    await until(lambda: service.manager.get(job_id).downloaded > 0)
    await service.remove(job_id)
    assert service.jobs() == []
    await until(lambda: not list((tmp_path / "downloads").iterdir()))


def test_settings_persist_and_survive_garbage(qapp, tmp_path):
    first = Settings(tmp_path / "gui.ini")
    assert first.segments == 8
    assert first.folder.is_absolute()
    first.segments, first.folder = 5, tmp_path
    first.store.sync()
    second = Settings(tmp_path / "gui.ini")
    assert (second.segments, second.folder) == (5, tmp_path)
    for bad, expected in (("999", 32), ("-1", 1), ("lots", 8)):
        second.store.setValue("segments", bad)
        assert second.segments == expected


# --- main window


async def test_row_appears_progresses_and_finishes(window, service, file_server):
    file_server.delay = 0.01
    service.add_download(file_server.url("50mb.bin"), None, None)
    await until(lambda: window.table.rowCount() == 1)
    assert text(window, columns.NAME) == "50mb.bin"
    await until(lambda: 0 < bar(window).value() < bar(window).maximum())
    await until(lambda: text(window, columns.SPEED).endswith("/s"))
    assert text(window, columns.SIZE) == "50.0 MiB"
    assert text(window, columns.ETA)
    await until(lambda: status_is(window, "done"), 60)
    assert bar(window).value() == bar(window).maximum()
    assert text(window, columns.SPEED) == text(window, columns.ETA) == ""


async def test_failed_job_shows_the_error(window, service, file_server):
    service.add_download(file_server.url("missing.bin"))
    await until(lambda: text_starts(window, "failed: HTTP 404 Not Found"))
    window.table.selectRow(0)
    assert window.resume_action.isEnabled()


async def test_toolbar_pause_resume_cancel(window, service, file_server):
    file_server.delay = 0.05
    assert not window.pause_action.isEnabled()
    service.add_download(file_server.url("50mb.bin"))
    await until(lambda: status_is(window, "running"))
    window.table.selectRow(0)
    assert window.pause_action.isEnabled() and not window.resume_action.isEnabled()
    window.pause_action.trigger()
    await until(lambda: status_is(window, "paused"))
    assert window.resume_action.isEnabled() and not window.pause_action.isEnabled()
    window.resume_action.trigger()
    await until(lambda: status_is(window, "running"))
    await until(lambda: service.jobs()[0].downloaded > 0)

    window.cancel_action.trigger()  # asks first: partial data would be lost
    box = window.findChild(QMessageBox)
    box.button(QMessageBox.StandardButton.Cancel).click()
    await asyncio.sleep(0.1)
    assert service.jobs()[0].status == "running"
    window.cancel_action.trigger()
    box = [b for b in window.findChildren(QMessageBox) if b.isVisible()][-1]
    box.button(QMessageBox.StandardButton.Yes).click()
    await until(lambda: status_is(window, "cancelled"))


@pytest.mark.parametrize("delete", [False, True])
async def test_removing_a_finished_job_asks_and_keeps_the_file(
    window, service, file_server, delete
):
    job_id = service.add_download(file_server.url("1mb.bin"))
    await until(lambda: status_is(window, "done"))
    path = service.manager.get(job_id).path
    window.table.selectRow(0)
    window.remove_action.trigger()
    box = window.findChild(QMessageBox)
    assert not box.checkBox().isChecked()
    box.checkBox().setChecked(delete)
    [yes] = [b for b in box.buttons() if b.text() == "Remove"]
    yes.click()
    await until(lambda: window.table.rowCount() == 0)
    assert path.exists() is not delete
    assert not window.remove_action.isEnabled()


async def test_open_folder(window, service, file_server, tmp_path, monkeypatch):
    opened = []
    # as on a desktop whose file manager cannot select a file: the folder opens
    monkeypatch.setattr("grabbit.app.window.select_file", lambda path, failed: failed())
    monkeypatch.setattr(
        QDesktopServices,
        "openUrl",
        lambda url: opened.append(os.path.normpath(url.toLocalFile())) or True,
    )
    service.add_download(file_server.url("1mb.bin"))
    await until(lambda: status_is(window, "done"))
    window.table.selectRow(0)
    window.folder_action.trigger()
    assert opened == [str(tmp_path / "downloads")]


async def test_window_state_is_restored(window, service):
    window.resize(900, 420)
    window.table.setColumnWidth(columns.NAME, 321)
    window.close()
    restored = MainWindow(service)
    assert restored.table.columnWidth(columns.NAME) == 321
    assert restored.height() == 420


def test_windows_and_dialogs_are_freed(qapp, tmp_path, settings):
    # A signal closure that captures its own widget leaks it, and Qt then crashes at exit.
    service = AppService(Manager(tmp_path / "jobs.db"), settings)
    window = MainWindow(service)
    window.add_action.trigger()
    window.settings_action.trigger()
    refs = [weakref.ref(window), weakref.ref(AddDialog(service))]
    refs.append(weakref.ref(SettingsDialog(service)))
    window.close()
    del window
    gc.collect()
    assert [ref() for ref in refs] == [None, None, None]


# --- dialogs


async def test_add_dialog(window, service, file_server, tmp_path):
    window.add_action.trigger()
    dialog = window.findChild(AddDialog)
    assert dialog.isVisible()
    assert dialog.folder.text() == str(tmp_path / "downloads")
    ok = dialog.buttons.button(QDialogButtonBox.StandardButton.Ok)

    dialog.url.setPlainText("ftp://example/file")
    ok.click()
    assert dialog.isVisible() and "http" in dialog.error.text()
    dialog.url.setPlainText(file_server.url("1mb.bin"))
    dialog.headers.setPlainText("no colon here")
    ok.click()
    assert dialog.isVisible() and "Name: value" in dialog.error.text()
    assert service.jobs() == []

    dialog.headers.setPlainText("Referer: http://page/a:b\n\nX-Test:  1 ")
    dialog.folder.setText(str(tmp_path / "other"))
    dialog.filename.setText("renamed.bin")
    dialog.segments.setValue(2)
    ok.click()
    assert not dialog.isVisible()
    [job] = service.jobs()
    assert job.headers == {"Referer": "http://page/a:b", "X-Test": "1"}
    assert (job.segments, job.dest) == (2, str(tmp_path / "other" / "renamed.bin"))


async def test_browse_fills_in_the_folder(window, tmp_path):
    window.add_action.trigger()
    dialog = window.findChild(AddDialog)
    [browse] = [b for b in dialog.findChildren(QPushButton) if b.text() == "Browse…"]
    browse.click()
    dialog.findChild(QFileDialog).fileSelected.emit(str(tmp_path))
    assert dialog.folder.text() == str(tmp_path)


async def test_settings_dialog(service, tmp_path):
    dialog = SettingsDialog(service)
    assert dialog.max_jobs.value() == service.manager.max_jobs
    dialog.folder.setText(str(tmp_path / "new"))
    dialog.segments.setValue(4)
    dialog.max_jobs.setValue(7)
    dialog.accept()
    assert service.settings.folder == tmp_path / "new"
    assert (service.settings.segments, service.manager.max_jobs) == (4, 7)


# --- the real Qt + asyncio bridge


def test_download_under_qasync_and_requeue_on_close(qapp, tmp_path, settings, file_server):
    db = tmp_path / "jobs.db"
    file_server.delay = 0.01

    async def scenario():
        stop = asyncio.Event()
        app = asyncio.create_task(run(Manager(db, interval=0.05), settings, stop))

        def shown():
            return [w for w in qapp.topLevelWidgets() if type(w) is MainWindow and w.isVisible()]

        await until(shown)
        [window] = shown()
        file_server.delay = 0.05  # the big file must still be running when we close
        small = window.service.add_download(file_server.url("1mb.bin"))
        window.service.add_download(file_server.url("50mb.bin"))
        await until(lambda: window.service.manager.get(small).status == "done")
        await until(lambda: window.service.manager.get(2).downloaded > 0)
        window.close()  # closing the window ends the app
        await asyncio.wait_for(app, 10)
        assert stop.is_set()

    loop = qasync.QEventLoop(qapp)
    asyncio.set_event_loop(loop)
    try:
        loop.run_until_complete(scenario())
    finally:
        asyncio.set_event_loop(None)
        loop.close()
    assert [job.status for job in Manager(db).list()] == ["done", "queued"]


@pytest.mark.skipif(sys.platform == "win32", reason="no signals to a process")
@pytest.mark.parametrize("signum", [signal.SIGINT, signal.SIGTERM])
def test_app_downloads_and_quits_on_signal(tmp_path, file_server, signum):
    file_server.delay = 0.05
    manager = Manager(tmp_path / "grabbit.db")
    job_id = manager.add(file_server.url("50mb.bin"), None, tmp_path)
    env = {**os.environ, "GRABBIT_HOME": str(tmp_path), "QT_QPA_PLATFORM": "offscreen"}
    process = subprocess.Popen(
        [sys.executable, "-m", "grabbit.app"], env=env, stderr=subprocess.PIPE, text=True
    )
    try:
        deadline = time.monotonic() + 15
        while not manager.get(job_id).downloaded and process.poll() is None:
            assert time.monotonic() < deadline, "app did not start downloading"
            time.sleep(0.05)
        process.send_signal(signum)
        _, errors = process.communicate(timeout=15)
    finally:
        process.kill()
    assert process.returncode == 0, errors
    assert "Traceback" not in errors
    assert (tmp_path / "gui.ini").exists()
    assert manager.get(job_id).status == "queued"  # resumes on the next start


def test_name_is_sanitized_and_read_only(qapp, tmp_path, settings):
    service = AppService(Manager(tmp_path / "jobs.db"), settings)
    service.add_download("http://127.0.0.1:1/a%E2%80%AEgpj.exe")
    window = MainWindow(service)
    window.refresh()
    item = window.table.item(0, columns.NAME)
    assert window.table.editTriggers() == QAbstractItemView.EditTrigger.NoEditTriggers
    assert "‮" not in item.text()


async def test_missing_file_is_marked_and_cleared(window, service, file_server, tmp_path):
    job_id = service.add_download(file_server.url("1mb.bin"))
    await until(lambda: service.manager.get(job_id).status == "done")
    path = service.manager.get(job_id).path
    moved = path.rename(tmp_path / "away.bin")
    await window.check_files()
    assert text(window, columns.STATUS) == "Done, file missing"
    window.table.selectRow(0)
    assert window.redownload_action.isEnabled() and not window.file_action.isEnabled()
    moved.rename(path)
    await window.check_files()
    assert text(window, columns.STATUS) == "Done"
    assert window.file_action.isEnabled() and window.rename_action.isEnabled()


async def test_redownload_action_restores_a_missing_file(window, service, file_server):
    job_id = service.add_download(file_server.url("1mb.bin"))
    await until(lambda: service.manager.get(job_id).status == "done")
    service.manager.get(job_id).path.unlink()
    await window.check_files()
    window.table.selectRow(0)
    window.redownload_action.trigger()
    await until(lambda: (j := service.manager.get(job_id)).status == "done" and j.path.exists())
    await window.check_files()
    assert window.missing == set()


async def test_gui_changes_quality_for_queued_video_without_requeueing(window, service, tmp_path):
    service.manager.hold(True)
    job_id = service.manager.add("https://media.test/live.m3u8", {}, str(tmp_path) + os.sep)
    window.refresh()
    window.select_job(job_id)
    assert window.quality_action.isEnabled()
    window.quality_action.trigger()
    dialog = window.findChild(QualityDialog)
    assert dialog is not None and dialog.isVisible()
    dialog.quality.setCurrentIndex(dialog.quality.findData(720))
    dialog.accept()
    await until(lambda: service.manager.get(job_id).max_height == 720)
    job = service.manager.get(job_id)
    assert job.status == "queued" and job.path is None and job.downloaded == 0


async def test_gui_redownload_quality_adds_a_copy_and_keeps_finished_original(
    window, service, tmp_path
):
    service.manager.hold(True)
    job_id = service.manager.add("https://media.test/live.m3u8", {}, str(tmp_path) + os.sep)
    original_path = tmp_path / "live.mp4"
    original_path.write_bytes(b"do not overwrite")
    with service.manager._db.transaction():
        service.manager._db.update(
            job_id, status="done", path=original_path, size=16, downloaded=16
        )
    window.refresh()
    window.select_job(job_id)
    assert window.quality_redownload_action.isEnabled()
    window.quality_redownload_action.trigger()
    dialog = window.findChild(QualityDialog)
    assert dialog is not None and dialog.isVisible()
    dialog.quality.setCurrentIndex(dialog.quality.findData(480))
    dialog.accept()
    await until(lambda: len(service.jobs()) == 2)
    new_job = service.jobs()[1]
    assert new_job.status == "queued" and new_job.max_height == 480
    assert new_job.id != job_id
    assert original_path.read_bytes() == b"do not overwrite"


async def test_duplicate_url_asks_and_can_download_anyway(window, service, file_server):
    url = file_server.url("1mb.bin")
    service.add_download(url)
    window.add_action.trigger()
    dialog = window.findChild(AddDialog)
    dialog.url.setPlainText(url)
    dialog.accept()
    assert len(service.jobs()) == 1 and dialog.isVisible()
    dialog.duplicate_box.button(QMessageBox.StandardButton.Apply).click()
    assert len(service.jobs()) == 2


async def test_duplicate_url_open_existing_selects_the_row(window, service, file_server):
    url = file_server.url("1mb.bin")
    service.add_download(url)
    window.refresh()
    window.add_action.trigger()
    dialog = window.findChild(AddDialog)
    dialog.url.setPlainText(url)
    dialog.accept()
    dialog.duplicate_box.button(QMessageBox.StandardButton.Open).click()
    assert len(service.jobs()) == 1
    assert window._selected() == [service.jobs()[0].id]


# --- a download taken over from the browser says where it went


@pytest.fixture
def selected(monkeypatch):
    shown = []
    monkeypatch.setattr(columns, "select_file", lambda path, failed: shown.append(path))
    return shown


def add(service, url, **extra):
    message = {"type": "add", "url": url, "kind": "file", "filename": "big.bin", **extra}
    reply = _answer(service, lambda: None, lambda url: None, json.dumps(message).encode())
    assert reply["ok"], reply
    return reply["id"]


async def test_card_says_where_a_taken_over_file_went(window, service, file_server, selected):
    told = []
    window.notify.connect(lambda title, text: told.append(text))
    job_id = add(service, file_server.url("1mb.bin"), takeover=True)
    await until(lambda: window.saved_card is not None and window.saved_card.isVisible())
    path = service.manager.get(job_id).path
    assert "big.bin" in window.saved_card.title.text()
    assert path.parent.name in window.saved_card.where.text()
    assert len(told) == 1 and "saved in" in told[0]
    assert service.settings.takeovers == {}
    window.saved_card.folder_button.click()
    assert selected == [path]
    assert not window.saved_card.isVisible()


async def test_other_downloads_show_no_card(window, service, file_server):
    add(service, file_server.url("1mb.bin"))
    await until(lambda: status_is(window, "done"))
    window.refresh()
    assert window.saved_card is None


async def test_a_reused_number_is_not_the_takeover(window, service, file_server):
    service.settings.takeovers = {1: "https://example.invalid/removed.bin"}
    add(service, file_server.url("1mb.bin"))
    await until(lambda: status_is(window, "done"))
    window.refresh()
    assert window.saved_card is None
    assert service.settings.takeovers == {}


async def test_folder_opens_when_no_file_manager_can_select(
    window, service, file_server, tmp_path, monkeypatch
):
    opened = []
    monkeypatch.setattr(QDesktopServices, "openUrl", lambda url: opened.append(url) or True)
    monkeypatch.setattr(columns, "select_file", lambda path, failed: failed())
    add(service, file_server.url("1mb.bin"))
    await until(lambda: status_is(window, "done"))
    window.table.selectRow(0)
    window.folder_action.trigger()
    assert [Path(url.toLocalFile()) for url in opened] == [tmp_path / "downloads"]


def test_select_file_without_a_session_bus(qapp, tmp_path, monkeypatch):
    from PySide6.QtDBus import QDBusConnection

    monkeypatch.setattr(reveal, "WINDOWS", False)  # the D-Bus way, wherever this runs
    monkeypatch.setattr(QDBusConnection, "isConnected", lambda self: False)
    failed = []
    reveal.select_file(tmp_path / "a", lambda: failed.append(True))
    assert failed == [True]


def test_select_file_asks_explorer_on_windows(tmp_path, monkeypatch):
    ran, path = [], tmp_path / "a file, 1.mp4"
    monkeypatch.setattr(reveal, "WINDOWS", True)
    monkeypatch.setattr(reveal.subprocess, "Popen", ran.append)
    reveal.select_file(path, lambda: ran.append("failed"))
    assert ran == [f'explorer /select,"{os.path.normpath(path)}"']


@pytest.mark.parametrize("page", [True, False])
async def test_a_pasted_page_with_a_browser_check_opens_in_the_browser(
    window, service, file_server, monkeypatch, page
):
    opened = []
    monkeypatch.setattr(QDesktopServices, "openUrl", lambda url: opened.append(url) or True)
    url = file_server.url("gone.mp4")  # fails: the file server has no such file
    window.quick_url.setText(url)
    error = kvs.CHALLENGE if page else "HTTP 404"
    monkeypatch.setattr(
        service, "jobs", lambda real=service.jobs: [_with_error(job, error) for job in real()]
    )
    window._quick_add()
    await until(lambda: text_starts(window, "failed") and not service.pasted)
    links = [link.toString() for link in opened]
    if not page:
        assert links == []
        return
    address, token = links[0].split("#grabbit-ask=")
    assert address == url and len(links) == 1

    def ask(**message):
        return _answer(service, lambda: None, lambda _: None, json.dumps(message).encode())

    offer = {"type": "qualities", "token": token, "heights": [480, 1080, 480], "title": "<b>Clip"}
    assert not ask(**offer, url="https://elsewhere.example/")["ok"]
    assert not ask(**{**offer, "token": "guess", "url": url})["ok"]
    assert ask(**offer, url=url)["ok"] and ask(**offer, url=url)["ok"]
    (dialog,) = window.findChildren(PageQualityDialog)
    assert [dialog.quality.itemText(i) for i in range(dialog.quality.count())] == ["1080p", "480p"]
    assert ask(type="picked", token=token) == {"ok": True, "state": "waiting"}
    dialog.quality.setCurrentIndex(1)
    dialog.accept()
    assert ask(type="picked", token=token) == {"ok": True, "state": "chosen", "height": 480}
    assert service.jobs()  # the failed entry stays until the video has arrived
    assert ask(type="picked", token=token, done=True)["ok"]
    await until(lambda: not service.jobs())
    assert ask(type="picked", token=token) == {"ok": True, "state": "cancelled"}


def _with_error(job, error):
    return replace(job, error=error) if job.status == "failed" else job


@pytest.mark.filterwarnings("error::pytest.PytestUnraisableExceptionWarning")
def test_segment_pool_releases_ranges_under_qasync(qapp, tmp_path, file_server):
    """Eight workers must recycle six connections without asyncio's asyncgen hooks."""
    file_server.delay = 0.01
    names = [f"burst-{i}.bin" for i in range(9)]
    for name in names:
        file_server.files[name] = file_server.files["1mb.bin"]

    async def scenario():
        async with Manager(tmp_path / "burst.db") as manager:
            manager.max_jobs = len(names)
            manager.set_default_site_jobs(len(names))
            ids = [manager.add(file_server.url(name), None, tmp_path, segments=8) for name in names]
            await asyncio.wait_for(manager.wait_idle(), 30)
            gc.collect()
            assert all(manager.get(job_id).status == "done" for job_id in ids)
            for name in names:
                assert sha256(tmp_path / name) == sha256(file_server.files[name])
            assert file_server.peak > 1

    with qasync.QEventLoop(qapp) as loop:
        loop.run_until_complete(scenario())


@pytest.mark.filterwarnings("error::pytest.PytestUnraisableExceptionWarning")
@pytest.mark.parametrize("ranges", [True, False])
def test_pause_while_processing_a_chunk_under_qasync(
    qapp, tmp_path, file_server, monkeypatch, ranges
):
    file_server.ranges = ranges

    async def scenario():
        received = asyncio.Event()

        async def hold_chunk(*_):
            received.set()
            await asyncio.Event().wait()

        async with Manager(tmp_path / "pause.db") as manager:
            with monkeypatch.context() as patch:
                patch.setattr(segmenter, "acquire_all", hold_chunk)
                job_id = manager.add(file_server.url("1mb.bin"), None, tmp_path)
                await asyncio.wait_for(received.wait(), 10)
                await asyncio.wait_for(manager.pause(job_id), 10)
                assert manager.get(job_id).status == "paused"
                gc.collect()
            manager.resume(job_id)
            await asyncio.wait_for(manager.wait_idle(), 15)
            job = manager.get(job_id)
            assert job.status == "done", job.error
            assert sha256(job.path) == sha256(file_server.files["1mb.bin"])

    with qasync.QEventLoop(qapp) as loop:
        loop.run_until_complete(scenario())
