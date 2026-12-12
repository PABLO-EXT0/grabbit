"""When the queue may run: time windows by day of week, and what to do once it is empty."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime

ON_FINISH = ("none", "notify", "open_folder", "shutdown")  # the GUI performs the action
ALL_DAYS = (0, 1, 2, 3, 4, 5, 6)  # Monday is 0, as in datetime.weekday()
_TIME = re.compile(r"([01]\d|2[0-3]):([0-5]\d)")


def _minutes(text: str) -> int:
    match = _TIME.fullmatch(text)
    if not match:
        raise ValueError(f"{text!r} is not a time of day (HH:MM)")
    return int(match[1]) * 60 + int(match[2])


@dataclass(frozen=True)
class ScheduleRule:
    """Downloads may run from `start` until `end` on the listed `days`.

    Without `end` the window lasts until midnight. An `end` at or before `start` runs into
    the next day (an overnight window); `days` always names the day the window starts on.
    """

    start: str
    end: str | None = None
    days: tuple[int, ...] = ALL_DAYS
    enabled: bool = True

    def validate(self) -> None:
        _minutes(self.start)
        if self.end is not None:
            _minutes(self.end)
        if not self.days or any(d not in ALL_DAYS for d in self.days):
            raise ValueError("days must be numbers from 0 (Monday) to 6 (Sunday)")

    def contains(self, now: datetime) -> bool:
        if not self.enabled:
            return False
        minute = now.hour * 60 + now.minute
        start = _minutes(self.start)
        end = _minutes(self.end) if self.end is not None else 24 * 60
        if start < end:  # same-day window
            return now.weekday() in self.days and start <= minute < end
        if now.weekday() in self.days and minute >= start:  # evening part of an overnight one
            return True
        return (now.weekday() - 1) % 7 in self.days and minute < end  # the morning after


def is_active(rules: list[ScheduleRule] | tuple[ScheduleRule, ...], now: datetime) -> bool:
    """Whether the queue may run at `now`. No enabled rule at all means always."""
    enabled = [rule for rule in rules if rule.enabled]
    return not enabled or any(rule.contains(now) for rule in enabled)
