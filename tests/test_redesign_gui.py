"""The dashboard: theme, sidebar pages, palette, batch add, drops, clipboard, queue events."""

# ruff: noqa: F401, F811  (pytest fixtures are imported by name)

import asyncio
from dataclasses import replace

from PySide6.QtCore import QMimeData, QUrl
from PySide6.QtWidgets import QApplication

from grabbit.app import theme
from grabbit.app import window as win
from grabbit.app.batch import BatchDialog
from grabbit.app.commands import CommandPalette
from grabbit.app.window import MainWindow
from grabbit.core.schedule import ScheduleRule
from grabbit.core.settings import Settings as CoreSettings
from tests.helpers import until
from tests.test_gui import qapp, service, settings, window  # the fixtures

DEAD = "http://127.0.0.1:1/"


def test_theme_resolves_and_styles():
    assert theme.resolve("dark") is theme.DARK
    assert theme.resolve("light") is theme.DARK
    assert theme.resolve("auto") is theme.DARK
    assert theme.DARK.accent in theme.stylesheet(theme.DARK)
    assert theme.status_color("running", theme.DARK) == theme.DARK.accent_ink


def test_theme_setting_is_applied(qapp, service):
    manager = service.manager
    manager.save_settings(replace(manager.settings, theme="light"))
    w = MainWindow(service)
    assert theme.current() is theme.DARK
    manager.save_settings(replace(manager.settings, theme="dark"))
    w.refresh()
    assert theme.current() is theme.DARK
    w.close()


def test_sidebar_has_eight_tabs_and_compact_responsive_mode(qapp, service):
    expected_tabs = (
        "overview",
        "downloads",
        "history",
        "playlists",
        "compress",
        "sites",
        "scheduler",
        "settings",
    )
    w = MainWindow(service)
    assert tuple(w.nav_button.keys()) == expected_tabs
    assert len(w.nav_button) == 8
    for tab in expected_tabs:
        assert tab in w.PAGES

    w.show()
    w.resize(560, 600)
    qapp.processEvents()
    assert w.sidebar_widget.width() <= 64
    assert w.sidebar_widget.property("compact") is True
    assert w.table.isColumnHidden(win.SIZE)
    assert w.table.isColumnHidden(win.ETA)
    w.close()


def test_hud_overlay_is_in_app_child_widget(qapp, service):
    w = MainWindow(service)
    assert w.hud_overlay.parent() is not None
    assert not w.hud_overlay.isWindow()
    w.close()


def test_sidebar_pages(qapp, service):
    service.manager.hold(True)
    w = MainWindow(service)
    for key, index in w.PAGES.items():
        w.show_page(key)
        assert w.pages.currentIndex() == index
    w.show_page("queue")
    assert w.chip["active"].isChecked()
    w.show_page("downloads")
    assert w.chip["all"].isChecked()
    w.close()


def test_palette_filters_and_runs(qapp, service):
    w = MainWindow(service)
    ran = []
    palette = CommandPalette(
        [("Pause all", lambda: ran.append(1)), ("Open settings", lambda: 0)], w
    )
    palette.search.setText("pau")
    assert palette.titles() == ["Pause all"]
    palette.run()
    assert ran == [1]
    titles = [t for t, _ in w.commands()]
    assert "Add many links" in titles and "Switch speed profile: Work" in titles
    w.close()


async def test_palette_switches_speed_profile(qapp, service):
    w = MainWindow(service)
    dict(w.commands())["Switch speed profile: Work"]()
    assert service.manager.settings.active_profile == "Work"
    assert "Work" in w.profile_box.currentText()
    w.profile_box.setCurrentIndex(w.profile_box.findData("Night"))
    w._profile_chosen(w.profile_box.currentIndex())
    assert service.manager.settings.active_profile == "Night"
    w.close()


def test_batch_dialog_finds_links_and_adds(qapp, service):
    service.manager.hold(True)
    dialog = BatchDialog(
        service, None, f"see {DEAD}a.zip, and ({DEAD}b.mp4)\nnot a link\n{DEAD}a.zip"
    )
    assert dialog.links() == [DEAD + "a.zip", DEAD + "b.mp4"]
    assert dialog.ok.text() == "Add 2 downloads"
    dialog.accept()
    assert len(service.jobs()) == 2
    empty = BatchDialog(service)
    assert not empty.ok.isEnabled()


