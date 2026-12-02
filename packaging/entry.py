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

args = sys.argv[1:]
as_host = Path(sys.executable).stem.lower() == "grabbit-host"
if not as_host and args[:1] == ["--native-host"]:
    as_host, args = True, args[1:]

if as_host:
    from grabbit.host.host import main

    main(args)
else:
    from grabbit.app.__main__ import main

    sys.exit(main())
