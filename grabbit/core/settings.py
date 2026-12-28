"""Typed application settings, stored as one JSON value in the database's settings table."""

from __future__ import annotations

import json
from dataclasses import dataclass, field

from .ratelimit import SpeedProfile
from .rules import SiteRule
from .schedule import ON_FINISH, ScheduleRule

KEY = "settings"
THEMES = ("auto", "light", "dark")  # auto follows the system
COMPRESS = ("off", "light", "balanced", "small")
SPEED_PRESETS = ("full", "half", "quiet")
UNLIMITED = "Unlimited"
MIB = 1024 * 1024
SPEED_PRESET_LIMITS: dict[str, int] = {
    "full": 0,
    "half": 5 * MIB,
    "quiet": 1536 * 1024,
}


def normalize_host(host: str) -> str:
    """Normalize a hostname for comparison/priority ordering."""
    cleaned = str(host or "").strip().lower()
    if cleaned.startswith("www."):
        cleaned = cleaned[4:]
    return cleaned


def normalize_site_order(order: list[str] | tuple[str, ...]) -> list[str]:
    """Normalize, drop blanks, and deduplicate a site priority list preserving order."""
    if not isinstance(order, (list, tuple)):
        raise ValueError("site_order must be a list of hostnames")
    seen: set[str] = set()
    result: list[str] = []
    for item in order:
        if not isinstance(item, str):
            raise ValueError("site_order entries must be strings")
        host = normalize_host(item)
        if host and host not in seen:
            seen.add(host)
            result.append(host)
    return result


def normalize_site_concurrency(mapping: dict[str, int]) -> dict[str, int]:
    """Normalize host keys and validate per-site concurrency limits (1..10)."""
    if not isinstance(mapping, dict):
        raise ValueError("site_concurrency must be a dict of hostname to limit")
    result: dict[str, int] = {}
    for host_raw, limit in mapping.items():
        if not isinstance(host_raw, str):
            raise ValueError("site_concurrency keys must be strings")
        host = normalize_host(host_raw)
        if not host:
            continue
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 10:
            raise ValueError("site_concurrency limits must be between 1 and 10")
        result[host] = limit
    return result


def default_profiles() -> list[SpeedProfile]:
    return [SpeedProfile(UNLIMITED, 0), SpeedProfile("Work", MIB), SpeedProfile("Night", 5 * MIB)]


