"""Generic iCalendar (.ics) feeds — e.g. salsa venues or promoters."""
from __future__ import annotations

import logging
from datetime import date, datetime

from ..http import Fetcher
from ..models import Event

log = logging.getLogger(__name__)


def _unfold(text: str) -> list[str]:
    lines: list[str] = []
    for raw in text.replace("\r\n", "\n").split("\n"):
        if raw[:1] in (" ", "\t") and lines:
            lines[-1] += raw[1:]
        else:
            lines.append(raw)
    return lines


def _unescape(v: str) -> str:
    return v.replace("\\n", " ").replace("\\N", " ").replace("\\,", ",").replace("\\;", ";").replace("\\\\", "\\")


def _parse_dt(value: str) -> tuple[date | None, str]:
    value = value.strip()
    try:
        if "T" in value:
            dt = datetime.strptime(value[:15], "%Y%m%dT%H%M%S")
            return dt.date(), dt.strftime("%H:%M")
        return datetime.strptime(value[:8], "%Y%m%d").date(), ""
    except ValueError:
        return None, ""


def parse(text: str, feed: dict) -> list[Event]:
    events: list[Event] = []
    cur: dict[str, str] | None = None
    for line in _unfold(text):
        if line == "BEGIN:VEVENT":
            cur = {}
        elif line == "END:VEVENT" and cur is not None:
            d, t = _parse_dt(cur.get("DTSTART", ""))
            if d:
                loc = _unescape(cur.get("LOCATION", ""))
                venue = loc.split(",")[0].strip() if loc else feed.get("name", "")
                events.append(Event(
                    date=d,
                    time=t,
                    venue=venue,
                    city=feed.get("city", ""),
                    title=_unescape(cur.get("SUMMARY", "")).strip(),
                    details=_unescape(cur.get("DESCRIPTION", ""))[:300],
                    url=cur.get("URL", ""),
                    sources=[f"ical:{feed.get('name', 'feed')}"],
                    tags=[feed["category"]] if feed.get("category") else [],
                ))
            cur = None
        elif cur is not None and ":" in line:
            name, value = line.split(":", 1)
            cur[name.split(";")[0].upper()] = value
    return events


def fetch(feeds: list[dict], fetcher: Fetcher) -> list[Event]:
    events: list[Event] = []
    for feed in feeds or []:
        text = fetcher.text(feed["url"])
        if text:
            got = parse(text, feed)
            log.info("iCal %s: %d events", feed.get("name"), len(got))
            events.extend(got)
    return events
