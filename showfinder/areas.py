from __future__ import annotations

import re
from dataclasses import dataclass, field

from .config import Artist
from .models import Event, norm


@dataclass
class Area:
    key: str
    label: str
    applies_to: str = "all"        # "all" or "tag"
    tag: str = ""
    unbounded: bool = False
    cities: set[str] = field(default_factory=set)
    bbox: dict[str, float] | None = None

    def contains(self, event: Event) -> bool:
        if self.unbounded:
            return True
        if event.city and _city_key(event.city) in self.cities:
            return True
        if event.lat is not None and event.lon is not None and self.bbox:
            b = self.bbox
            return b["south"] <= event.lat <= b["north"] and b["west"] <= event.lon <= b["east"]
        return False

    def applies(self, followed: list[Artist]) -> bool:
        if self.applies_to == "all":
            return True
        return any(self.tag in a.tags for a in followed)


def _city_key(city: str) -> str:
    # "Oakland, CA" -> "oakland"; "S.F." -> "s f"
    city = re.split(r",", city)[0]
    return norm(city)


def load_areas(cfg: dict) -> list[Area]:
    areas = []
    for key, a in (cfg or {}).items():
        areas.append(
            Area(
                key=key,
                label=a.get("label", key),
                applies_to=a.get("applies_to", "all"),
                tag=str(a.get("tag", "")).lower(),
                unbounded=bool(a.get("unbounded", False)),
                cities={_city_key(c) for c in a.get("cities", [])},
                bbox=a.get("bbox"),
            )
        )
    return areas


def assign_area(event: Event, followed: list[Artist], areas: list[Area]) -> str | None:
    """Return the first area that both contains the event and applies to it.

    Bounded areas are checked before unbounded ones so that a Bay show by an
    `anywhere` artist is labelled as Bay.
    """
    for area in sorted(areas, key=lambda a: a.unbounded):
        if area.applies(followed) and area.contains(event):
            return area.key
    return None
