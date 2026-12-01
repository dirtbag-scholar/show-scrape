"""Write subscribable .ics feeds (RFC 5545) without extra dependencies."""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .models import Event, norm

LA_VTIMEZONE = """BEGIN:VTIMEZONE
TZID:America/Los_Angeles
BEGIN:DAYLIGHT
TZOFFSETFROM:-0800
TZOFFSETTO:-0700
TZNAME:PDT
DTSTART:19700308T020000
RRULE:FREQ=YEARLY;BYMONTH=3;BYDAY=2SU
END:DAYLIGHT
BEGIN:STANDARD
TZOFFSETFROM:-0700
TZOFFSETTO:-0800
TZNAME:PST
DTSTART:19701101T020000
RRULE:FREQ=YEARLY;BYMONTH=11;BYDAY=1SU
END:STANDARD
END:VTIMEZONE"""

ICON = {"following": "★", "discover": "◇", "salsa": "💃"}
TIME_RE = re.compile(r"(\d{1,2})(?::(\d{2}))?\s*(am|pm)?", re.I)


def parse_time(text: str) -> tuple[int, int] | None:
    """'8pm/9pm' -> (20, 0); '20:00' -> (20, 0); '' -> None."""
    if not text:
        return None
    m = TIME_RE.search(text)
    if not m:
        return None
    h, mnt, ampm = int(m.group(1)), int(m.group(2) or 0), (m.group(3) or "").lower()
    if not ampm:
        # The List's "8pm/9pm" puts am/pm on the last value; plain "8" means evening.
        tail = re.search(r"(am|pm)", text, re.I)
        ampm = tail.group(1).lower() if tail else ("" if ":" in text and h > 12 else "pm" if h < 12 else "")
    if ampm == "pm" and h < 12:
        h += 12
    if ampm == "am" and h == 12:
        h = 0
    if 0 <= h < 24 and 0 <= mnt < 60:
        return h, mnt
    return None


def _esc(s: str) -> str:
    return s.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def _fold(line: str) -> str:
    out, cur = [], ""
    for ch in line:
        if len((cur + ch).encode("utf-8")) > 74:
            out.append(cur)
            cur = " " + ch
        else:
            cur += ch
    out.append(cur)
    return "\r\n".join(out)


def summary(e: Event) -> str:
    icon = ICON.get(e.category, "")
    who = ", ".join(e.followed) if e.category == "following" and e.followed else e.display_title
    if len(who) > 80:
        who = who[:77] + "…"
    return f"{icon} {who} @ {e.venue}".strip()


def description(e: Event) -> str:
    parts = []
    if e.performers:
        parts.append("Lineup: " + ", ".join(e.performers))
    if e.title and norm(e.headliner) not in norm(e.title):
        parts.append(e.title)
    if e.reasons:
        parts.append("Why: " + " | ".join(e.reasons))
    if e.details:
        parts.append(e.details)
    if e.url:
        parts.append(e.url)
    parts.append("Sources: " + ", ".join(e.sources))
    return "\n".join(parts)


def vevent(e: Event, stamp: str, tz: str) -> list[str]:
    lines = ["BEGIN:VEVENT", f"UID:{e.uid}", f"DTSTAMP:{stamp}"]
    t = parse_time(e.time)
    if t and e.area == "bay":
        start = datetime(e.date.year, e.date.month, e.date.day, *t)
        end = start + timedelta(hours=3)
        lines += [f"DTSTART;TZID={tz}:{start:%Y%m%dT%H%M%S}", f"DTEND;TZID={tz}:{end:%Y%m%dT%H%M%S}"]
    else:
        nxt = e.date + timedelta(days=1)
        lines += [f"DTSTART;VALUE=DATE:{e.date:%Y%m%d}", f"DTEND;VALUE=DATE:{nxt:%Y%m%d}",
                  "TRANSP:TRANSPARENT"]
    loc = ", ".join(x for x in (e.venue, e.city, e.region) if x)
    lines += [f"SUMMARY:{_esc(summary(e))}", f"LOCATION:{_esc(loc)}",
              f"DESCRIPTION:{_esc(description(e))}", f"CATEGORIES:{e.category.upper()}"]
    if e.url:
        lines.append(f"URL:{e.url}")
    lines.append("END:VEVENT")
    return lines


def render(events: list[Event], name: str, tz: str = "America/Los_Angeles") -> str:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//show-scrape//EN", "CALSCALE:GREGORIAN",
             "METHOD:PUBLISH", f"X-WR-CALNAME:{_esc(name)}", f"X-WR-TIMEZONE:{tz}",
             "REFRESH-INTERVAL;VALUE=DURATION:PT12H", "X-PUBLISHED-TTL:PT12H"]
    if tz == "America/Los_Angeles":
        lines += LA_VTIMEZONE.split("\n")
    for e in events:
        lines += vevent(e, stamp, tz)
    lines.append("END:VCALENDAR")
    return "\r\n".join(_fold(l) for l in lines) + "\r\n"


FEEDS = {
    "all.ics": ("Shows — everything", None),
    "following.ics": ("Shows — artists I follow", "following"),
    "discover.ics": ("Shows — might like", "discover"),
    "salsa.ics": ("Shows — salsa", "salsa"),
}


def write_feeds(events: list[Event], outdir: Path, tz: str) -> list[Path]:
    outdir.mkdir(parents=True, exist_ok=True)
    written = []
    for fname, (name, cat) in FEEDS.items():
        subset = [e for e in events if cat is None or e.category == cat]
        p = outdir / fname
        p.write_text(render(subset, name, tz), encoding="utf-8", newline="")
        written.append(p)
    return written
