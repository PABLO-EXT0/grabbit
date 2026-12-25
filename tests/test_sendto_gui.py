# ruff: noqa: F401, F811  (pytest fixtures are imported by name)
import os

from PySide6.QtWidgets import QApplication, QMessageBox

from grabbit.app import sendto
from grabbit.core import handoff
from tests.test_gui import qapp, service, settings, window  # the fixtures


def finished(window, tmp_path, name: str) -> int:
    path = tmp_path / name
    path.write_bytes(b"x" * 16)
    manager = window.service.manager
    manager.hold(True)
    job_id = manager.add(f"https://media.test/{name}", {}, str(tmp_path) + os.sep)
    with manager._db.transaction():
        manager._db.update(job_id, status="done", path=path, size=16, downloaded=16)
    return job_id


async def test_several_picked_in_the_library_go_to_the_apps_that_can_use_them(window, tmp_path):
    video = finished(window, tmp_path, "clip.mp4")
    song = finished(window, tmp_path, "song.m4a")
    window.refresh()
    window.show_page("history")
    library = window.history
    library.reload()
    assert library.send_btn.isHidden()

    library.pick_btn.setChecked(True)
    library.wall.chosen.emit(video)
    library.wall.chosen.emit(song)
    assert library.look is None  # picking does not open the closer look
    assert library.send_btn.text() == "Send to (2)"
    assert not library.send_btn.isHidden()
    menu = sendto.menu_for(library.picked_paths(), library)
    assert [action.text() for action in menu.actions()] == [
        "VidSize (1 of 2, videos only)",
        "Boxcar",
        "Cueform (1 of 2, music only)",
    ]

    library.pick_btn.setChecked(False)
    assert not library.wall.picked and library.send_btn.isHidden()


async def test_sending_starts_the_app_or_offers_to_get_it(window, tmp_path, monkeypatch):
    path = tmp_path / "song.mp3"
    path.write_bytes(b"x")
    sent = []
    monkeypatch.setattr(handoff, "send", lambda program, paths: sent.append((program, paths)))
    monkeypatch.setattr(handoff, "launcher", lambda app: tmp_path / app.key)
    sendto.menu_for([path], window).actions()[-1].trigger()
    assert sent == [(tmp_path / "cueform", [path])]

    monkeypatch.setattr(handoff, "launcher", lambda app: None)
    sendto.menu_for([path], window).actions()[-1].trigger()
    QApplication.processEvents()
    [box] = [b for b in window.findChildren(QMessageBox) if b.isVisible()]
    assert "Cueform" in box.text()
    assert "Get Cueform" in [button.text() for button in box.buttons()]
    box.close()
