"""The packaged build's entry point: which program a name starts."""

import importlib.util
from pathlib import Path

ENTRY = Path(__file__).resolve().parent.parent / "packaging" / "entry.py"


def _entry():
    spec = importlib.util.spec_from_file_location("entry", ENTRY)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)  # __name__ is not "__main__", so nothing runs
    return module


def test_names_pick_the_program():
    target = _entry().target
    assert target("Grabbit", []) == ("app", [])
    assert target("grabbit-host", ["x"]) == ("host", ["x"])
    assert target("Grabbit", ["--native-host", "x"]) == ("host", ["x"])
    assert target("yt-dlp", ["-J", "https://a.test/"]) == ("ytdlp", ["-J", "https://a.test/"])
    assert target("YT-DLP", []) == ("ytdlp", [])
