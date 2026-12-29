"""The pace each site has put up with, learned from its refusals and kept between runs.

A site that never refuses has no entry and is not spaced at all. After a refusal the starts of
its downloads are kept a learned gap apart; every run of good downloads shortens the gap a
little, until it is gone. `pacing.py` is the short-lived backoff; this is the memory.
"""

import json
import time
from collections import deque

# 3: gaps learned before 1.8.0 came partly from refused background page reads, so start over
SETTING = "site_pace_3"
FIRST_GAP = 5.0  # seconds: the gap after a site's first refusal
MAX_GAP = 30.0  # never slower than two a minute
SLOWER = 1.5  # a refusal stretches the gap by this...
UNDER = 1.25  # ...or to this much more than the pace that was being refused, if that is longer
FASTER = 0.85  # this much of the gap is left after...
GOOD_RUN = 20  # ...this many good downloads in a row
GONE_BELOW = 4.0  # a shorter gap than this is dropped
RECENT = 1800.0  # seconds of good downloads that show how fast it was going
QUIET = 12 * 3600.0  # this long without a refusal halves a remembered gap


class SitePaces:
    def __init__(self, db):
        self.db = db
        self.clock = time.time  # replaceable in tests
        self._recent: dict[str, deque[float]] = {}
        self._refusing: set[str] = set()  # one slowdown per refusal, however often it repeats
        try:
            self._sites = {
                str(site): {
                    key: float(entry.get(key, 0.0)) for key in ("gap", "good", "refused", "ok")
                }
                for site, entry in json.loads(db.setting(SETTING, "{}")).items()
            }
        except Exception:  # a damaged memory is only forgotten, never in the way
            self._sites = {}

    def _entry(self, site: str) -> dict[str, float]:
        return self._sites.setdefault(site, {"gap": 0.0, "good": 0.0, "refused": 0.0, "ok": 0.0})

    def gap(self, site: str) -> float:
        """Seconds to leave between two starts on this site (0: no spacing)."""
        entry = self._sites.get(site)
        if not entry or not entry["gap"]:
            return 0.0
        halvings = int(max(0.0, self.clock() - entry["refused"]) // QUIET)
        gap = entry["gap"] * 0.5**halvings
        return gap if gap >= GONE_BELOW else 0.0

    def worked_lately(self, site: str) -> bool:
        """Whether this site gave a download in the last day, so a refusal is likely a break."""
        entry = self._sites.get(site)
        return bool(entry) and self.clock() - entry["ok"] < 2 * QUIET

    def refused(self, site: str) -> float | None:
        """The site refused. Returns the new gap, or None if this refusal was counted already."""
        if site in self._refusing:
            return None
        self._refusing.add(site)
        now, recent = self.clock(), self._recent.pop(site, deque())
        while recent and now - recent[0] > RECENT:
            recent.popleft()
        pace = (recent[-1] - recent[0]) / (len(recent) - 1) if len(recent) >= 5 else 0.0
        gap = max(FIRST_GAP, self.gap(site) * SLOWER, pace * UNDER)
        self._entry(site).update(gap=min(gap, MAX_GAP), good=0.0, refused=now)
        self._save()
        return min(gap, MAX_GAP)

    def good(self, site: str) -> None:
        now = self.clock()
        self._refusing.discard(site)
        recent = self._recent.setdefault(site, deque(maxlen=200))
        recent.append(now)
        entry = self._entry(site)
        saved, entry["ok"] = entry["ok"], now
        if entry["gap"]:
            entry["good"] += 1
            if entry["good"] >= GOOD_RUN:
                gap = self.gap(site) * FASTER
                entry.update(gap=gap if gap >= GONE_BELOW else 0.0, good=0.0, refused=now)
            self._save()
        elif now - saved > 600:  # a site without a gap is written down only now and then
            self._save()

    def _save(self) -> None:
        now = self.clock()
        kept = {s: e for s, e in self._sites.items() if e["gap"] or now - e["ok"] < 2 * QUIET}
        try:
            self.db.set_setting(SETTING, json.dumps(kept))
        except Exception:  # the pace is a help; a download must not fail over it
            pass
