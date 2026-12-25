from pathlib import Path

import pytest

from grabbit.core import handoff


@pytest.fixture
def registry(tmp_path, monkeypatch):
    folder = tmp_path / "vortexmc-apps"
    folder.mkdir()
    monkeypatch.setattr(handoff, "registry", lambda env=None: folder)
    return folder


def app(key: str) -> handoff.App:
    return next(a for a in handoff.APPS if a.key == key)


def test_each_app_takes_only_what_it_can_use():
    names = ["clip.MP4", "song.m4a", "notes.pdf", "radio.wma"]
    taken = {a.key: [n for n in names if a.accepts(Path(n))] for a in handoff.APPS}
    assert taken == {"vidsize": ["clip.MP4"], "boxcar": names, "cueform": ["song.m4a"]}


def test_launcher_reads_the_line_the_app_wrote(tmp_path, registry):
    program = tmp_path / "Box car"
    program.write_text("")
    (registry / "boxcar").write_text(f"{program}\n", encoding="utf-8")
    assert handoff.launcher(app("boxcar")) == program


@pytest.mark.parametrize("line", ["", "boxcar", "/nowhere/boxcar"])
def test_a_line_that_leads_nowhere_counts_as_not_installed(registry, line):
    (registry / "boxcar").write_text(line, encoding="utf-8")
    assert handoff.launcher(app("boxcar")) is None


def test_no_file_means_not_installed(registry):
    assert handoff.launcher(app("vidsize")) is None


def test_send_passes_whole_paths_as_arguments(tmp_path, monkeypatch):
    started = []
    monkeypatch.setattr(handoff, "start_detached", started.append)
    program, files = tmp_path / "boxcar", [tmp_path / "a b.mp4", tmp_path / "--x"]
    handoff.send(program, files)
    assert started == [[str(program), str(files[0]), str(files[1])]]
