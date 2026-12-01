"""Bandsintown public API (optional; needs an app_id in BANDSINTOWN_APP_ID)."""
from __future__ import annotations

import logging
from urllib.parse import quote

from ..config import Artist
from ..http import Fetcher
from ..models import Event, norm, parse_iso_date

log = logging.getLogger(__name__)


def fetch_artist(artist: Artist, app_id: str, fetcher: Fetcher) -> list[Event]:
    name = quote(artist.name.replace("/", "%252F"), safe="")
    data = fetcher.json(f"https://rest.bandsintown.com/artists/{name}/events",
                        params={"app_id": app_id, "date": "upcoming"})
    if not isinstance(data, list):
        return []
    events = []
    for item in data:
        d = parse_iso_date(str(item.get("datetime", "")))
        if not d:
            continue
        venue = item.get("venue") or {}
        lineup = [str(x) for x in item.get("lineup") or []]
        if not any(norm(p) in artist.keys for p in lineup):
            lineup.insert(0, artist.name)
        dt = str(item.get("datetime", ""))
        lat = lon = None
        try:
            lat, lon = float(venue.get("latitude")), float(venue.get("longitude"))
        except (TypeError, ValueError):
            pass
        events.append(Event(
            date=d,
            venue=str(venue.get("name", "")),
            city=str(venue.get("city", "")),
            region=str(venue.get("region", "")),
            country=str(venue.get("country", "")),
            performers=lineup,
            title=str(item.get("title") or ""),
            time=dt[11:16] if len(dt) >= 16 else "",
            url=str(item.get("url", "")),
            sources=["bandsintown"],
            lat=lat,
            lon=lon,
        ))
    return events
