"""The river: what it says, the waiting line, the hands' orders, and that its drawing loads."""

# ruff: noqa: F401, F811  (pytest fixtures are imported by name)

import asyncio
import hashlib
from dataclasses import replace
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QCoreApplication
from PySide6.QtQml import QQmlExpression, qmlContext
from PySide6.QtQuick import QSGRendererInterface
from PySide6.QtTest import QTest

from grabbit import __version__
from grabbit.app import stage, theme
from grabbit.app.river import bridge, course
from grabbit.core.db import Segment
from grabbit.core.queue import Event
from tests.test_big_screen import DEAD, add, idle, manager
from tests.test_gui import qapp, settings

MB = 1024 * 1024
SHADERS = bridge.QML.with_name("shaders")


def ids(rows) -> list[int]:
    return [row["id"] for row in rows]


def line(window) -> list[int]:
    return [job.id for job in window.now.course.line]


# --- the words


@pytest.mark.parametrize(
    "seconds, text",
    [
        (None, ""),
        (4.4, "4 s left"),
        (90, "2 min left"),
        (3700, "1 h 2 min left"),
        (86400 * 4, "4 days left"),
        (1e9, ""),  # nobody waits 30 years
    ],
)
def test_time_left(seconds, text):
    assert course.left_text(seconds) == text


def test_a_running_download_and_no_internet(idle, manager):
    job = add(manager, "a_b.mp4", status="running", size=100 * MB, downloaded=10 * MB)
    manager._db.save_segments(job, [Segment(0, 50 * MB, 10 * MB), Segment(50 * MB, 100 * MB, 0)])
    idle.events[job] = Event(job, "running", 25 * MB, 100 * MB, 5 * MB, 15.0)
    idle.refresh()
    [run] = idle.now.state["run"]
    assert (run["title"], run["percent"], run["leftText"]) == ("a b", "25", "15 s left")
    assert idle.now.state["number"].startswith("5") and idle.now.state["numberUnit"] == "MiB/s"
    assert "5" in run["speedText"] and len(run["parts"]) > 0

    idle.now.course.online = False
    state = idle.now.course.state(manager.list(), idle.events)
    [run] = state["run"]
    assert (run["speedText"], run["leftText"]) == ("Not connected", "")
    assert not state["online"] and state["number"].startswith("0")


def test_an_unknown_size_has_no_percent(idle, manager):
    job = add(manager, "a.mp4", status="running", downloaded=3 * MB)
    idle.events[job] = Event(job, "running", 3 * MB, None, MB, None)
    idle.refresh()
    [run] = idle.now.state["run"]
    assert (run["share"], run["percent"], run["leftText"]) == (None, "", "")


def test_a_finished_download_leaves_by_the_library_and_a_removed_one_does_not(idle, manager):
    done, gone = add(manager, "a.mp4", status="running"), add(manager, "b.mp4", status="running")
    idle.refresh()
    idle.now.river.shown([done, gone])
    manager._db.update(done, status="done")
    manager._db.delete(gone)
    idle.refresh()
    assert idle.now.state["left"] == {str(done): "done", str(gone): "removed"}


def test_why_nothing_runs(idle, manager):
    now = idle.now.course
    add(manager, "a.mp4")
    now.metered = True
    assert "metered" in now.state(manager.list(), {})["nothing"]
    now.online = False
    assert "No internet" in now.state(manager.list(), {})["nothing"]


def test_a_site_that_asked_for_a_break(idle, manager, monkeypatch):
    add(manager, "a.mp4")
    monkeypatch.setattr(manager, "rate_limit_wait", lambda job: 12.0)
    idle.refresh()
    state = idle.now.state
    assert list(state["breaks"].values()) == [12.0]
    assert state["shelf"][0]["why"] == "The site asked for a break, back in 12 s"


# --- the waiting line


def test_moving_in_line_keeps_the_others_in_order(idle, manager):
    jobs = [add(manager, f"{n}.mp4") for n in range(5)]
    idle.refresh()
    assert line(idle) == jobs
    idle.now.river.move(jobs[3], 1)
    assert line(idle) == [jobs[0], jobs[3], jobs[1], jobs[2], jobs[4]]
    idle.now.river.move(jobs[0], 4)
    assert line(idle) == [jobs[3], jobs[1], jobs[2], jobs[4], jobs[0]]
    idle.now.river.move(999, 0)  # gone in the meantime
    manager.go_first(jobs[4])
    idle.refresh()
    assert line(idle)[0] == jobs[4]


def test_shuffle_from_the_waiting_list(idle, manager, monkeypatch):
    jobs = [add(manager, f"{n}.mp4") for n in range(4)]
    idle.refresh()
    monkeypatch.setattr("random.shuffle", list.reverse)
    idle.now.river.shuffle()
    assert line(idle) == jobs[::-1]


