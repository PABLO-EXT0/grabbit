"""The Waiting page's filters, selection and what can be done with several downloads."""

# ruff: noqa: F401, F811  (pytest fixtures are imported by name)

import asyncio

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest

from tests.test_big_screen import add, idle, manager
from tests.test_gui import qapp, settings
from tests.test_waiting_scroll import item

SITES = ("one.invalid", "two.invalid")


@pytest.fixture
def waiting(qapp, idle, manager):
    jobs = [manager.add(f"http://{SITES[n % 2]}/clip_{n}.mp4") for n in range(8)]
    idle.refresh()
    idle.now.go(0)
    qapp.processEvents()
    return idle, jobs, idle.now.line


def shown(line):
    return [job.id for job, _ in line.rows]


def order(window):
    return [job.id for job in window.now.course.line]


async def settle(qapp):
    for _ in range(20):
        qapp.processEvents()
        await asyncio.sleep(0.01)


def test_one_sites_downloads_can_be_shown_alone(waiting):
    window, jobs, line = waiting
    assert line.sites == [{"host": SITES[0], "count": 4}, {"host": SITES[1], "count": 4}]
    line.pick(jobs[0], False)
    line.pick(jobs[1], False)
    line.showSite(SITES[1])
    assert shown(line) == jobs[1::2]
    assert line.picked == {jobs[1]}  # nothing hidden stays selected


def test_a_run_of_rows_is_selected_at_once(waiting):
    _window, jobs, line = waiting
    line.pick(jobs[2], False)
    line.pick(jobs[5], True)
    assert line.chosen() == jobs[2:6]
    line.pick(jobs[3], False)
    assert line.chosen() == [jobs[2], jobs[4], jobs[5]]


async def test_selected_downloads_move_pause_and_resume(qapp, waiting, manager):
    window, jobs, line = waiting
    line.pick(jobs[5], False)
    line.pick(jobs[6], False)
    window.now.river.bulk("top")
    assert order(window)[:3] == [jobs[5], jobs[6], jobs[0]]
    window.now.river.bulk("down")
    assert order(window)[:3] == [jobs[0], jobs[5], jobs[6]]
    window.now.river.bulk("pause")
    await settle(qapp)
    assert [manager.get(i).status for i in (jobs[5], jobs[6])] == ["paused", "paused"]
    assert line.picked == {jobs[5], jobs[6]} and line.resumable == 2 and line.movable == 0
    window.now.river.bulk("resume")
    assert {manager.get(i).status for i in jobs} == {"queued"}


async def test_one_site_is_paused_resumed_or_run_alone(qapp, waiting, manager):
    window, jobs, _line = waiting

    def statuses(part):
        return {manager.get(i).status for i in part}

    window.now.river.siteWide("pause", SITES[0])
    await settle(qapp)
    assert statuses(jobs[0::2]) == {"paused"} and statuses(jobs[1::2]) == {"queued"}
    window.now.river.siteWide("only", SITES[0])
    await settle(qapp)
    assert statuses(jobs[0::2]) == {"queued"} and statuses(jobs[1::2]) == {"paused"}
    window.now.river.siteWide("resume", SITES[1])
    assert statuses(jobs) == {"queued"}


def test_dragging_a_selected_row_takes_the_others_with_it(waiting):
    window, jobs, line = waiting
    line.pick(jobs[1], False)
    line.pick(jobs[3], False)
    window.now.river.move(jobs[1], 5)
    assert order(window) == [jobs[n] for n in (0, 2, 4, 5, 1, 3, 6, 7)]
    window.now.river.move(jobs[3], 0)
    assert order(window) == [jobs[n] for n in (1, 3, 0, 2, 4, 5, 6, 7)]


def test_a_row_can_be_dragged_within_one_sites_list(qapp, waiting):
    window, jobs, line = waiting
    line.showSite(SITES[0])
    qapp.processEvents()
    listing = item(window, "waitingList")
    listing.forceLayout()
    high = listing.property("contentHeight") / len(line.rows)
    glass = window.now.glass

    def at(row: int) -> QPoint:
        corner = listing.mapToScene(listing.boundingRect().topLeft())
        return QPoint(int(corner.x() + 200), int(corner.y() + (row + 0.5) * high))

    left, none = Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier
    QTest.mousePress(glass, left, none, at(0))
    for step in range(1, 11):
        QTest.mouseMove(glass, QPoint(at(0).x(), at(0).y() + int(2 * high * step / 10)))
        qapp.processEvents()
    QTest.mouseRelease(glass, left, none, at(2))
    qapp.processEvents()
    assert shown(line) == [jobs[2], jobs[4], jobs[0], jobs[6]]


def test_the_toolbar_is_there_before_anything_is_selected(qapp, waiting):
    window, jobs, line = waiting
    assert item(window, "selectAll").isVisible()
    assert not item(window, "bulkPause").isVisible()
    line.pick(jobs[0], False)
    qapp.processEvents()
    assert item(window, "bulkPause").isVisible()
