"""Bandwidth limiting: a token bucket shared by every transfer that must obey one cap."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

BURST = 0.25  # seconds of traffic that may pass at full speed after a pause


@dataclass(frozen=True)
class SpeedProfile:
    """A named cap on the download speed. `limit` is in bytes per second; 0 is unlimited."""

    name: str
    limit: int = 0

    def validate(self) -> None:
        if not self.name.strip():
            raise ValueError("a speed profile needs a name")
        if self.limit < 0:
            raise ValueError("a speed limit can't be negative")


class TokenBucket:
    """Hands out bytes at `rate` per second (0 means no limit), to any number of tasks.

    A chunk larger than the bucket is still let through; the debt is paid by waiting, so
    the long-run speed stays at the rate whatever the chunk size is.
    """

    def __init__(
        self,
        rate: int = 0,
        *,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ):
        self._clock, self._sleep = clock, sleep
        self._rate = max(0, int(rate))
        self._tokens = self._capacity
        self._stamp = clock()

    @property
    def rate(self) -> int:
        return self._rate

    @property
    def _capacity(self) -> float:
        return self._rate * BURST

    def set_rate(self, rate: int) -> None:
        """Change the cap at once, also for transfers that are waiting."""
        self._refill()
        self._rate = max(0, int(rate))
        self._tokens = min(self._tokens, self._capacity)

    def _refill(self) -> None:
        now = self._clock()
        if self._rate:
            self._tokens = min(self._capacity, self._tokens + (now - self._stamp) * self._rate)
        self._stamp = now

    async def acquire(self, size: int) -> None:
        """Wait until `size` bytes may be transferred."""
        if not self._rate or size <= 0:
            return
        self._refill()
        self._tokens -= size
        if self._tokens < 0:
            await self._sleep(-self._tokens / self._rate)


async def acquire_all(buckets: tuple[TokenBucket, ...], size: int) -> None:
    for bucket in buckets:
        await bucket.acquire(size)