def test_line_up_leaves_a_started_one_alone(manager):
    jobs = [add(manager, f"{n}.mp4") for n in range(3)]
    manager._db.update(jobs[2], status="running")
    manager.line_up([jobs[2], jobs[1]])
    assert manager.get(jobs[2]).priority == 0 < manager.get(jobs[1]).priority


def test_the_waiting_list_searches_and_tells(idle, manager):
    stopped = add(manager, "halted.mp4", status="failed", error="No luck")
    jobs = [add(manager, f"episode_{n}.mp4", size=MB) for n in range(30)]
    idle.refresh()
    rows = idle.now.line
    role = {bytes(name).decode(): key for key, name in rows.roleNames().items()}

    def value(row, name):
        return rows.data(rows.index(row, 0), role[name])

    assert rows.rowCount() == 31
    assert [value(0, k) for k in ("job", "act", "sub")] == [stopped, "Try again", "No luck"]
    assert [value(1, k) for k in ("job", "act", "number")] == [jobs[0], "Go first", "1"]
    rows.find("Episode 17")
    assert rows.rowCount() == 1 and value(0, "job") == jobs[17] and value(0, "number") == "18"
    assert rows.rowOf(jobs[17]) == 0 and rows.rowOf(jobs[1]) == -1
    rows.find("")
    assert rows.rowCount() == 31


# --- speed


def test_the_banks_set_the_limit(idle, manager):
    river = idle.now.river
    river.limit(3 * MB, "", True)
    assert manager.speed_limit == 3 * MB
    idle.refresh()
    assert "3" in idle.now.state["limitText"]
    river.pace("half")
    assert manager.speed_limit == 5 * MB and manager.settings.speed_preset == "half"
    river.pace("full")
    assert manager.speed_limit == 0


def test_a_limit_for_one_download(idle, manager):
    job = add(manager, "a.mp4", status="running")
    idle.now.river.cap(job, 2 * MB)
    assert manager.job_limit(job) == 2 * MB
    idle.refresh()
    [run] = idle.now.state["run"]
    assert run["cap"] == 2 * MB and run["capText"].startswith("max 2")
    idle.now.river.cap(job, 0)
    assert manager.job_limit(job) == 0
    idle.now.river.cap(999, MB)  # gone in the meantime


# --- the drawing


def test_the_shaders_are_baked():
    listed = (SHADERS / "SOURCES.sha256").read_text().split("\n")
    known = {name: digest for digest, name in (line.split() for line in listed if line)}
    sources = [p for p in SHADERS.iterdir() if p.suffix in (".vert", ".frag")]
    assert {p.name for p in sources} == set(known)
    for path in sources:
        text = path.read_bytes().replace(b"\r\n", b"\n")  # as git gives it on Windows
        assert hashlib.sha256(text).hexdigest() == known[path.name], "run scripts/build_shaders.sh"
        assert path.with_name(path.name + ".qsb").is_file()


async def test_every_place_draws_without_a_graphics_card(qapp, idle, manager):
    names = ("running", "running", "paused", "failed", "queued", "queued")
    jobs = [
        add(manager, f"{n}.mp4", status=status, size=100 * MB, downloaded=n * 9 * MB)
        for n, status in enumerate(names)
    ]
    idle.refresh()
    glass = idle.now.glass
    software = QSGRendererInterface.GraphicsApi.Software
    assert glass.quickWindow().rendererInterface().graphicsApi() == software
    # offscreen there is no active application, so nothing would move
    idle.now.river.awake = True

    async def picture():
        for _ in range(25):  # Qt's own timers
            qapp.processEvents()
            await asyncio.sleep(0.01)
        image = glass.grabFramebuffer()
        colours = {
            image.pixelColor(x, y).name() for x in range(0, 1200, 7) for y in range(90, 600, 7)
        }
        return len(colours)

    assert await picture() > 20
    idle.focus_job(jobs[0])
    assert await picture() > 20
    idle.now.look_at(0)
    idle.quick_url.setText(DEAD + "film.mp4")
    assert await picture() > 20
    idle.quick_url.clear()
    idle.now.go(0)
    assert await picture() > 5
    assert idle.now.warnings == []


def test_it_stands_still_when_nobody_looks(idle, manager):
    idle.now.river.awake = True
    idle.hide()
    assert not idle.now.river.awake


