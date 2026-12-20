"""The Smoked Obsidian Gold look (Direction A, dark-only): glass panels, gold glow, bar sheen."""

# ruff: noqa: F401, F811  (pytest fixtures are imported by name)

from PySide6.QtGui import QImage

from grabbit.app import theme
from grabbit.app import window as win
from grabbit.app.widgets import SpeedGraph
from tests.test_gui import qapp, service, settings, window  # the fixtures


def test_stylesheet_has_glass_panels_and_glow():
    assert theme.LIGHT is theme.DARK
    assert theme.THEMES == ("dark",)
    palette = theme.DARK
    sheet = theme.stylesheet(palette)
    compact_sheet = " ".join(sheet.split())
    assert "QWidget#root" in sheet and palette.glow in sheet
    assert f"QWidget#sidebar {{ background: {palette.glass};" in compact_sheet
    assert f"QWidget#header {{ background: {palette.glass};" in compact_sheet
    assert f"QFrame#glassCard {{ background: {palette.glass};" in compact_sheet
    assert f"QFrame#hudOverlay {{ background: {palette.glass_strong};" in compact_sheet
    assert palette.glass.startswith("rgba(") and palette.edge.startswith("rgba(")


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


def test_speed_graph_paints_head_when_moving(qapp):
    graph = SpeedGraph()
    graph.resize(200, 40)
    graph.push(1_000_000.0)
    image = QImage(200, 40, QImage.Format.Format_ARGB32)
    image.fill(0)
    graph.render(image)
    assert not image.isNull()


def test_window_root_is_the_glow_layer(window):
    assert window.centralWidget().objectName() == "root"
