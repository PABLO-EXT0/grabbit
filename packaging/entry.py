"""Entry point of the packaged build: the app or, with --native-host, the browser's host."""

import os
import sys

# PyInstaller points the library path at the bundle. This process has loaded its libraries
# already, and what it starts (ffmpeg, the file manager) needs the system's.
if getattr(sys, "frozen", False):
    original = os.environ.pop("LD_LIBRARY_PATH_ORIG", None)
    if original is None:
        os.environ.pop("LD_LIBRARY_PATH", None)
    else:
        os.environ["LD_LIBRARY_PATH"] = original

if sys.argv[1:2] == ["--native-host"]:
    from grabbit.host.host import main

    main(sys.argv[2:])
else:
    from grabbit.app.__main__ import main

    sys.exit(main())
