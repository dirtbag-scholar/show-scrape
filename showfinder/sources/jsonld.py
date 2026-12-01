"""Parse schema.org MusicEvent JSON-LD embedded in event pages (Songkick and many venues)."""
from __future__ import annotations

import json
import logging
from typing import Any, Iterator

from bs4 import BeautifulSoup

from ..models import Event, parse_iso_date

log = logging.getLogger(__name__)

EVENT_TYPES = {"musicevent", "event", "festival", "danceevent", "socialevent"}


def _walk(obj: Any) -> Iterator[dict]:
    if isinstance(obj, list):
        for o in obj:
            yield from _walk(o)
    elif isinstance(obj, dict):
        if "@graph" in obj:
            yield from _walk(obj["@graph"])
        t = obj.get("@type")
        types = [t] if isinstance(t, str) else (t or [])
        if any(str(x).lower() in EVENT_TYPES for x in types):
            yield obj


def _names(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [value["name"]] if value.get("name") else []
    if isinstance(value, list):
        out: list[str] = []
        for v in value:
            out.extend(_names(v))
        return out
    return []


def to_event(obj: dict, source: str) -> Event | None:
    d = parse_iso_date(str(obj.get("startDate", "")))
    if d is None:
        return None
    loc = obj.get("location") or {}
    if isinstance(loc, list):
        loc = loc[0] if loc else {}
    addr = loc.get("address") or {}
    if isinstance(addr, str):
        addr = {"streetAddress": addr}
    geo = loc.get("geo") or {}
    start = str(obj.get("startDate", ""))
    time = start[11:16] if len(start) >= 16 and start[11:16] != "00:00" else ""
    lat = lon = None
    try:
        if geo.get("latitude") is not None:
            lat, lon = float(geo["latitude"]), float(geo["longitude"])
    except (TypeError, ValueError):
        pass
    performers = _names(obj.get("performer"))
    return Event(
        date=d,
        venue=str(loc.get("name", "")).strip(),
        city=str(addr.get("addressLocality", "")).strip(),
        region=str(addr.get("addressRegion", "")).strip(),
        country=str(addr.get("addressCountry", "") if not isinstance(addr.get("addressCountry"), dict)
                    else addr["addressCountry"].get("name", "")).strip(),
        performers=performers,
        title=str(obj.get("name", "")).strip(),
        time=time,
        url=str(obj.get("url", "")),
        sources=[source],
        lat=lat,
        lon=lon,
    )


def parse(html: str, source: str) -> list[Event]:
    soup = BeautifulSoup(html, "lxml")
    events: list[Event] = []
    for script in soup.find_all("script", type="application/ld+json"):
        raw = script.string or script.get_text()
        if not raw:
            continue
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            continue
        for obj in _walk(data):
            ev = to_event(obj, source)
            if ev:
                events.append(ev)
    return events
