"""Fetching ffmpeg and Deno: checked, whole or not at all, and once for all who wait."""

import asyncio
import hashlib
import io
import re
import zipfile
from pathlib import Path

import pytest

from grabbit.core import osutil, toolbox
from grabbit.core.streams import mux
from grabbit.core.streams.base import StreamError
from grabbit.core.toolbox import TOOLS, Tool, Toolbox, ToolError
from tests.helpers import until
from tests.test_update import plain


@pytest.fixture(autouse=True)
def tools(monkeypatch, tmp_path):
    """The tools folder; the computer running the tests has none of these programs."""
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setattr(osutil, "WINDOWS", True)
    monkeypatch.setattr(osutil.shutil, "which", lambda name: None)
    return tmp_path / "Grabbit" / "tools"


def published(server, programs=("ffmpeg.exe", "ffprobe.exe"), content=b"new") -> Tool:
    packed = io.BytesIO()
    with zipfile.ZipFile(packed, "w") as zipped:
        zipped.writestr("build/README.txt", "hello")
        for program in programs:
            zipped.writestr(f"build/bin/{program}", content)
    server.files["tool.zip"] = packed.getvalue()
    digest = hashlib.sha256(packed.getvalue()).hexdigest()
    return Tool("ffmpeg", server.url("tool.zip"), digest, ("ffmpeg.exe", "ffprobe.exe"))


def fetches(server) -> int:
    return sum(path == "/tool.zip" for _, path, _ in server.requests)


async def test_a_missing_tool_is_fetched_once_for_all_who_wait(file_server, tools):
    box, said = Toolbox((published(file_server),), plain), []
    box.enable(said.append)
    await asyncio.gather(*(box.ensure("ffmpeg") for _ in range(3)))
    assert sorted(p.name for p in tools.iterdir()) == [
        "ffmpeg.exe", "ffmpeg.sha256", "ffprobe.exe"
    ]  # fmt: skip
    assert osutil.find_tool("ffprobe") == str(tools / "ffprobe.exe")
    assert said[-1] == "ffmpeg is ready."
    await box.ensure("ffmpeg")
    assert fetches(file_server) == 1


async def test_nothing_is_fetched_unless_turned_on(file_server, tools):
    await Toolbox((published(file_server),), plain).ensure_all()
    assert not fetches(file_server) and not tools.exists()


async def test_a_newer_version_replaces_what_grabbit_fetched_only(file_server, tools):
    tool = published(file_server)
    tools.mkdir(parents=True)
    for program in tool.programs:
        (tools / program).write_bytes(b"old")
    assert not toolbox.needed(tool)  # the user's own
    (tools / "ffmpeg.sha256").write_text("an older one")
    assert toolbox.needed(tool)
    box = Toolbox((tool,), plain)
    box.enable(lambda text: None)
    await box.ensure_all()
    assert (tools / "ffmpeg.exe").read_bytes() == b"new" and not toolbox.needed(tool)


@pytest.mark.parametrize("wrong", ["checksum", "contents", "address"])
async def test_a_wrong_download_changes_nothing(file_server, tools, wrong):
    tool = published(file_server, ("ffmpeg.exe",) if wrong == "contents" else ("ffmpeg.exe", "x"))
    if wrong == "checksum":
        file_server.files["tool.zip"] += b"!"
    if wrong == "address":
        del file_server.files["tool.zip"]
    async with plain() as http:
        with pytest.raises(ToolError):
            await toolbox.install(tool, http)
    assert list(tools.iterdir()) == []


async def test_a_failure_is_told_and_the_next_one_tries_again(file_server, tools, monkeypatch):
    tool = published(file_server)
    file_server.errors = 1
    box, said = Toolbox((tool,), plain), []
    monkeypatch.setattr(mux, "toolbox", box)
    box.enable(said.append)
    await box.ensure("ffmpeg")
    assert said[-1].startswith("Could not get ffmpeg")
    with pytest.raises(StreamError, match="could not be downloaded"):
        mux.tools()
    await box.ensure("ffmpeg")
    assert mux.tools() == (str(tools / "ffmpeg.exe"), str(tools / "ffprobe.exe"))


async def test_stopping_one_who_waits_leaves_the_download_alone(file_server, tools):
    file_server.delay = 0.2
    box = Toolbox((published(file_server),), plain)
    box.enable(lambda text: None)
    first = asyncio.create_task(box.ensure("ffmpeg"))
    await until(lambda: box._tasks)
    first.cancel()
    await box.ensure("ffmpeg")
    assert (tools / "ffmpeg.exe").exists() and fetches(file_server) == 1


async def test_leftovers_of_a_killed_download_are_removed(tools):
    (tools / "fetch-old").mkdir(parents=True)
    Toolbox(()).enable(lambda text: None)
    assert not (tools / "fetch-old").exists()


def test_every_tool_is_a_fixed_version_over_https():
    assert {p for tool in TOOLS for p in tool.programs} == {"ffmpeg.exe", "ffprobe.exe", "deno.exe"}
    for tool in TOOLS:
        assert tool.url.startswith("https://") and "latest" not in tool.url
        assert re.fullmatch(r"[0-9a-f]{64}", tool.sha256)


def test_the_setup_program_removes_every_browser_entry_the_install_script_makes():
    root = Path(__file__).parent.parent
    script = (root / "scripts" / "install_windows.ps1").read_text()
    setup = (root / "packaging" / "setup.nsi").read_text()
    browsers = re.findall(r'(?m)^    "(.+?)" += "(?:chrome|firefox)\.json"', script)
    assert len(browsers) == 5
    for browser in browsers:
        assert rf'DeleteRegKey HKCU "Software\{browser}\NativeMessagingHosts' in setup, browser
