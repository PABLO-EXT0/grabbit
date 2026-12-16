"""The playlist dialog: real widgets and Manager, a fake listing, nothing downloaded."""

import asyncio
import os
from dataclasses import replace

import pytest

os.environ["QT_QPA_PLATFORM"] = "offscreen"

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QDialogButtonBox

from grabbit.app.playlist_dialog import PlaylistDialog
from grabbit.app.service import AppService, Settings
from grabbit.app.window import MainWindow
from grabbit.core import playlist
from grabbit.core.api import Manager
from grabbit.core.playlist import PlaylistError, parse
from tests.helpers import until

PAGE = "http://127.0.0.1:1/list"


def clips(count=2, **more):
    entries = [
        {"_type": "url", "url": f"http://127.0.0.1:1/watch/{n}", "title": f"Clip {n}", **more}
        for n in range(1, count + 1)
    ]
    return {"_type": "playlist", "title": "My / list", "entries": entries}


def on_one_page():
    formats = [
        {"url": f"http://127.0.0.1:1/{h}.mp4", "height": h, "http_headers": {"Referer": PAGE}}
        for h in (480, 1080)
    ]
    entry = {"title": "Both", "webpage_url": PAGE, "formats": formats}
    return {"_type": "playlist", "title": "Page", "entries": [entry]}


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def service(qapp, tmp_path):
    settings = Settings(tmp_path / "gui.ini")
    settings.folder = tmp_path / "downloads"
    return AppService(Manager(tmp_path / "jobs.db"), settings)  # not running: jobs stay queued


@pytest.fixture
def window(service):
    window = MainWindow(service)
    yield window
    window.close()


@pytest.fixture
def listed(monkeypatch):
    """Set what listing returns (or raises)."""
    result = {"data": clips()}

    async def fake(url, limit=playlist.LIMIT, **_):
        result["limit"] = limit
        if isinstance(result["data"], Exception):
            raise result["data"]
        return parse(result["data"], url, limit=limit)

    monkeypatch.setattr(playlist, "list_playlist", fake)
    return result


def ok(dialog):
    return dialog.buttons.button(QDialogButtonBox.StandardButton.Ok)


def confirm(dialog):
    box = dialog._confirm
    next(button for button in box.buttons() if button.text().startswith("Download")).click()


async def opened(window, url=PAGE):
    dialog = window.open_playlist(url)
    await until(lambda: dialog.task.done())
    return dialog


async def test_everything_is_selected_and_queued_into_the_playlist_folder(window, listed, tmp_path):
    dialog = await opened(window)
    assert [dialog.list.item(row).checkState() for row in range(2)] == [Qt.CheckState.Checked] * 2
    assert ok(dialog).text() == "Add 2 downloads" and ok(dialog).isEnabled()
    dialog.quality.setCurrentIndex(dialog.quality.findData(720))
    ok(dialog).click()
    confirm(dialog)
    jobs = window.service.jobs()
    folder = tmp_path / "downloads" / "My _ list"
    assert [job.dest for job in jobs] == [
        str(folder / "01 - Clip 1.mp4"),
        str(folder / "02 - Clip 2.mp4"),
    ]
    assert [(job.kind, job.page_url, job.max_height) for job in jobs] == [
        ("ytdlp", job.url, 720) for job in jobs
    ]
    assert not dialog.isVisible()
    assert window.table.rowCount() == 2


async def test_only_the_chosen_videos_are_added(window, listed):
    dialog = await opened(window)
    dialog.select_none.click()
    assert not ok(dialog).isEnabled()
    dialog.list.item(1).setCheckState(Qt.CheckState.Checked)
    assert ok(dialog).text() == "Add 1 download"
    dialog.select_all.click()
    dialog.list.item(0).setCheckState(Qt.CheckState.Unchecked)
    ok(dialog).click()
    confirm(dialog)
    assert [job.url for job in window.service.jobs()] == ["http://127.0.0.1:1/watch/2"]


