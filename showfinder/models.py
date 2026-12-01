from __future__ import annotations

import hashlib
import re
import unicodedata
from dataclasses import asdict, dataclass, field
from datetime import date, datetime
from typing import Any


def norm(text: str) -> str:
    """Normalize a name for matching: lowercase, no accents/punctuation, no leading 'the'."""
    if not text:
        return ""
    text = unicodedata.normalize("NFKD", text)
    text = "".join(c for c in text if not unicodedata.combining(c))
    text = text.lower().replace("&", " and ")
    text = re.sub(r"[^\w\s]", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    if text.startswith("the "):
        text = text[4:]
    return text


@dataclass
class Event:
    date: date
    venue: str
    city: str = ""
    performers: list[str] = field(default_factory=list)
    title: str = ""
    time: str = ""                 # free text, e.g. "8pm" or "20:00"
    details: str = ""              # price, age, etc.
    url: str = ""
    sources: list[str] = field(default_factory=list)
    region: str = ""               # state/region if known
    country: str = ""
    lat: float | None = None
    lon: float | None = None
    tags: list[str] = field(default_factory=list)

    # Filled in by the pipeline
    category: str = ""             # following | discover | salsa
    area: str = ""                 # area key that matched
    followed: list[str] = field(default_factory=list)
    score: float = 0.0
    reasons: list[str] = field(default_factory=list)
    first_seen: str = ""

    @property
    def headliner(self) -> str:
        return self.performers[0] if self.performers else self.title

    @property
    def display_title(self) -> str:
        if self.performers:
            return ", ".join(self.performers)
        return self.title or "(untitled)"

    @property
    def key(self) -> str:
        """Stable identity used to merge duplicates across sources."""
        return f"{self.date.isoformat()}|{norm(self.venue)[:24]}|{norm(self.headliner)[:24]}"

    @property
    def uid(self) -> str:
        h = hashlib.sha1(self.key.encode()).hexdigest()[:16]
        return f"{h}@show-scrape"

    def to_json(self) -> dict[str, Any]:
        d = asdict(self)
        d["date"] = self.date.isoformat()
        return d

    @classmethod
    def from_json(cls, d: dict[str, Any]) -> "Event":
        d = dict(d)
        d["date"] = date.fromisoformat(d["date"])
        return cls(**d)


def parse_iso_date(value: str) -> date | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).date()
    except ValueError:
        try:
            return date.fromisoformat(value[:10])
        except ValueError:
            return None
