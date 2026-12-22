"""Big screen: the tiles, the pictures, the Now page, the library wall and what keeps them fresh."""

# ruff: noqa: F401, F811  (pytest fixtures are imported by name)

import asyncio
import os
import time
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QBuffer, QByteArray, QEvent, QSize, Qt
from PySide6.QtGui import QImage, QKeyEvent
from PySide6.QtWidgets import QApplication, QMenu

from grabbit.app import art, pictures
from grabbit.app.service import AppService
from grabbit.app.window import MainWindow
from grabbit.core.api import Manager, link_kind
from tests.helpers import until
from tests.test_gui import qapp, settings  # the fixtures

DEAD = "http://127.0.0.1:1/"


@pytest.fixture
def manager(tmp_path, qapp, monkeypatch):
    manager = Manager(tmp_path / "idle.db")  # never started: jobs stay as a test sets them
    # list() would put a "running" job that nothing runs back in the queue
    monkeypatch.setattr(manager, "list", manager._db.list)
    return manager


@pytest.fixture
def idle(manager, settings):
    window = MainWindow(AppService(manager, settings))
    window.resize(1280, 800)
    window.show()
    yield window
    window.close()


def add(manager, name, **fields):
    job = manager.add(DEAD + name)
    if fields:
        manager._db.update(job, **fields)
    return job


def press(widget, key):
    QApplication.sendEvent(
        widget, QKeyEvent(QEvent.Type.KeyPress, key, Qt.KeyboardModifier.NoModifier)
    )


def png(width=640, height=360) -> bytes:
    image = QImage(width, height, QImage.Format.Format_RGB32)
    image.fill(0xFF4A8D)
    data = QByteArray()
    buffer = QBuffer(data)
    buffer.open(QBuffer.OpenModeFlag.WriteOnly)
    image.save(buffer, "PNG")
    return bytes(data.data())


# --- the tiles


def test_tiles_light_only_when_their_bytes_are_all_there():
    assert art.lit(((0.0, 0.3),), 10) == [True] * 3 + [False] * 7
    assert art.lit(((0.05, 0.25),), 10) == [False, True] + [False] * 8
    assert art.lit((), 4) == [False] * 4
    assert art.lit(art.WHOLE, 4) == [True] * 4
    assert art.lit(((-1.0, 2.0),), 3) == [True] * 3  # nonsense stays inside the picture


def test_tiles_cover_the_picture_without_gaps():
    rects = [art.tile_rect(i, 7, 3, 1001, 563) for i in range(21)]
    assert sum(r.width() * r.height() for r in rects) == 1001 * 563
    assert rects[-1].right() == 1000 and rects[-1].bottom() == 562


def test_runs_and_cover_take_odd_input(qapp):
    part = SimpleNamespace(start=50, done=100)
    nothing = SimpleNamespace(start=0, done=0)
    assert art.runs([nothing, part], 100) == ((0.5, 1.0),)
    assert art.runs([part], 0) == art.runs([part], None) == ()
    wide = art.cover(QImage(200, 100, QImage.Format.Format_RGB32), 100, 100)
    assert (wide.x(), wide.width(), wide.height()) == (50, 100, 100)
    art.cover(QImage(), 100, 100)  # no picture: no division by zero


@pytest.mark.parametrize("site", ["", "lumen.example", "ünïcode.example", "x" * 500])
@pytest.mark.parametrize("label", ["", "7", "MP4", "ARCHIVE" * 20])
def test_leader_draws_a_frame_whatever_it_is_given(qapp, site, label):
    image = art.leader(site, label)
    assert (image.width(), image.height()) == (1280, 720)
    assert art.leader(site, label).cacheKey() == image.cacheKey()


# --- the pictures


@pytest.mark.parametrize(
    "url",
    [
        "https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=1",
        "https://youtu.be/dQw4w9WgXcQ",
        "https://m.youtube.com/shorts/dQw4w9WgXcQ",
        "https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ",
    ],
)
def test_youtube_ids(url):
    assert pictures.youtube_picture(url) == "https://i.ytimg.com/vi/dQw4w9WgXcQ/hqdefault.jpg"


