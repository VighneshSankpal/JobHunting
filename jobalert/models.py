from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip()


@dataclass
class Job:
    source: str                      # e.g. "greenhouse:databricks", "adzuna", "apify:linkedin"
    company: str
    title: str
    location: str
    url: str
    description: str = ""
    posted: Optional[datetime] = None   # timezone-aware UTC when known
    kind: str = "job"                # "job" | "page" (careers-page change notice)
    location_verified: bool = False  # True when the source already filtered by location
    score: int = 0
    tags: list = field(default_factory=list)
    reasons: list = field(default_factory=list)

    @property
    def key(self) -> str:
        """Stable id used for de-duplication across sources."""
        city = _norm(self.location.split(",")[0]) if self.location else ""
        raw = f"{_norm(self.company)}|{_norm(self.title)}|{city}"
        if self.kind == "page":
            raw = f"page|{self.url}|{self.description[:64]}"
        return hashlib.sha1(raw.encode()).hexdigest()[:16]

    @property
    def age_days(self) -> Optional[float]:
        if not self.posted:
            return None
        return (datetime.now(timezone.utc) - self.posted).total_seconds() / 86400


def parse_dt(value) -> Optional[datetime]:
    """Best-effort parse of ISO strings / epoch (s or ms) into aware UTC datetimes."""
    if value in (None, "", 0):
        return None
    try:
        if isinstance(value, (int, float)):
            if value > 1e11:      # milliseconds
                value = value / 1000
            return datetime.fromtimestamp(value, tz=timezone.utc)
        s = str(value).strip().replace("Z", "+00:00")
        dt = datetime.fromisoformat(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except Exception:
        return None
