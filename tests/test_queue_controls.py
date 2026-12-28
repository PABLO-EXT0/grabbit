"""Moving downloads in the line, and the controls for one site."""

import pytest
from PySide6.QtWidgets import QApplication

from grabbit.app.service import AppService, Settings
from grabbit.app.window import NAME, MainWindow
from grabbit.core.api import Manager


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
async def window(qapp, tmp_path):
    async with Manager(tmp_path / "jobs.db") as manager:
        manager.hold(True)
        window = MainWindow(AppService(manager, Settings(tmp_path / "gui.ini")))
        window.show()
        window.show_list(True)
        yield window
        window.close()


def add(window, *names):
    ids = [window.service.add_download(f"http://{name}.invalid/{name}.bin") for name in names]
    window.refresh()
    return ids


def line(window):
    """The downloads in the order they will start."""
    jobs = [j for j in window.service.jobs() if j.status in ("queued", "paused")]
    return [j.id for j in sorted(jobs, key=lambda j: (-j.priority, j.id))]


def listed(window):
    return [
        window._id(row)
        for row in range(window.table.rowCount())
        if not window.table.isRowHidden(row)
    ]


def pick(window, *ids):
    window.table.clearSelection()
    model = window.table.selectionModel()
    for row in range(window.table.rowCount()):
        if window._id(row) in ids:
            model.select(
                window.table.model().index(row, NAME),
                model.SelectionFlag.Select | model.SelectionFlag.Rows,
            )


async def test_several_downloads_move_together_and_the_list_shows_the_order(window):
    a, b, c, d, e = add(window, "a", "b", "c", "d", "e")
    assert listed(window) == [e, d, c, b, a]  # newest first until something is moved
    for where, expected in (
        ("up", [a, c, d, b, e]),
        ("top", [c, d, a, b, e]),
        ("down", [a, c, d, b, e]),
        ("bottom", [a, b, e, c, d]),
    ):
        pick(window, c, d)
        window._move_selected(where)
        assert line(window) == listed(window) == expected, where
        assert sorted(window._selected()) == [c, d]


async def test_a_new_download_joins_the_end_of_a_moved_line(window):
    a, b = add(window, "a", "b")
    pick(window, b)
    window._move_selected("top")
    (c,) = add(window, "c")
    assert line(window) == listed(window) == [b, a, c]
    assert len({j.priority for j in window.service.jobs()}) == 2


async def test_one_site_is_reordered_without_moving_the_others(window):
    one = window.service.add_download("http://one.invalid/1.bin")
    other = window.service.add_download("http://other.invalid/2.bin")
    two = window.service.add_download("http://one.invalid/3.bin")
    window.refresh()
    window._show_site("one.invalid")
    assert not window.site_tools.isHidden()
    pick(window, two)
    window._move_selected("up")
    assert line(window) == [two, other, one]


async def test_one_site_pauses_and_resumes(window):
    a, b = add(window, "a", "b")
    window._show_site("a.invalid")
    await window._do_pause_many(window._site_jobs("a.invalid", {"queued", "running"}))
    assert [window.service.manager.get(i).status for i in (a, b)] == ["paused", "queued"]
    window._resume_shown_site()
    assert window.service.manager.get(a).status == "queued"


async def test_the_page_itself_is_never_downloaded_as_the_video(window):
    manager = window.service.manager
    page = "https://videos.invalid/videos/one/"
    job_id = manager.add(page, page_url=page, needs_link=True)
    with pytest.raises(ValueError, match="instead of a video link"):
        manager.attach_link(job_id, page, {})
    assert manager.get(job_id).link_state == "need"
    manager.attach_link(job_id, "https://st1.videos.invalid/remote_control.php?file=x", {})
    assert manager.get(job_id).link_state == "have"
