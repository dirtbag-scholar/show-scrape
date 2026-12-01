"""Songkick: Bay Area metro listings and per-artist tour calendars (via embedded JSON-LD)."""
from __future__ import annotations

import logging
import re
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from ..config import Artist
from ..http import Fetcher
from ..models import Event, norm
from ..state import Cache
from . import jsonld

log = logging.getLogger(__name__)
BASE = "https://www.songkick.com"


def fetch_metro(cfg: dict, fetcher: Fetcher) -> list[Event]:
    url = cfg["url"]
    events: list[Event] = []
    seen_pages = 0
    for page in range(1, int(cfg.get("max_pages", 20)) + 1):
        html = fetcher.text(url, params={"page": page})
        if not html:
            break
        page_events = jsonld.parse(html, "songkick")
        seen_pages += 1
        if not page_events:
            break
        events.extend(page_events)
    log.info("Songkick metro: %d events from %d pages", len(events), seen_pages)
    return events


def find_artist_url(name: str, fetcher: Fetcher) -> str | None:
    """Artist page URL, "" if Songkick has no match, None if the search failed."""
    html = fetcher.text(f"{BASE}/search", params={"query": name, "type": "artists"})
    if not html:
        return None
    soup = BeautifulSoup(html, "lxml")
    target = norm(name)
    first = ""
    for a in soup.find_all("a", href=re.compile(r"^/artists/\d+")):
        href = a["href"].split("?")[0]
        text = a.get_text(" ", strip=True)
        if not first:
            first = href
        if text and norm(text) == target:
            return urljoin(BASE, href)
    return urljoin(BASE, first) if first else ""


def fetch_artist(artist: Artist, fetcher: Fetcher, cache: Cache) -> list[Event]:
    url = artist.songkick_url
    if not url:
        key = f"songkick_url:{norm(artist.name)}"
        url = cache.get(key, max_age_days=90)
        if url is None:
            url = find_artist_url(artist.name, fetcher)
            if url is not None:
                cache.set(key, url)
    if not url:
        log.info("Songkick: no artist page found for %s", artist.name)
        return []
    url = url.rstrip("/")
    if not url.endswith("/calendar"):
        url += "/calendar"
    html = fetcher.text(url)
    if not html:
        return []
    events = jsonld.parse(html, "songkick")
    # The calendar page only lists this artist's shows; make sure they're credited.
    for ev in events:
        if not any(norm(p) in artist.keys for p in ev.performers):
            ev.performers.insert(0, artist.name)
    return events