@pytest.mark.parametrize(
    "url",
    [
        "https://notyoutube.com/watch?v=dQw4w9WgXcQ",
        "https://youtube.com/watch?v=short",
        "https://youtube.com/watch?v=../../../etc",
        "https://youtube.com/",
        "http://[broken",
    ],
)
def test_not_youtube_ids(url):
    assert pictures.youtube_picture(url) is None


def test_page_picture_prefers_og_image_and_only_takes_web_addresses():
    page = """<meta name="twitter:image" content="/t.jpg">
    <META content='/og.jpg?a=1&amp;b=2' property='og:image'>"""
    assert pictures.page_picture(page, "https://a.example/v/1") == (
        "https://a.example/og.jpg?a=1&b=2"
    )
    assert pictures.page_picture('<meta property="og:image" content="file:///x">', DEAD) is None
    assert pictures.page_picture("<p>nothing</p>", DEAD) is None


def test_the_off_switch(monkeypatch, tmp_path):
    assert os.environ[pictures.OFF_SWITCH]  # set for every test by conftest.py
    assert not pictures.Pictures(tmp_path).network
    monkeypatch.delenv(pictures.OFF_SWITCH)
    assert pictures.Pictures(tmp_path).network


@pytest.fixture
def site(make_server):
    server = make_server({"watch": b"", "poster.png": png()})
    server.files["watch"] = b'<meta property="og:image" content="/poster.png">'
    server.types = {"watch": "text/html; charset=utf-8", "poster.png": "image/png"}
    return server


def running(manager, site, page="watch"):
    job = manager.add(site.url("clip.mp4"), page_url=site.url(page))
    manager._db.update(job, status="running")
    return manager.get(job)


async def test_the_pages_picture_is_fetched_kept_and_forgotten(manager, site, tmp_path):
    shared = pictures.Pictures(tmp_path / "p", network=True)
    job = running(manager, site)
    found = []
    shared.changed.connect(found.append)
    shared.want(job)
    await until(lambda: found == [job.id])
    assert shared.has(job) and shared.small(job).width() == pictures.SMALL_W
    assert [path for _, path, _ in site.requests] == ["/watch", "/poster.png"]
    file = tmp_path / "p" / f"{shared.key(job)}.jpg"
    assert file.is_file()
    shared.forget_except([job])
    assert file.is_file()
    shared.forget_except([])
    assert not file.exists()
    await shared.close()


@pytest.mark.parametrize("why", ["off", "held"])
async def test_no_site_is_asked_when_off_or_on_a_metered_hold(manager, site, tmp_path, why):
    shared = pictures.Pictures(tmp_path, network=why != "off")
    shared.hold(why == "held")
    job = running(manager, site)
    shared.want(job)
    await asyncio.sleep(0.1)
    assert not shared._tasks and not site.requests
    if why == "held":  # the hold ends: now it may ask
        shared.hold(False)
        shared.want(job)
        await until(lambda: shared.has(job))
    await shared.close()


async def test_the_window_holds_the_pictures_on_a_metered_connection(idle):
    idle.service.settings.pause_metered = True
    idle.network = SimpleNamespace(isMetered=lambda: True)
    idle.apply_metered()
    assert idle.pictures.held
    idle.network = SimpleNamespace(isMetered=lambda: False)
    idle.apply_metered()
    assert not idle.pictures.held


async def test_quitting_does_not_wait_for_a_slow_site(manager, site, tmp_path):
    site.files["slow"] = b"x" * pictures.PAGE_BYTES
    site.types["slow"] = "text/html"
    site.delay = 1.0
    shared = pictures.Pictures(tmp_path, network=True)
    shared.want(running(manager, site, "slow"))
    await until(lambda: site.requests)
    started = time.monotonic()
    await shared.close()
    assert time.monotonic() - started < 1 and not shared._tasks
    shared.want(running(manager, site))
    assert not shared._tasks  # nothing starts while quitting


async def test_oversized_pages_are_cut_and_oversized_pictures_refused(
    manager, site, tmp_path, monkeypatch
):
    monkeypatch.setattr(pictures, "PICTURE_BYTES", 100)
    shared = pictures.Pictures(tmp_path, network=True)
    job = running(manager, site)
    shared.want(job)
    await until(lambda: not shared._tasks)
    assert not shared.has(job)

    monkeypatch.setattr(pictures, "PICTURE_BYTES", 1_000_000)
    monkeypatch.setattr(pictures, "PAGE_BYTES", 100)
    site.files["late"] = b" " * 200_000 + site.files["watch"]  # named past the limit
    site.types["late"] = "text/html"
    job = running(manager, site, "late")
    shared.want(job)
    await until(lambda: not shared._tasks)
    assert not shared.has(job)
    await shared.close()


