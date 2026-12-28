"""What a Qt event loop needs so that many downloads at once don't take the app down."""

import asyncio
import faulthandler
import gc
import sys
from pathlib import Path

from PySide6.QtCore import QTimer


def close_abandoned_responses(loop: asyncio.AbstractEventLoop) -> None:
    """Let `loop` close async generators that were left unfinished, as asyncio's own loop does.

    qasync doesn't install these hooks. Without them every response a download stopped reading
    early was torn down by the garbage collector, where httpcore's cleanup cannot await: it
    failed with "async generator ignored GeneratorExit" and left the connection half closed.
    Call in the loop's thread, and `loop.shutdown_asyncgens()` before closing it."""
    sys.set_asyncgen_hooks(
        firstiter=loop._asyncgen_firstiter_hook, finalizer=loop._asyncgen_finalizer_hook
    )


class MainThreadCollector:
    """Run Python's garbage collector on the Qt thread only.

    Left alone it runs on whichever thread happens to allocate, and Qt objects it frees on a
    worker thread can crash the process (tests/conftest.py guards against the same)."""

    def __init__(self, every_ms: int = 1000):
        self.timer = QTimer()
        self.timer.timeout.connect(self.collect)
        gc.disable()
        self.timer.start(every_ms)

    def collect(self) -> None:
        counts, limits = gc.get_count(), gc.get_threshold()
        # the oldest generation that is due takes the younger ones with it
        for generation in (2, 1, 0):
            if counts[generation] > limits[generation]:
                gc.collect(generation)
                return

    def close(self) -> None:
        self.timer.stop()
        gc.enable()


def record_crashes(path: Path):
    """Have a crash that no Python code can catch write every thread's stack to `path`."""
    file = open(path, "a", encoding="utf-8")  # noqa: SIM115 - open as long as the process
    faulthandler.enable(file)
    return file