async def test_a_video_sharing_its_page_is_downloaded_directly(window, listed, service):
    service.settings.categorize = True  # playlist files stay in the playlist folder
    listed["data"] = on_one_page()
    dialog = await opened(window)
    dialog.quality.setCurrentIndex(dialog.quality.findData(480))
    ok(dialog).click()
    confirm(dialog)
    [job] = service.jobs()
    assert (job.kind, job.url, job.page_url) == ("file", "http://127.0.0.1:1/480.mp4", None)
    assert job.headers == {"Referer": PAGE}
    assert job.dest.endswith(os.path.join("Page", "01 - Both.mp4"))
    assert not job.categorize


async def test_a_single_video_is_offered_as_a_normal_download(window, listed, tmp_path):
    listed["data"] = {"title": "Only", "webpage_url": PAGE, "formats": []}
    dialog = await opened(window)
    assert "not a playlist" in dialog.status.text()
    assert ok(dialog).text() == "Add this video"
    ok(dialog).click()
    [job] = window.service.jobs()
    assert job.dest == str(tmp_path / "downloads" / "Only.mp4")


async def test_more_than_the_limit_is_said(window, listed):
    listed["data"] = clips(201)
    dialog = await opened(window)
    assert dialog.list.count() == 200
    assert "first 200" in dialog.status.text() and "there are more" in dialog.status.text()


async def test_a_longer_list_can_be_asked_for(window, listed):
    listed["data"] = clips(201)
    dialog = await opened(window)
    dialog.limit.setCurrentIndex(dialog.limit.findData(500))
    assert dialog.list.count() == 0 and ok(dialog).text() == "List videos"
    ok(dialog).click()
    await until(lambda: dialog.list.count() == 201)
    assert listed["limit"] == 500 and "there are more" not in dialog.status.text()


async def test_only_shown_and_checked_videos_are_added(window, listed):
    listed["data"] = clips(12)
    dialog = await opened(window)
    dialog.filter.setText("CLIP 1")  # 1, 10, 11, 12
    assert ok(dialog).text() == "Add 4 downloads"
    dialog.select_none.click()
    dialog.filter.clear()
    assert ok(dialog).text() == "Add 8 downloads"  # hidden rows kept their checks
    dialog.filter.setText("Clip 12")
    dialog.select_all.click()
    ok(dialog).click()
    confirm(dialog)
    assert [job.url for job in window.service.jobs()] == ["http://127.0.0.1:1/watch/12"]


async def test_videos_already_in_the_list_start_unchecked(window, listed, service):
    service.manager.add("https://127.0.0.1:1/watch/1", dest=service.settings.folder)
    listed["data"] = clips()
    dialog = await opened(window)
    assert dialog.list.item(0).checkState() == Qt.CheckState.Unchecked
    assert "already in your downloads" in dialog.list.item(0).text()
    assert "1 already in your downloads" in dialog.status.text()
    assert ok(dialog).text() == "Add 1 download"


async def test_any_quality_of_a_video_counts_as_already_there(window, listed, service):
    service.manager.add("http://127.0.0.1:1/480.mp4", dest=service.settings.folder)
    listed["data"] = on_one_page()
    dialog = await opened(window)
    assert dialog.list.item(0).checkState() == Qt.CheckState.Unchecked


async def test_first_n_keeps_playlist_order_and_duplicate_positions(window, listed, service):
    service.manager.add("http://127.0.0.1:1/watch/2", dest=service.settings.folder)
    listed["data"] = clips(5)
    dialog = await opened(window)
    dialog.filter.setText("Clip 3")
    dialog.selection_mode.setCurrentIndex(dialog.selection_mode.findData("first"))
    dialog.first_n.setValue(3)
    assert dialog._checked() == [0, 2]
    ok(dialog).click()
    confirm(dialog)
    assert [job.url for job in service.jobs() if not job.url.endswith("/2")] == [
        "http://127.0.0.1:1/watch/1",
        "http://127.0.0.1:1/watch/3",
    ]