# --- the Now page


def test_now_page_with_nothing_one_and_many(idle, manager):
    idle.refresh()
    assert idle.now.title.text == "Nothing on yet"
    assert idle.now.deck.isHidden() and idle.now.scroll.isHidden()

    one = add(manager, "first_video.mp4", status="paused", size=100, downloaded=40)
    idle.refresh()
    assert idle.now.title.text == "first video"
    assert idle.now.main.text() == "Resume" and len(idle.now.film.shows) == 1

    two = add(manager, "second.mp4", status="running")
    add(manager, "third.mp4", status="failed", error="No luck")
    idle.refresh()
    assert [show.id for show in idle.now.film.shows][:2] == [two, one]  # running first
    assert idle.focus_id == one  # what was on stays on


def test_arrows_move_along_the_strip_and_focus_survives_a_refresh(idle, manager):
    jobs = [add(manager, f"{n}.mp4") for n in range(3)]
    idle.refresh()
    idle.focus_job(jobs[0])
    film = idle.now.film
    film.setFocus()
    press(film, Qt.Key.Key_Right)
    assert idle.focus_id == jobs[1] == film.current
    press(film, Qt.Key.Key_Right)
    press(film, Qt.Key.Key_Right)  # the end: it stays
    assert idle.focus_id == jobs[2]
    press(film, Qt.Key.Key_Left)
    add(manager, "new.mp4")
    idle.refresh()
    assert idle.focus_id == jobs[1] and idle.focusWidget() is film


@pytest.mark.parametrize("name", ["movie.mp4", "live.m3u8"])
def test_a_typed_link_offers_qualities_and_is_queued_as_its_kind(idle, manager, name):
    idle.quick_url.setText(DEAD + name)
    assert not idle.now.finder.isHidden() and idle.now.deck.isHidden()
    [choice] = [b for b in idle.now.quality.buttons() if b.property("quality") == 720]
    choice.click()
    idle.now.grab.click()
    [job] = manager.list()
    expected = link_kind(DEAD + name)
    assert job.max_height == 720 and (expected is None or job.kind == expected)
    assert idle.quick_url.text() == "" and idle.focus_id == job.id


def test_the_big_picture_and_the_list_swap(idle, manager):
    add(manager, "a.mp4")
    idle.refresh()
    idle.list_btn.click()
    assert idle.downloads.currentWidget() is idle.list_view and idle.focusWidget() is idle.table
    assert idle.focusWidget() not in idle.chip.values()
    assert not idle.backdrop.lit
    idle.toggle_list()
    assert idle.downloads.currentWidget() is idle.now and idle.backdrop.lit


def menu_of(window, where):
    window._popup(where)
    menu = window.findChildren(QMenu, options=Qt.FindChildOption.FindDirectChildrenOnly)[-1]
    texts = [a.text() for a in menu.actions()]
    menu.close()
    # Delete it now: left pending, it outlives its window and a later event loop segfaults.
    QApplication.sendPostedEvents(menu, QEvent.Type.DeferredDelete)
    return texts


SITE_ACTIONS = ("Pause/Resume selected", "Resume only this site", "Pause all except this site")


def test_site_actions_are_in_the_menus(idle, manager):
    job = add(manager, "a.mp4")
    idle.refresh()
    assert not idle.only_site_action.isEnabled()  # nothing picked, no site chosen
    idle.show_list(True)
    idle.select_job(job)
    assert idle.only_site_action.isEnabled() and idle.toggle_selected_action.isEnabled()
    for texts in (menu_of(idle, idle.pos()), [a.text() for a in idle.more.actions()]):
        assert set(SITE_ACTIONS) <= set(texts)


def test_a_narrow_window_keeps_the_side_buttons_in_the_menu(idle, manager):
    job = add(manager, "a.mp4")
    idle.refresh()
    assert "Show as a list" not in menu_of(idle, idle.pos())
    idle.resize(820, 620)
    QApplication.processEvents()
    idle.focus_job(job)
    assert {"Show as a list", "Pause all", "Speed"} <= set(menu_of(idle, idle.pos()))


