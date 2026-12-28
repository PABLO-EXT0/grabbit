"""Filters, sorting, file actions and the other comforts shared with the Android app."""

# ruff: noqa: F401, F811  (pytest fixtures are imported by name)

import asyncio
import os

from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QApplication, QInputDialog, QMessageBox

from grabbit.app import window as columns
from grabbit.app.dialogs import AddDialog, SettingsDialog
from grabbit.app.window import MainWindow
from grabbit.core.playlist import Entry
from tests.helpers import until
from tests.test_gui import qapp, service, settings, window  # the fixtures

DEAD = "http://127.0.0.1:1/"  # nothing listens there


def queue(service, *names):
    service.manager.hold(True)
    return [service.add_download(DEAD + name) for name in names]


def rows(window, column=columns.NAME):
    table = window.table
    return [
        table.item(row, column).text()
        for row in range(table.rowCount())
        if not table.isRowHidden(row)
    ]


async def done(window, service, url):
    job_id = service.add_download(url)
    await until(lambda: window.statuses.get(job_id) == "done")
    window.select_job(job_id)
    return job_id


def test_filters_hide_rows_count_and_are_remembered(qapp, service):
    service.manager.hold(True)
    window = MainWindow(service)
    for url in ("a.mp4", "b.zip"):
        service.add_download(DEAD + url)
    service.add_download("http://localhost:1/c.mp4")
    window.refresh()
    assert window.chip["all"].text() == "All (3)" and window.chip["done"].text() == "Done (0)"
    window.table.selectAll()
    window.type_box.setCurrentIndex(window.type_box.findData("Video"))
    assert rows(window) == ["c.mp4", "a.mp4"]
    assert len(window._selected()) == 2  # a hidden row is not acted on
    window.site_box.setCurrentIndex(window.site_box.findData("localhost"))
    assert rows(window) == ["c.mp4"] and window.chip["active"].text() == "Active (1)"
    window.search.setText("zzz")
    assert rows(window) == []
    window.chip["done"].click()
    window.close()
    again = MainWindow(service)
    again.refresh()
    assert (again.view.status, again.view.type, again.view.site) == ("done", "Video", "localhost")
    assert again.search.text() == ""
    again.select_job(1)  # filtered out: the filters give way
    assert again._selected() == [1]


def test_waiting_filters_selection_and_reorder(qapp, service):
    service.manager.hold(True)
    window = MainWindow(service)
    ids = [service.add_download(f"https://alpha.test/{name}.mp4") for name in ("a", "b", "c")]
    link_id = service.add_download("https://alpha.test/wait.mp4")
    service.manager._db.update(link_id, link_state="need")
    window.refresh()
    window.queue_state_box.setCurrentIndex(window.queue_state_box.findData("needs-link"))
    assert rows(window) == ["wait.mp4"]
    window._select_filtered()
    assert window._selected() == [link_id]
    assert window.selection_summary.text() == "1 selected"
    window.table.clearSelection()
    assert window.selection_summary.text() == "0 selected"
    window.queue_state_box.setCurrentIndex(window.queue_state_box.findData("queued"))
    window._select_filtered()
    assert set(window._selected()) == set(ids + [link_id])
    window._reorder_selected("bottom")
    order = sorted(
        (service.manager.get(i) for i in ids + [link_id]), key=lambda j: (-j.priority, j.id)
    )
    assert [j.id for j in order] == ids + [link_id]
    window.close()


async def test_clicking_waiting_opens_the_expanded_queue_and_nav_tracks_it(window):
    window._place_chosen("waiting")
    assert window.downloads.currentWidget() is window.list_view
    assert window.now.river.place == 1
    assert window.shore.line.along == 0
    window._place_chosen("downloads")
    assert window.downloads.currentWidget() is window.now
    assert window.now.river.place == 1
    assert window.shore.line.along == 1


async def test_pause_site_persists_for_new_jobs_and_resume_preserves_manual_pause(window, service):
    service.manager.hold(True)
    alpha = service.add_download("https://alpha.test/a.bin")
    manual = service.add_download("https://alpha.test/manual.bin")
    await service.manager.pause(manual)
    window.refresh()
    window.site_box.setCurrentIndex(window.site_box.findData("alpha.test"))
    window._pause_current_site()
    await until(lambda: "alpha.test" in service.manager.settings.paused_sites)
    later = service.add_download("https://alpha.test/later.bin")
    assert service.manager.get(alpha).status == "queued"
    assert service.manager.get(later).status == "queued"
    assert window.resume_site_btn.isEnabled()
    window._resume_current_site()
    assert "alpha.test" not in service.manager.settings.paused_sites
    assert service.manager.get(manual).status == "paused"
    window.close()


async def test_waiting_page_reuses_live_river_and_hides_it_when_too_narrow(window):
    window.resize(1880, 998)
    window.show_list(True)
    await until(lambda: window.now.glass is not None)
    assert window.river_preview.isVisible()
    assert window.now.river.embedded
    assert window.now.glass.parentWidget() is window.river_preview
    window.show_list(False)
    assert window.now.glass.parentWidget() is window.now
    assert not window.now.river.embedded
    window.resize(760, 720)
    window.show_list(True)
    assert not window.river_preview.isVisible()


