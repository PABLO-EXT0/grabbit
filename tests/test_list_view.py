"""The list view's progress bars: the sheen on running ones, nothing drawn at zero."""

# ruff: noqa: F401, F811  (pytest fixtures are imported by name)

from PySide6.QtGui import QImage

from grabbit.app import theme
from grabbit.app import window as win
from tests.test_gui import qapp, service, settings, window  # the fixtures


def test_running_bar_animates_and_others_stop(qapp):
    bar = win._Bar()
    bar.setRange(0, win.STEPS)
    bar.set_state("running")
    assert bar in win._sheen_bars and win._sheen_timer.isActive()
    bar.set_state("done")
    assert bar not in win._sheen_bars
    bar.set_state("paused")
    assert bar not in win._sheen_bars


def test_bars_paint_in_every_state(qapp):
    for state in ("queued", "running", "done", "paused", "failed"):
        for maximum in (0, win.STEPS):
            bar = win._Bar()
            bar.resize(240, 6)
            bar.setRange(0, maximum)
            bar.setValue(win.STEPS // 3)
            bar.set_state(state)
            image = QImage(240, 6, QImage.Format.Format_ARGB32)
            image.fill(0)
            bar.render(image)
            assert not image.isNull()


def test_an_empty_bar_draws_only_its_track(qapp):
    def pixels(value):
        bar = win._Bar()
        bar.resize(240, 6)
        bar.setRange(0, win.STEPS)
        bar.setValue(value)
        bar.set_state("queued")
        image = QImage(240, 6, QImage.Format.Format_ARGB32)
        image.fill(0)
        bar.render(image)
        return image.pixelColor(3, 3).name()

    assert pixels(0) == theme.current().elevated.lower()
    assert pixels(win.STEPS // 2) == theme.current().accent.lower()
