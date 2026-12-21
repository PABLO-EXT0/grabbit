"""Per-site and per-category rules, applied to a download when it is added."""

from __future__ import annotations

from dataclasses import dataclass
from fnmatch import fnmatchcase
from urllib.parse import urlsplit

from .categories import category


@dataclass(frozen=True)
class SiteRule:
    """Matches by host glob (`*.example.com`, which also takes example.com) and/or category
    (Video, Audio, Archives, Documents, Other). A rule with neither matches everything.
    What it sets: `folder`, `profile` (a speed profile's name), `max_segments`, `max_concurrent`;
    None keeps the default."""

    host: str | None = None
    category: str | None = None
    folder: str | None = None
    profile: str | None = None
    max_segments: int | None = None
    max_concurrent: int | None = None

    def validate(self) -> None:
        if self.max_segments is not None and not 1 <= self.max_segments <= 32:
            raise ValueError("max_segments must be between 1 and 32")
        if self.max_concurrent is not None and (
            isinstance(self.max_concurrent, bool)
            or not isinstance(self.max_concurrent, int)
            or not 1 <= self.max_concurrent <= 10
        ):
            raise ValueError("max_concurrent must be between 1 and 10")

    def matches(self, url: str, name: str | None = None) -> bool:
        if self.host and not host_matches(self.host, urlsplit(url).hostname or ""):
            return False
        if self.category:
            path = name if name is not None else urlsplit(url).path
            if category(path).lower() != self.category.lower():
                return False
        return True


def host_matches(pattern: str, host: str) -> bool:
    pattern, host = pattern.strip().lower(), host.lower().rstrip(".")
    if pattern.startswith("*.") and host == pattern[2:]:
        return True
    return fnmatchcase(host, pattern)


def find_rule(rules, url: str, name: str | None = None) -> SiteRule | None:
    """The first rule that matches."""
    return next((rule for rule in rules if rule.matches(url, name)), None)
