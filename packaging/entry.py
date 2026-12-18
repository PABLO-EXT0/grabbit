"""Entry point of the packaged build: the app, or the browser's host.

The host is this program with --native-host or, on Windows, the one named grabbit-host: a
browser's manifest cannot pass an argument there.
"""

import os
import sys
from pathlib import Path

# PyInstaller points the library path at the bundle. This process has loaded its libraries
# already, and what it starts (ffmpeg, the file manager) needs the system's.
if getattr(sys, "frozen", False):
    original = os.environ.pop("LD_LIBRARY_PATH_ORIG", None)
    if original is None:
        os.environ.pop("LD_LIBRARY_PATH", None)
    else:
        os.environ["LD_LIBRARY_PATH"] = original


def target(stem: str, args: list[str]) -> tuple[str, list[str]]:
    """What this program is for, and the arguments it gets: the host, yt-dlp or the app.

    A copy named yt-dlp runs yt-dlp itself, so the packaged build has the program that lists and
    downloads playlists beside it. Browsers can't pass an argument, so the host is named too.
    """
    if stem.lower() == "grabbit-host":
        return "host", args
    if stem.lower() == "yt-dlp":
        return "ytdlp", args
    if args[:1] == ["--native-host"]:
        return "host", args[1:]
    return "app", args


if __name__ == "__main__":
    kind, args = target(Path(sys.executable).stem, sys.argv[1:])
    if kind == "host":
        from grabbit.host.host import main

        main(args)
    elif kind == "ytdlp":
        from yt_dlp import main as ytdlp

        ytdlp(args)
    else:
        from grabbit.app.__main__ import main

        sys.exit(main())
