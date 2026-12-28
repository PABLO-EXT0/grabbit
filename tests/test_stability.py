"""The desktop app's event loop with many downloads at once."""

import asyncio
import gc
import sys

import pytest
import qasync
from PySide6.QtWidgets import QApplication

from grabbit.app import stability


@pytest.fixture
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def qt_loop(qapp):
    hooks = sys.get_asyncgen_hooks()
    loop = qasync.QEventLoop(qapp, set_running_loop=False)
    yield loop
    sys.set_asyncgen_hooks(*hooks)
    loop.close()


def test_an_abandoned_async_generator_is_closed_by_the_loop(qt_loop):
    closed = []

    async def stream():
        try:
            yield 1
            yield 2
        finally:
            await asyncio.sleep(0)  # a response's cleanup waits for its connection pool
            closed.append(True)

    async def read_one_and_leave():
        async for _ in stream():
            break
        gc.collect()
        for _ in range(5):
            await asyncio.sleep(0.01)

    stability.close_abandoned_responses(qt_loop)
    qt_loop.run_until_complete(read_one_and_leave())
    assert closed == [True]


def test_the_collector_only_runs_when_asked(qapp):
    was = gc.isenabled()
    gc.enable()
    collector = stability.MainThreadCollector()
    try:
        assert not gc.isenabled()
        collector.collect()
    finally:
        collector.close()
    assert gc.isenabled()
    if not was:
        gc.disable()