def test_dropped_links(qapp):
    mime = QMimeData()
    mime.setUrls([QUrl("https://a.example/x.zip"), QUrl("file:///tmp/f.txt")])
    mime.setText("also https://b.example/y.mp4")
    assert MainWindow.dropped_links(mime) == ["https://a.example/x.zip", "https://b.example/y.mp4"]


def test_drop_opens_batch_dialog(qapp, service):
    w = MainWindow(service)
    w.open_batch("\n".join(["https://a.example/x.zip"]))
    [dialog] = w.findChildren(BatchDialog)
    assert dialog.links() == ["https://a.example/x.zip"]
    dialog.reject()
    w.close()


def test_clipboard_watch_offers_new_links(qapp, service):
    w = MainWindow(service)
    notices = []
    w.notify.connect(lambda title, text: notices.append(title))
    w.watch_action.trigger()
    assert service.settings.clipboard_watch
    QApplication.clipboard().setText("take https://files.example/big.zip please")
    w._clipboard_changed()
    w._clipboard_changed()  # the same copy is offered once
    assert notices == ["Download copied link?"]
    w.open_notified()
    [dialog] = w.findChildren(BatchDialog)
    assert dialog.links() == ["https://files.example/big.zip"]
    dialog.reject()
    w.watch_action.trigger()
    QApplication.clipboard().setText("https://files.example/other.zip")
    w._clipboard_changed()
    assert len(notices) == 1
    w.close()


async def test_queue_finish_actions(qapp, service, monkeypatch, tmp_path):
    w = MainWindow(service)
    told, opened, off = [], [], []
    w.notify.connect(lambda title, text: told.append(title))
    monkeypatch.setattr(w, "_open_path", lambda path, exists: opened.append(str(path)))
    monkeypatch.setattr(win.power, "shutdown", lambda: off.append(1) or True)
    w.perform_finish("notify")
    assert told == ["Queue finished"]
    w.perform_finish("open_folder")
    assert opened == [str(service.settings.folder)]
    w.perform_finish("none")
    w.perform_finish("shutdown")  # waits for the answer
    assert off == []
    w.shutdown_box.button(w.shutdown_box.StandardButton.Yes).click()
    assert off == [1]
    w.close()


async def test_finished_event_reaches_the_window(qapp, service, monkeypatch):
    w = MainWindow(service)
    got = []
    monkeypatch.setattr(w, "perform_finish", got.append)
    service.manager.save_settings(replace(service.manager.settings, on_queue_finish="notify"))
    watcher = asyncio.create_task(w.watch(interval=0.05))
    await asyncio.sleep(0.1)
    queue = [q for q in service.manager._queue.queue_subscribers]
    for q in queue:
        q.put_nowait(type("E", (), {"kind": "finished", "action": "notify"})())
    await until(lambda: got == ["notify"])
    watcher.cancel()
    w.close()


def test_scheduler_page_saves_rules_and_finish_action(qapp, service):
    w = MainWindow(service)
    page = w.scheduler
    page.editor.add_row()
    page.editor.add_row()
    page.table.removeRow(1)
    page.finish.setCurrentIndex(page.finish.findData("open_folder"))
    assert page.save()
    saved = service.manager.settings
    assert saved.schedule == [ScheduleRule("22:00", "07:00")]
    assert saved.on_queue_finish == "open_folder"
    page.table.cellWidget(0, 1).setText("nonsense")
    assert not page.save() and "nonsense" in page.editor.message.text()
    w.close()


