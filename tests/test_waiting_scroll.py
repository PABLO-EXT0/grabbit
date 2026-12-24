"""The waiting list stays where it was scrolled to, and its scroll bar is there to take."""

# ruff: noqa: F401, F811  (pytest fixtures are imported by name)

import asyncio

import pytest
from PySide6.QtCore import Q_ARG, Q_RETURN_ARG, QMetaObject, QPoint, Qt
from PySide6.QtQuick import QQuickItem
from PySide6.QtTest import QTest

from tests.test_big_screen import add, idle, manager
from tests.test_gui import qapp, settings

COUNT = 400


def item(window, name) -> QQuickItem:
    found = window.now.glass.rootObject().findChild(QQuickItem, name)
    assert found is not None, name
    return found


def scrolled(listing) -> float:
    """How far down the list is, in pixels."""
    listing.forceLayout()
    return listing.property("contentY") - listing.property("originY")


def scroll(listing, to: float) -> None:
    listing.forceLayout()
    listing.setProperty("contentY", listing.property("originY") + to)


@pytest.fixture
def waiting(qapp, idle, manager):
    jobs = [add(manager, f"clip_{n}.mp4") for n in range(COUNT)]
    idle.refresh()
    idle.now.go(0)
    qapp.processEvents()
    return idle, jobs, item(idle, "waitingList")


@pytest.mark.parametrize("words", ["", "clip 1"])
async def test_go_first_leaves_the_list_where_it_was(qapp, waiting, words):
    window, _jobs, listing = waiting
    window.now.line.find(words)
    qapp.processEvents()
    scroll(listing, 3000)
    row = 70
    index = window.now.line.index(row, 0)
    chosen = window.now.line.data(index, Qt.ItemDataRole.UserRole + 1)
    window.now.river.first(chosen)
    for _ in range(100):
        qapp.processEvents()
        await asyncio.sleep(0.01)
        if window.now.line.rowOf(chosen) == 0:
            break
    qapp.processEvents()  # the list is put back a moment after the new order
    assert window.now.line.rowOf(chosen) == 0
    assert scrolled(listing) == pytest.approx(3000)


def test_removing_and_shuffling_leave_the_list_where_it_was(qapp, waiting, monkeypatch):
    window, jobs, listing = waiting
    scroll(listing, 3000)
    window.now.river.remove(jobs[80])
    qapp.processEvents()
    assert scrolled(listing) == pytest.approx(3000)
    monkeypatch.setattr("random.shuffle", list.reverse)
    window.now.river.shuffle()
    qapp.processEvents()
    assert scrolled(listing) == pytest.approx(3000)


def top_job(listing) -> int:
    listing.forceLayout()
    y = listing.property("contentY") + 2
    found = QMetaObject.invokeMethod(
        listing, "indexAt", Q_RETURN_ARG(int), Q_ARG(float, 10.0), Q_ARG(float, y)
    )
    return found


async def test_a_download_leaving_above_does_not_move_what_is_read(qapp, waiting, manager):
    window, jobs, listing = waiting
    scroll(listing, 3000)
    line = window.now.line
    before = line.data(line.index(top_job(listing), 0), Qt.ItemDataRole.UserRole + 1)
    manager._db.update(jobs[0], status="done")  # the first of the line leaves it
    window.refresh()
    qapp.processEvents()
    after = line.data(line.index(top_job(listing), 0), Qt.ItemDataRole.UserRole + 1)
    assert after == before


async def test_a_new_one_arriving_does_not_move_the_list(qapp, waiting, manager):
    window, _jobs, listing = waiting
    scroll(listing, 3000)
    add(manager, "newest.mp4")
    window.refresh()
    qapp.processEvents()
    assert scrolled(listing) == pytest.approx(3000)


def test_searching_starts_from_the_top(qapp, waiting):
    window, _jobs, listing = waiting
    scroll(listing, 3000)
    find = item(window, "waitingSearch")
    find.setProperty("text", "clip 2")
    qapp.processEvents()
    assert scrolled(listing) == pytest.approx(0)


def test_the_scroll_bar_stays_and_can_be_dragged(qapp, waiting):
    window, _jobs, listing = waiting
    bar, thumb = item(window, "waitingBar"), item(window, "waitingThumb")
    assert bar.isVisible() and thumb.isVisible() and thumb.opacity() > 0.3
    height = thumb.height()
    glass = window.now.glass

    def at(y: float) -> QPoint:
        point = bar.mapToScene(bar.boundingRect().topLeft())
        return QPoint(int(point.x() + bar.width() / 2), int(point.y() + y))

    left = Qt.MouseButton.LeftButton
    none = Qt.KeyboardModifier.NoModifier
    QTest.mousePress(glass, left, none, at(height / 2))
    QTest.mouseMove(glass, at(bar.height() + 50))
    qapp.processEvents()
    QTest.mouseRelease(glass, left, none, at(bar.height() + 50))
    qapp.processEvents()
    end = listing.property("contentHeight") - listing.height()
    assert scrolled(listing) == pytest.approx(end, abs=1)
    assert thumb.height() == height
    assert thumb.y() == pytest.approx(bar.height() - height, abs=1)
    window.now.line.find("clip 399")  # one row: nothing to scroll
    qapp.processEvents()
    assert not bar.isVisible()
