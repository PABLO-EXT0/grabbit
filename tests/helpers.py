import asyncio
import hashlib


def sha256(data) -> str:
    return hashlib.sha256(data if isinstance(data, bytes) else data.read_bytes()).hexdigest()


async def drain(manager, seconds=30):
    await asyncio.wait_for(manager.wait_idle(), seconds)


async def until(condition, seconds=15):
    async with asyncio.timeout(seconds):
        while not condition():  # noqa: ASYNC110 - the state lives in another thread or process
            await asyncio.sleep(0.01)