def test_a_start_that_a_driver_did_not_survive_goes_without(qapp, settings, monkeypatch):
    monkeypatch.setattr(stage.choose_graphics, "alive", None, raising=False)
    monkeypatch.setattr(stage, "_opengl_works", lambda: True)
    monkeypatch.setattr(stage.QGuiApplication, "platformName", lambda: "xcb")
    monkeypatch.delenv(stage.SWITCH, raising=False)
    assert stage.choose_graphics(settings.store)
    stage.choose_graphics.alive = None
    settings.store.setValue(stage.STARTING, __version__)
    assert not stage.choose_graphics(settings.store)
    stage.choose_graphics.alive = None
    settings.store.setValue(stage.STARTING, "0.0.1")  # an older version's trouble
    assert stage.choose_graphics(settings.store)


def water(idle, code: str):
    root = idle.now.glass.rootObject()
    value, _undefined = QQmlExpression(qmlContext(root), root, code).evaluate()
    return value


def frames(idle, seconds: float, count: int) -> None:
    """Hand the drawing's own judge `count` frames that each took `seconds`."""
    water(idle, f"for (let i = 0; i < {count}; i++) {{ World.frame(0.05); pace_({seconds}); }}")


@pytest.fixture
def flowing(idle, monkeypatch):
    monkeypatch.delenv(stage.SWITCH, raising=False)
    idle.refresh()  # the drawing needs a state before its clock runs
    idle.now.river.gpu = True
    idle.now._calm.stop()
    idle.now.river.judged = True
    water(idle, "for (let i = 0; i < 60; i++) World.frame(0.05)")
    return idle


def test_a_hitch_does_not_blur_the_water(flowing):
    for _ in range(10):
        frames(flowing, 2.0, 1)  # the window was busy or asleep
        frames(flowing, 0.016, 60)
    assert water(flowing, "sharpness") == 1


def test_a_slow_card_gets_less_to_draw_and_gets_it_back(flowing):
    frames(flowing, 0.06, 60)
    assert water(flowing, "sharpness") < 1 and flowing.now.river.gpu
    frames(flowing, 0.016, 1000)
    assert water(flowing, "sharpness") == 1


def test_a_window_behind_a_dialog_does_not_cost_the_water_its_detail(flowing):
    now = flowing.now
    now.cover(True)  # the torrent picker opens
    frames(flowing, 0.2, 400)
    assert water(flowing, "sharpness") == 1 and now.river.gpu
    now._judge()  # still covered
    assert not now.river.judged
    now.cover(False)
    assert not now.river.judged  # it settles first
    now._judge()
    assert now.river.judged


def test_the_water_comes_back_sharp(flowing):
    flowing.now.river.awake = True
    frames(flowing, 0.06, 400)
    flowing.now._revive()
    assert flowing.now.river.gpu and water(flowing, "sharpness") == 1


def test_running_water_is_tried_again_after_the_still_picture(flowing):
    now = flowing.now
    now.river.awake = True
    frames(flowing, 0.06, 400)
    assert not now.river.gpu and now._retry.isActive()
    assert now._retry.interval() == stage.RETRY_MS
    now._revive()
    assert now.river.gpu
    frames(flowing, 0.06, 400)  # still too slow: the next pause is longer
    assert not now.river.gpu and now._retry.interval() == 2 * stage.RETRY_MS


def test_a_failed_shader_is_not_tried_again(flowing):
    flowing.now.river.awake = True
    flowing.now._on_broken("no")
    flowing.now._revive()
    assert not flowing.now.river.gpu


def test_a_slash_leads_to_the_link_field(qapp, idle):
    idle.activateWindow()
    for widget in (idle.now.glass, idle.shore.tune):
        widget.setFocus()
        qapp.processEvents()
        QTest.keyClick(widget, "/")
        assert idle.focusWidget() is idle.quick_url and idle.quick_url.text() == ""


def test_the_list_takes_over_when_the_river_cannot_be_drawn(idle):
    idle.now.trouble.emit("No.")
    assert idle.downloads.currentWidget() is idle.list_view


def test_nothing_runs_because_the_site_turns_downloads_away(idle, manager, monkeypatch):
    now = idle.now.course
    add(manager, "a.mp4")
    monkeypatch.setattr(manager, "rate_limit_wait", lambda job: 480.0)
    told = now.state(manager.list(), {})["nothing"]
    assert told.endswith("is turning downloads away. Grabbit tries again in 8 min.")


@pytest.mark.parametrize("silence, told", [(5.0, False), (600.0, True)])
def test_nothing_runs_because_the_browser_is_silent(idle, manager, monkeypatch, silence, told):
    now = idle.now.course
    manager.add(DEAD + "watch", None, needs_link=True)
    monkeypatch.setattr(manager, "browser_silence", lambda: silence)
    assert ("stopped sending links" in now.state(manager.list(), {})["nothing"]) is told
