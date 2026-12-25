"""The River look: the theme choice, colours that follow it, and a library that rests."""

# ruff: noqa: F401, F811  (pytest fixtures are imported by name)

import json
import re
from dataclasses import fields, replace
from pathlib import Path

import pytest
from PySide6.QtGui import QPalette

from grabbit.app import theme
from grabbit.app.dialogs import GeneralForm, SettingsDialog
from grabbit.app.pageui import Tile
from grabbit.app.window import MainWindow
from grabbit.core.settings import Settings as CoreSettings
from tests.test_gui import qapp, service, settings, window  # the fixtures

APP = Path(theme.__file__).parent


@pytest.fixture(autouse=True)
def system_theme(qapp):
    yield
    theme.set_mode("auto")


def test_tokens_are_the_colours_of_the_app():
    tokens = json.loads((APP.parents[1] / "design" / "tokens.json").read_text("utf-8"))
    for palette in (theme.DAY, theme.NIGHT):
        ours = {f.name.replace("_", ""): getattr(palette, f.name) for f in fields(palette)}
        ours.pop("name")
        theirs = {k.lower(): v for k, v in tokens["color"][palette.name].items()}
        assert theirs == ours
    assert [(n, t["ink"]) for n, t in tokens["ink"].items()] == list(theme.INKS)


@pytest.mark.parametrize("saved", ["auto", "light", "dark"])
def test_the_app_is_dark_whatever_was_saved_or_the_system_says(qapp, service, saved):
    service.manager.save_settings(replace(service.manager.settings, theme=saved))
    w = MainWindow(service)
    w.refresh()
    assert theme.current() is theme.NIGHT
    assert qapp.styleSheet() == theme.stylesheet(theme.NIGHT)
    assert not hasattr(w.settings_page.general, "theme")
    w.quit()


def test_an_old_dark_only_setting_follows_the_system(qapp, service):
    # Versions with one look wrote "dark" for everybody; a choice made since then is marked.
    assert CoreSettings.from_json('{"theme": "dark"}').theme == "auto"
    assert CoreSettings.from_json('{"theme": "sepia"}').theme == "auto"
    chosen = replace(service.manager.settings, theme="dark")
    assert CoreSettings.from_json(chosen.to_json()).theme == "dark"


def test_words_with_a_meaning_change_colour_with_the_theme(qapp, service):
    w = MainWindow(service)
    label = w.settings_page.rules.message
    theme.set_tone(label, "danger")
    w.sites_page.append_log("a.test: failed (403)")
    for mode, palette in (("light", theme.NIGHT), ("dark", theme.NIGHT)):
        service.manager.save_settings(replace(service.manager.settings, theme=mode))
        w.refresh()
        label.ensurePolished()
        assert label.palette().color(QPalette.ColorRole.WindowText).name().upper() == palette.danger
        page = w.sites_page.log_view.document().toHtml().upper()
        assert palette.danger in page and page.count("FAILED (403)") == 1
    w.quit()


def test_no_colour_of_its_own_outside_the_theme():
    """A fixed dark or white would vanish in the other theme."""
    for name in (
        "batch commands compress_page dialogs library_page pages pageui playlist_dialog"
        " playlists_page schedule_page settings_page sites_page tray widgets"
    ).split():
        source = (APP / f"{name}.py").read_text("utf-8")
        assert not re.findall(r"#[0-9A-Fa-f]{6}\b|QColor\(255|rgba\(", source), name


def test_the_library_rests_when_nobody_looks(qapp, service, monkeypatch):
    w = MainWindow(service)
    wall = w.history.wall
    monkeypatch.setattr(theme, "still", lambda: False)
    w.show()
    w.show_page("history")
    wall.show()
    wall.touch()
    assert wall._timer.isActive()

    def settle():
        for _ in range(400):
            wall._last.restart()
            if not wall._timer.isActive():
                return True
            wall._pace *= 0.9  # time passes quicker here
            wall._tick()
        return False

    wall._touched -= 1000  # idle for long
    assert not wall.awake() and settle()
    wall.touch()
    assert wall._timer.isActive()
    w.show_page("downloads")
    assert not wall._timer.isActive()  # another page
    w.show_page("history")
    wall.touch()
    monkeypatch.setattr(theme, "still", lambda: True)
    assert not wall.awake() and settle()  # less motion asked for
    w.quit()
