"""Per-host request pacing: a steady gap with jitter that widens when a site pushes back.

Every host has its own state, so a site that rate-limits never slows another one. The gap
starts at the configured base (0 means "no extra spacing"), is multiplied when the host answers
429/403 or much slower than usual, and decays back to the base after a run of good replies.
Time is passed in by the caller and the random source can be injected, so tests are exact.
"""

import random
from collections.abc import Callable
from dataclasses import dataclass, field

JITTER = 0.3  # each gap is stretched or shrunk by up to this fraction
PENALTY_FACTOR = 2.0  # a limit multiplies the gap by this...
SLOW_FACTOR = 1.5  # ...a slow reply by this
MIN_PENALTY = 2.0  # seconds: the gap a host gets when the base is 0
GAP_MAX = 60.0
SLOW_GAP_MAX = 5.0  # slow replies alone never space starts further than this
DECAY_AFTER = 5  # consecutive good replies before the gap shrinks one step
DECAY_STEP = 0.5  # each step removes this fraction of the excess over the base
SLOW_RATIO = 4.0  # a reply this many times the recent average is "slow"...
SLOW_MIN = 1.0  # ...if it also took at least this long (seconds)...
SLOW_SAMPLES = 3  # ...and there are this many earlier replies to compare with
AVG_WEIGHT = 0.3  # weight of a new reply in the running average


def jittered(gap: float, rng: Callable[[], float] | None = None, jitter: float = JITTER) -> float:
    """`gap` stretched or shrunk by up to `jitter` (a fraction); never below 0."""
    draw = (rng or random.random)()  # in [0, 1)
    return max(0.0, gap * (1 + jitter * (2 * draw - 1)))


@dataclass
class _Host:
    gap: float | None = None  # None: at the base
    streak: int = 0
    average: float | None = None
    samples: int = 0
    next_start: float = float("-inf")
    retry_until: float = float("-inf")
    refused: bool = False  # widened by a refusal, not only by slow replies


@dataclass
class HostPacer:
    base_gap: float = 0.0
    jitter: float = JITTER
    rng: Callable[[], float] | None = None  # returns [0, 1); seedable in tests
    hosts: dict[str, _Host] = field(default_factory=dict)

    def _host(self, host: str) -> _Host:
        return self.hosts.setdefault(host, _Host())

    def gap(self, host: str) -> float:
        """The host's current steady gap in seconds, before jitter."""
        state = self.hosts.get(host)
        return self.base_gap if state is None or state.gap is None else state.gap

    def widened(self, host: str) -> bool:
        return self.gap(host) > self.base_gap

    def cap(self, host: str) -> int | None:
        """How many transfers the host may have at once: 1 while it is backed off after a
        refusal. A slow reply is no refusal: a busy connection answers slowly by itself."""
        state = self.hosts.get(host)
        return 1 if state and state.refused and self.widened(host) else None

    def started(self, host: str, now: float) -> None:
        """A request to the host starts now: the next one waits a jittered gap."""
        state = self._host(host)
        state.next_start = now + jittered(self.gap(host), self.rng, self.jitter)

    def ready(self, host: str, now: float) -> bool:
        state = self.hosts.get(host)
        return state is None or now >= max(state.next_start, state.retry_until)

    def wait(self, host: str, now: float) -> float:
        state = self.hosts.get(host)
        return 0.0 if state is None else max(0.0, state.next_start - now, state.retry_until - now)

    def limited(self, host: str, now: float, retry_after: float | None = None) -> None:
        """The host said 429/403: widen the gap and keep away for Retry-After."""
        state = self._host(host)
        state.streak = 0
        state.refused = True
        widened = max(self.gap(host) * PENALTY_FACTOR, MIN_PENALTY, self.base_gap)
        if retry_after:
            widened = max(widened, min(retry_after, GAP_MAX))
            state.retry_until = max(state.retry_until, now + retry_after)
        state.gap = min(widened, GAP_MAX)

    def reply(self, host: str, seconds: float, now: float | None = None) -> bool:
        """A reply took `seconds`. Returns True if it was slow (the gap was widened); a normal
        reply counts toward decaying the gap back to the base."""
        state = self._host(host)
        slow = (
            state.average is not None
            and state.samples >= SLOW_SAMPLES
            and seconds >= SLOW_MIN
            and seconds > SLOW_RATIO * state.average
        )
        weight = AVG_WEIGHT / 3 if slow else AVG_WEIGHT  # a slow reply barely moves the average
        state.average = (
            seconds if state.average is None else ((1 - weight) * state.average + weight * seconds)
        )
        state.samples += 1
        if slow:
            state.streak = 0
            wider = max(self.gap(host) * SLOW_FACTOR, MIN_PENALTY, self.base_gap)
            state.gap = min(wider, max(self.gap(host), self.base_gap, SLOW_GAP_MAX))
        else:
            self.success(host)
        return slow

    def success(self, host: str) -> None:
        """A good reply: after DECAY_AFTER in a row the excess gap halves, ending at the base."""
        state = self._host(host)
        state.streak += 1
        if state.gap is None or state.streak < DECAY_AFTER:
            return
        state.streak = 0
        excess = (state.gap - self.base_gap) * (1 - DECAY_STEP)
        state.gap = None if excess < 0.25 else self.base_gap + excess
        state.refused = state.refused and state.gap is not None