def test_settings_page_edits_profiles_and_site_rules(qapp, service):
    w = MainWindow(service)
    page = w.settings_page
    page.profiles.load()
    page.rules.load()
    page.profiles.add_row()
    page.profiles.table.item(3, 0).setText("Hotel")
    page.profiles.table.cellWidget(3, 1).setValue(0.5)
    assert page.profiles.save()
    assert service.manager.settings.profile("Hotel").limit == 512 * 1024
    page.rules.load()
    page.rules.add_row()
    page.rules.table.item(0, 0).setText("*.example.com")
    page.rules.table.cellWidget(0, 3).setCurrentIndex(
        page.rules.table.cellWidget(0, 3).findData("Hotel")
    )
    page.rules.table.cellWidget(0, 4).setValue(4)
    assert page.rules.save()
    [rule] = service.manager.settings.site_rules
    assert (rule.host, rule.profile, rule.max_segments) == ("*.example.com", "Hotel", 4)
    w.close()


async def test_history_page_searches(qapp, service):
    w = MainWindow(service)
    for name, status in (("a.zip", "done"), ("b.mp4", "failed"), ("c.zip", "done")):
        service.manager.hold(True)
        job = service.add_download(DEAD + name)
        service.manager._db.update(job, status=status)
    page = w.history
    page.reload()
    assert page.table.rowCount() == 3
    page.search.setText("zip")
    assert page.table.rowCount() == 2
    page.status.setCurrentIndex(page.status.findData("failed"))
    assert page.table.rowCount() == 0
    w.close()


def test_tray_menu_switches_profile(qapp, service):
    from grabbit.app.tray import Tray

    w = MainWindow(service)
    tray = Tray(w, w.show)
    [menu] = [a.menu() for a in tray.menu.actions() if a.menu()]
    next(a for a in menu.actions() if a.text() == "Night").trigger()
    assert service.manager.settings.active_profile == "Night"
    assert [a.isChecked() for a in menu.actions()] == [False, False, True]
    tray.icon.hide()
    w.close()


def test_clipboard_ignores_own_copies_and_reoffers_after_a_minute(qapp, service, monkeypatch):
    from grabbit.app import window

    w = MainWindow(service)
    notices = []
    w.notify.connect(lambda title, text: notices.append(title))
    w.watch_action.trigger()
    assert service.settings.clipboard_watch
    link = "https://files.example/own.zip"
    w._own_copy = link  # what Copy link leaves behind
    QApplication.clipboard().setText(link)
    w._clipboard_changed()
    assert notices == []
    w._own_copy = None
    w._clipboard_changed()
    w._clipboard_changed()
    assert len(notices) == 1
    clock = window.time.monotonic() + window.CLIP_REOFFER + 1
    monkeypatch.setattr(window.time, "monotonic", lambda: clock)
    w._clipboard_changed()
    assert len(notices) == 2
    w.close()


async def test_compress_page_lists_and_compresses(qapp, service, tmp_path):
    import shutil

    import pytest

    from grabbit.app.pages import CompressPage

    from .media import AAC, AUDIO, ffmpeg

    if not shutil.which("ffmpeg"):
        pytest.skip("needs ffmpeg")
    service.manager.hold(True)
    clip = tmp_path / "clip.mp4"
    ffmpeg(
        tmp_path,
        *("-f", "lavfi", "-i", "testsrc2=size=320x240:rate=15:duration=2"),
        *AUDIO,
        *("-c:v", "libx264", "-preset", "ultrafast", "-b:v", "3M", "-pix_fmt", "yuv420p"),
        *AAC,
        str(clip),
    )
    job = service.add_download(DEAD + "clip.mp4")
    service.manager._db.update(job, status="done", path=str(clip), size=clip.stat().st_size)
    other = service.add_download(DEAD + "a.zip")
    service.manager._db.update(other, status="done")
    page = CompressPage(service)
    page.reload()
    assert page.table.rowCount() == 1
    assert page.table.item(0, 4).text() == "Not compressed"
    assert page.preset.currentData() == "balanced"
    page.select_all.click()
    page.start.click()
    assert page.table.item(0, 4).text().startswith("Queued")
    for _ in range(400):
        if not service.manager.compressing:
            break
        await asyncio.sleep(0.05)
    await asyncio.sleep(0.1)
    assert service.manager._db.get(job).compressed_from
    assert page.table.rowCount() == 0  # hidden once compressed
    page.hide_done.setChecked(False)
    assert page.table.item(0, 4).text().startswith("Compressed")
    page.deleteLater()