@dataclass
class Settings:
    """Everything the user can configure beyond `max_jobs` and `cookies_from_browser`.

    Unknown or missing keys in stored data fall back to the defaults, so older and newer
    versions can share a database.
    """

    profiles: list[SpeedProfile] = field(default_factory=default_profiles)
    active_profile: str = UNLIMITED
    schedule: list[ScheduleRule] = field(default_factory=list)  # empty: always on
    on_queue_finish: str = "none"  # one of schedule.ON_FINISH
    site_rules: list[SiteRule] = field(default_factory=list)  # the first match wins
    theme: str = "auto"
    compress: str = "off"  # re-encode finished videos to H.265; one of COMPRESS: the default preset
    compress_tab: str = ""  # the Compress tab's own preset; "" follows `compress`
    compress_after_download: bool = False  # re-encode right after each download (else on demand)
    site_order: list[str] = field(default_factory=list)
    speed_preset: str = "full"
    # A cap set by hand, in bytes per second (0: none). A field of its own, not a preset or a
    # profile: older versions sharing the database ignore it, and it replaces nobody's profile.
    speed_limit: int = 0
    default_site_jobs: int = 0  # 0 follows global max_jobs; else 1..10
    site_concurrency: dict[str, int] = field(default_factory=dict)  # normalized host -> 1..10
    # Persistent site-level holds. Job IDs below are only those actively stopped by that hold,
    # so resuming a site won't wake jobs the user paused themselves.
    paused_sites: list[str] = field(default_factory=list)
    site_paused_jobs: dict[str, list[int]] = field(default_factory=dict)
    # Optional scheduler gate for the selected site; None allows every site.
    only_site: str | None = None

    def validate(self) -> None:
        names = [p.name for p in self.profiles]
        for profile in self.profiles:
            profile.validate()
        if len(set(names)) != len(names):
            raise ValueError("speed profile names must be unique")
        if self.active_profile not in names and self.active_profile != UNLIMITED:
            raise ValueError(f"no speed profile {self.active_profile!r}")
        for rule in self.schedule:
            rule.validate()
        if self.on_queue_finish not in ON_FINISH:
            raise ValueError(f"on_queue_finish must be one of {', '.join(ON_FINISH)}")
        for rule in self.site_rules:
            rule.validate()
            if rule.profile and rule.profile not in names and rule.profile != UNLIMITED:
                raise ValueError(f"no speed profile {rule.profile!r}")
        if self.theme not in THEMES:
            raise ValueError(f"theme must be one of {', '.join(THEMES)}")
        if self.compress not in COMPRESS:
            raise ValueError(f"compress must be one of {', '.join(COMPRESS)}")
        if self.compress_tab != "" and self.compress_tab not in COMPRESS:
            raise ValueError(f"compress_tab must be empty or one of {', '.join(COMPRESS)}")
        if not isinstance(self.compress_after_download, bool):
            raise ValueError("compress_after_download must be true or false")
        self.site_order = normalize_site_order(self.site_order)
        if self.speed_preset not in SPEED_PRESETS:
            raise ValueError(f"speed_preset must be one of {', '.join(SPEED_PRESETS)}")
        if (
            isinstance(self.speed_limit, bool)
            or not isinstance(self.speed_limit, int)
            or self.speed_limit < 0
        ):
            raise ValueError("speed_limit must be a number of bytes, 0 or more")
        if (
            isinstance(self.default_site_jobs, bool)
            or not isinstance(self.default_site_jobs, int)
            or not 0 <= self.default_site_jobs <= 10
        ):
            raise ValueError("default_site_jobs must be between 0 and 10")
        self.site_concurrency = normalize_site_concurrency(self.site_concurrency)
        self.paused_sites = normalize_site_order(self.paused_sites)
        if self.only_site is not None:
            self.only_site = normalize_host(self.only_site)
            if not self.only_site:
                raise ValueError("only_site must be a hostname or null")
        if not isinstance(self.site_paused_jobs, dict):
            raise ValueError("site_paused_jobs must be a dict")
        tracked = {}
        for raw_host, ids in self.site_paused_jobs.items():
            host = normalize_host(raw_host)
            if not host or not isinstance(ids, list):
                raise ValueError("site_paused_jobs entries must be hostnames and job ID lists")
            if any(isinstance(i, bool) or not isinstance(i, int) or i < 1 for i in ids):
                raise ValueError("site_paused_jobs IDs must be positive integers")
            tracked[host] = list(dict.fromkeys(ids))
        self.site_paused_jobs = tracked

    def tab_preset(self) -> str:
        """The preset the Compress tab uses: its own, else the auto-compress one."""
        return self.compress_tab or self.compress

    def profile(self, name: str | None = None) -> SpeedProfile:
        """The named profile (default: the active one); unknown names mean unlimited."""
        name = name or self.active_profile
        return next((p for p in self.profiles if p.name == name), SpeedProfile(UNLIMITED, 0))

    def limit(self) -> int:
        """The cap in force, in bytes per second; 0 for none. The lowest of the active
        profile's, the preset's and the one set by hand."""
        caps = (
            self.profile().limit,
            SPEED_PRESET_LIMITS.get(self.speed_preset, 0),
            self.speed_limit,
        )
        return min((cap for cap in caps if cap > 0), default=0)

    def to_json(self) -> str:
        data = _plain(self)
        data["look"] = self.theme  # marks the theme as chosen: see from_json
        return json.dumps(data, sort_keys=True)

    @classmethod
    def from_json(cls, text: str) -> Settings:
        """Parse stored settings; anything unusable gives the defaults."""
        try:
            data = json.loads(text)
            default = cls()
            if not isinstance(data, dict):
                return default
            known = {
                "profiles": lambda v: [SpeedProfile(**p) for p in v],
                "schedule": lambda v: [
                    ScheduleRule(**{**r, "days": tuple(r.get("days", range(7)))}) for r in v
                ],
                "site_rules": lambda v: [SiteRule(**r) for r in v],
                "site_order": normalize_site_order,
                "site_concurrency": normalize_site_concurrency,
                "paused_sites": normalize_site_order,
                "only_site": lambda v: normalize_host(v) if isinstance(v, str) else None,
                "theme": lambda v: v if v in THEMES else default.theme,
            }
            # Versions with only a dark look saved "dark" for everybody: that was no choice.
            if "look" not in data and data.get("theme") == "dark":
                data.pop("theme")
            values = {}
            for key in default.__dataclass_fields__:
                if key in data:
                    values[key] = known[key](data[key]) if key in known else data[key]
            settings = cls(**values)
            settings.validate()
            return settings
        except (ValueError, TypeError, KeyError, AttributeError):
            return cls()


def _plain(value):
    if hasattr(value, "__dataclass_fields__"):
        return {k: _plain(getattr(value, k)) for k in value.__dataclass_fields__}
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    return value