async def test_budget_skips_unknown_sizes_and_stops_before_over_budget(window, listed):
    listed["data"] = clips(5)
    dialog = await opened(window)
    sizes = [2_000_000_000, None, 2_000_000_000, 2_000_000_000, None]
    dialog.found = replace(
        dialog.found,
        entries=[
            replace(entry, size_bytes=size)
            for entry, size in zip(dialog.found.entries, sizes, strict=True)
        ],
    )
    dialog.selection_mode.setCurrentIndex(dialog.selection_mode.findData("budget"))
    assert dialog._checked() == [0, 2]
    assert "2 skipped: size unknown" in dialog.budget_label.text()


async def test_back_from_confirmation_never_enqueues(window, listed):
    dialog = await opened(window)
    ok(dialog).click()
    assert window.service.jobs() == []
    next(button for button in dialog._confirm.buttons() if button.text() == "Back").click()
    assert window.service.jobs() == []
    assert dialog.isVisible()


def test_rows_follow_the_downloads_when_many_come_and_go(window, service):
    ids = [
        service.manager.add(f"http://127.0.0.1:1/{n}.bin", dest=service.settings.folder)
        for n in range(30)
    ]
    window.refresh()
    asyncio.run(service.manager.remove(ids[0]))
    service.manager.add("http://127.0.0.1:1/new.bin", dest=service.settings.folder)
    window.refresh()
    shown = [window._id(row) for row in range(window.table.rowCount())]
    assert shown == sorted((job.id for job in service.jobs()), reverse=True)  # newest first
    assert len(shown) == 30
    assert window.table.updatesEnabled()
    assert all(window.table.item(row, 0).text() for row in range(30))


async def test_errors_are_shown_and_listing_can_be_retried(window, listed):
    listed["data"] = PlaylistError("yt-dlp is not installed.")
    dialog = await opened(window)
    assert dialog.status.text() == "yt-dlp is not installed."
    assert ok(dialog).text() == "List videos" and ok(dialog).isEnabled()
    listed["data"] = clips()
    ok(dialog).click()
    await until(lambda: dialog.list.count() == 2)
    assert window.service.jobs() == []


async def test_changing_the_address_forgets_the_list(window, listed):
    dialog = await opened(window)
    dialog.url.setText(PAGE + "2")
    assert dialog.list.count() == 0 and ok(dialog).text() == "List videos"


async def test_a_video_that_cannot_be_added_stays_selected(window, listed, monkeypatch):
    dialog = await opened(window)
    add = window.service.manager.add

    def second_fails(url, *args, **kwargs):
        if url.endswith("/2"):
            raise OSError("disk full")
        return add(url, *args, **kwargs)

    monkeypatch.setattr(window.service.manager, "add", second_fails)
    ok(dialog).click()
    confirm(dialog)
    assert "disk full" in dialog.status.text() and dialog.isVisible()
    assert ok(dialog).text() == "Add 1 download"  # the first is not added twice
    assert len(window.service.jobs()) == 1


@pytest.fixture
def stuck(monkeypatch):
    """A listing that never ends; says whether it was cancelled."""
    state = []

    async def forever(url, limit, **_):
        try:
            state.append("started")
            await asyncio.Event().wait()
        finally:
            state.append("cancelled")

    monkeypatch.setattr(playlist, "list_playlist", forever)
    return state


async def test_closing_the_dialog_stops_the_listing(window, stuck):
    dialog = window.open_playlist(PAGE)
    await until(lambda: stuck)
    assert not ok(dialog).isEnabled()
    dialog.reject()
    await until(lambda: stuck == ["started", "cancelled"])


async def test_quitting_stops_the_listing(window, stuck):
    window.show()
    window.open_playlist(PAGE)
    await until(lambda: stuck)
    window.quit()
    await window.close_playlists()
    assert stuck == ["started", "cancelled"]


def test_the_toolbar_opens_an_empty_dialog(window):
    window.playlist_action.trigger()
    [dialog] = window.findChildren(PlaylistDialog)
    assert dialog.url.text() == "" and dialog.task is None
