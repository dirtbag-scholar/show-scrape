"""Steve Koepke's "The List" (foopee.com) — Bay Area club shows.

The by-date pages look roughly like:

    <li><a name="..."><b>mon dec 1</b></a>
      <ul>
        <li><a href="by-club.3.html#..."><b>Bottom of the Hill, S.F.</b></a>
            <a href="by-band.0.html#...">Band A</a>, <a href="by-band.1.html#...">Band B</a>
            a/a $15 8pm/9pm **
        ...

Rather than relying on the list nesting (the HTML is hand-made and not always
well formed), we walk the document in order: a date heading sets the current
day, a venue link starts a show, band links add performers, and loose text
becomes the show's details.
"""
from __future__ import annotations

import logging
import re
from datetime import date

from bs4 import BeautifulSoup, NavigableString, Tag

from ..http import Fetcher
from ..models import Event

log = logging.getLogger(__name__)

MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], start=1)}
DATE_RE = re.compile(
    r"^\s*(?:mon|tue|wed|thu|fri|sat|sun)[a-z]*\.?\s+([a-z]{3})[a-z]*\.?\s+(\d{1,2})\s*$", re.I)
TIME_RE = re.compile(r"\b\d{1,2}(?::\d{2})?\s*(?:am|pm)\b(?:\s*/\s*\d{1,2}(?::\d{2})?\s*(?:am|pm)?)?", re.I)


def infer_year(month: int, day: int, today: date) -> date | None:
    """The List omits years. Pick the year that puts the date closest to today
    (shows are listed from ~1 week ago to ~1 year ahead)."""
    best = None
    for year in (today.year - 1, today.year, today.year + 1):
        try:
            d = date(year, month, day)
        except ValueError:
            continue
        delta = (d - today).days
        if -60 <= delta <= 330 and (best is None or abs(delta) < abs((best - today).days)):
            best = d
    return best


def split_venue(text: str) -> tuple[str, str]:
    text = " ".join(text.split())
    if "," in text:
        venue, city = text.rsplit(",", 1)
        return venue.strip(), city.strip()
    return text, ""


def parse_page(html: str, today: date, base_url: str = "") -> list[Event]:
    soup = BeautifulSoup(html, "lxml")
    body = soup.body or soup
    events: list[Event] = []
    current_date: date | None = None
    current: Event | None = None
    details: list[str] = []

    def finish():
        nonlocal current, details
        if current is not None:
            text = " ".join(" ".join(details).split()).strip(" ,")
            current.details = text
            m = TIME_RE.search(text)
            if m:
                current.time = m.group(0)
            if current.performers or current.venue:
                events.append(current)
        current, details = None, []

    for node in body.descendants:
        if isinstance(node, Tag):
            if node.name in ("b", "strong", "a", "font", "h2", "h3") and not node.find("a", href=True):
                m = DATE_RE.match(node.get_text(" ", strip=True))
                if m and m.group(1).lower()[:3] in MONTHS:
                    finish()
                    current_date = infer_year(MONTHS[m.group(1).lower()[:3]], int(m.group(2)), today)
                    continue
            if node.name == "a" and node.get("href"):
                href = node["href"]
                text = node.get_text(" ", strip=True)
                if "by-club" in href:
                    finish()
                    if current_date is None:
                        continue
                    venue, city = split_venue(text)
                    current = Event(date=current_date, venue=venue, city=city,
                                    url=base_url, sources=["thelist"], region="CA", country="US")
                elif "by-band" in href and current is not None and text:
                    current.performers.append(text)
        elif isinstance(node, NavigableString) and current is not None:
            parent = node.parent
            if parent is not None and parent.name == "a":
                continue
            if parent is not None and parent.find_parent("a") is not None:
                continue
            s = str(node).strip()
            if s and s != ",":
                details.append(s)
    finish()
    return events


def fetch(cfg: dict, fetcher: Fetcher, today: date) -> list[Event]:
    base = cfg.get("base_url", "http://www.foopee.com/punk/the-list/")
    events: list[Event] = []
    for i in range(int(cfg.get("max_pages", 30))):
        url = f"{base}by-date.{i}.html"
        html = fetcher.text(url)
        if html is None:
            break
        page_events = parse_page(html, today, url)
        log.info("The List page %d: %d events", i, len(page_events))
        events.extend(page_events)
    return events