def test_the_details_take_columns_from_a_narrow_table(idle):
    idle.show_list(True)
    assert not idle.table.isColumnHidden(1)
    idle.set_inspector_visible(True)
    assert idle.table.isColumnHidden(1)
    idle.set_inspector_visible(False)
    assert not idle.table.isColumnHidden(1)


# --- the library wall


def test_library_pages_keys_and_menu(idle, manager):
    for n in range(70):
        add(manager, f"{n:02}.zip", status="done")
    idle.show_page("history")
    page = idle.history
    assert len(page.wall.tiles) == 60
    page.load_more()
    page.load_more()
    assert len(page.wall.tiles) == 70

    wall = page.wall
    wall.setFocus()
    ids = [tile.id for tile in wall.tiles]
    chosen, menus = [], []
    wall.chosen.disconnect()
    wall.menu.disconnect()
    wall.chosen.connect(chosen.append)
    wall.menu.connect(lambda job_id, where: menus.append(job_id))
    press(wall, Qt.Key.Key_Right)
    assert wall.current == ids[1]
    press(wall, Qt.Key.Key_Down)
    assert wall.current != ids[1]
    press(wall, Qt.Key.Key_End)
    press(wall, Qt.Key.Key_Return)
    press(wall, Qt.Key.Key_Menu)
    assert chosen == menus == [ids[-1]]
    press(wall, Qt.Key.Key_Home)
    idle.refresh()
    assert len(wall.tiles) == 70 and wall.current == ids[0] and idle.focusWidget() is wall


# --- what keeps the pages fresh


def test_the_log_hears_what_happens(idle, manager, monkeypatch):
    idle.refresh()
    job = add(manager, "a.zip", status="running")
    idle.refresh()
    manager._db.update(job, status="done")
    idle.refresh()
    other = add(manager, "b.zip", status="running")
    idle.refresh()
    manager._db.update(other, status="failed", error="Broken")
    idle.refresh()
    lines = idle.sites_page._log_lines
    assert [line.split(": ", 1)[1] for line in lines] == [
        "started a.zip",
        "finished a.zip",
        "started b.zip",
        "failed b.zip (Broken)",
    ]


def test_a_busy_site_is_reported_once_and_each_site_on_its_own(idle, manager, monkeypatch):
    jobs = [add(manager, "a"), add(manager, "b"), manager.add("http://localhost:1/c")]
    idle.refresh()
    busy = {jobs[0], jobs[1]}
    monkeypatch.setattr(manager, "rate_limit_wait", lambda job: 5 if job.id in busy else 0)
    idle.refresh()
    idle.refresh()
    busy.add(jobs[2])
    idle.refresh()
    assert idle.sites_page._log_lines == [
        "127.0.0.1: site busy, trying again shortly",
        "localhost: site busy, trying again shortly",
    ]


def test_visible_pages_follow_the_queue(idle, manager):
    idle.show_page("sites")
    add(manager, "a.zip")
    idle.refresh()
    row = idle.sites_page.sites["127.0.0.1"]
    row.only.setFocus()
    add(manager, "b.zip")
    idle.refresh()
    assert idle.sites_page.sites["127.0.0.1"] is row and idle.focusWidget() is row.only
    assert row.counts.text() == "2 waiting"


def test_compress_drops_a_video_that_left_the_list(idle, manager, tmp_path):
    video = tmp_path / "v.mp4"
    video.write_bytes(b"0")
    job = add(manager, "v.mp4", status="done", path=str(video))
    idle.refresh()
    idle.show_page("compress")
    assert len(idle.compress_page.grid.tiles) == 1
    manager._db.delete(job)
    idle.refresh()
    assert idle.compress_page.grid.tiles == []


def test_the_percent_fits_in_the_lowest_window(idle, manager, qapp):
    job_id = add(manager, "a.mp4")
    manager._db.update(job_id, status="paused", size=1000, downloaded=610)
    idle.show()
    idle.refresh()
    idle.focus_job(job_id)
    for size in (idle.minimumSize(), QSize(820, 420), QSize(1280, 800)):
        idle.resize(size)
        qapp.processEvents()
        number = idle.now.percent
        assert number.isVisible() and number.height() >= number.sizeHint().height(), size
        assert idle.now.title.geometry().bottom() <= idle.now.state.geometry().top(), size