def test_clicking_a_header_sorts_and_the_bars_follow(qapp, service):
    window = MainWindow(service)
    queue(service, "b.bin", "a.bin", "c.bin")
    window.refresh()
    assert rows(window) == ["c.bin", "a.bin", "b.bin"]  # newest first
    bars = {window._id(r): window.table.cellWidget(r, columns.PROGRESS) for r in range(3)}
    header = window.table.horizontalHeader()
    header.sectionClicked.emit(columns.NAME)
    assert rows(window) == ["a.bin", "b.bin", "c.bin"]
    assert all(
        window.table.cellWidget(r, columns.PROGRESS) is bars[window._id(r)] for r in range(3)
    )
    header.sectionClicked.emit(columns.NAME)
    assert rows(window) == ["c.bin", "b.bin", "a.bin"]
    header.sectionClicked.emit(columns.STATUS)  # not sortable
    assert header.sortIndicatorSection() == columns.NAME
    assert MainWindow(service).view.sort == "name"


async def test_rename(window, service, file_server):
    job_id = await done(window, service, file_server.url("1mb.bin"))
    window.rename_action.trigger()
    box = window.findChild(QInputDialog)
    assert box.textValue() == "1mb"
    box.setTextValue("holiday")
    box.accept()
    await until(lambda: service.manager.get(job_id).path.name == "holiday.bin")
    await until(lambda: rows(window) == ["holiday.bin"])


async def test_copy_link_and_open_source_page(window, service, monkeypatch):
    opened = []
    monkeypatch.setattr(QDesktopServices, "openUrl", lambda url: opened.append(url.toString()) or 1)
    service.manager.hold(True)
    job_id = service.add_download(DEAD + "x.m3u8", page_url=DEAD + "watch")
    window.refresh()
    window.select_job(job_id)
    window.copy_action.trigger()
    window.source_action.trigger()
    assert QApplication.clipboard().text() == DEAD + "watch" and opened == [DEAD + "watch"]


async def test_pause_all_resume_all_and_clear_completed(window, service, file_server):
    await done(window, service, file_server.url("1mb.bin"))
    queue(service, "a.bin", "b.bin")
    window.refresh()
    window.pause_all_action.trigger()
    await until(lambda: window.chip["active"].text() == "Active (2)")
    await until(lambda: list(window.statuses.values()).count("paused") == 2)
    window.resume_all_action.trigger()
    await until(lambda: list(window.statuses.values()).count("queued") == 2)
    window.clear_action.trigger()
    box = window.findChild(QMessageBox)
    [yes] = [b for b in box.buttons() if b.text() == "Remove"]
    yes.click()
    await until(lambda: window.table.rowCount() == 2)


async def test_adding_many_links_skipping_known_ones(window, service):
    queue(service, "old.bin")
    window.add_action.trigger()
    dialog = window.findChild(AddDialog)
    dialog.url.setPlainText(f"one {DEAD}old.bin\ntwo {DEAD}new.bin\n{DEAD}song")
    assert not dialog.filename.isEnabled()
    dialog.quality.setCurrentIndex(dialog.quality.findData(720))
    dialog.accept()
    [skip] = [b for b in dialog.duplicate_box.buttons() if b.text() == "Skip those"]
    skip.click()
    added = {job.url: job for job in service.jobs()}
    assert len(added) == 3 and len(service.jobs()) == 3
    assert (added[DEAD + "new.bin"].kind, added[DEAD + "new.bin"].max_height) == ("file", 720)
    assert added[DEAD + "song"].kind == "link"


def test_default_quality_and_audio_only_entry(qapp, service, monkeypatch):
    monkeypatch.setattr("shutil.which", lambda name: f"/usr/bin/{name}")
    dialog = SettingsDialog(service)
    dialog.quality.setCurrentIndex(dialog.quality.findData(0))
    dialog.pause_metered.setChecked(True)
    dialog.accept()
    assert service.settings.quality == 0 and service.settings.pause_metered
    assert AddDialog(service).quality.currentText() == "Audio only"
    entry = Entry(DEAD + "watch", "ytdlp", "Song", 1, None, ".mp4")
    job = service.manager.get(service.add_entry(entry, None, service.settings.folder, 0))
    assert job.kind == "ytdlp" and job.dest.endswith("Song.m4a")


async def test_a_metered_connection_holds_the_queue(window, service, file_server):
    class Network:
        metered = True

        def isMetered(self):
            return self.metered

    window.network = Network()
    service.settings.pause_metered = True
    window.apply_metered()
    job_id = service.add_download(file_server.url("1mb.bin"))
    await asyncio.sleep(0.2)
    assert service.manager.get(job_id).status == "queued"
    assert window.summary.text() == "Waiting: metered connection"
    window.network.metered = False
    await until(lambda: service.manager.get(job_id).status == "done")


async def test_clicking_the_finished_notice_opens_the_file(
    window,
    service,
    file_server,
    monkeypatch,
):
    opened, told = [], []
    monkeypatch.setattr(
        QDesktopServices,
        "openUrl",
        lambda url: opened.append(os.path.normpath(url.toLocalFile())) or True,
    )
    window.notify.connect(lambda title, text: told.append(title))
    window.open_notified()  # nothing announced yet
    job_id = await done(window, service, file_server.url("1mb.bin"))
    await until(lambda: told)
    window.open_notified()
    assert opened == [str(service.manager.get(job_id).path)]
    window.notify.emit("Something else", "")
    window.open_notified()
    assert len(opened) == 1
