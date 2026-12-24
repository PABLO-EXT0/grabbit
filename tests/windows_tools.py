"""On Windows (CI): the real ffmpeg and Deno are where the app looks, are what it expects, and
run; and the installed yt-dlp finds Deno and its scripts for YouTube.

uv run python -m tests.windows_tools
"""

import asyncio
import subprocess

from grabbit.core import update
from grabbit.core.toolbox import TOOLS, folder, install, needed


async def fetch() -> None:
    async with update.client() as http:
        for tool in TOOLS:
            await install(tool, http)
            assert not needed(tool), tool.name


def main() -> None:
    asyncio.run(fetch())
    for tool in TOOLS:
        for program in tool.programs:
            flag = "--version" if tool.name == "Deno" else "-version"
            done = subprocess.run([folder() / program, flag], capture_output=True, text=True)
            assert done.returncode == 0, (program, done.stderr)
            print("ok ", done.stdout.splitlines()[0])
    encoders = subprocess.run(
        [folder() / "ffmpeg.exe", "-hide_banner", "-encoders"], capture_output=True, text=True
    ).stdout
    assert "libx265" in encoders and "libx264" in encoders
    # nothing answers there: only what yt-dlp says about itself first is of interest. Importing
    # osutil has put the tools folder on PATH, as in the app.
    program = update.install_target().with_name("yt-dlp.exe")
    command = [program, "--ignore-config", "-v", "--simulate", "http://127.0.0.1:9/video"]
    said = subprocess.run(command, capture_output=True, text=True, timeout=120).stderr
    assert "JS runtimes: deno-" in said and "yt_dlp_ejs-" in said, said
    print("windows tools: all passed")


if __name__ == "__main__":
    main()
