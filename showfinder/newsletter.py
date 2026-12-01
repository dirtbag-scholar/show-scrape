"""Render the weekly newsletter (HTML + plain text)."""
from __future__ import annotations

import html
from dataclasses import dataclass
from datetime import date, timedelta

from .models import Event


@dataclass
class Section:
    title: str
    events: list[Event]
    note: str = ""


def _since(e: Event, cutoff: date) -> bool:
    try:
        return date.fromisoformat(e.first_seen) > cutoff
    except ValueError:
        return False


def build_sections(events: list[Event], today: date, cfg: dict, last_sent: str = "") -> list[Section]:
    soon = today + timedelta(days=int(cfg.get("coming_up_days", 14)))
    cutoff = new_cutoff(today, last_sent)
    max_picks = int(cfg.get("max_picks", 25))

    following_bay = [e for e in events if e.category == "following" and e.area == "bay"]
    elsewhere = [e for e in events if e.category == "following" and e.area != "bay"]
    picks = [e for e in events if e.category == "discover" and e.date <= today + timedelta(days=60)]
    picks = sorted(picks, key=lambda e: (-e.score, e.date))[:max_picks]
    picks.sort(key=lambda e: e.date)
    salsa = [e for e in events if e.category == "salsa" and e.date <= soon]

    return [
        Section("This week & next", [e for e in following_bay if e.date <= soon],
                "Artists you follow, playing the Bay soon."),
        Section("Just announced", [e for e in following_bay + elsewhere if _since(e, cutoff) and e.date > soon],
                "New since the last newsletter."),
        Section("You might like", picks, "Bay shows by artists you don't follow yet, best matches first."),
        Section("Salsa", salsa, "Salsa, bachata and Latin dance in the next two weeks."),
        Section("Later in the Bay", [e for e in following_bay if e.date > soon and not _since(e, cutoff)]),
        Section("On tour elsewhere", [e for e in elsewhere if not _since(e, cutoff)],
                "Artists tagged `anywhere`."),
    ]


def _when(e: Event) -> str:
    s = e.date.strftime("%a %b %-d")
    return f"{s}, {e.time}" if e.time else s


def _where(e: Event) -> str:
    return ", ".join(x for x in (e.venue, e.city) if x)


def new_cutoff(today: date, last_sent: str) -> date:
    """Shows first seen after this date count as new. On the very first
    newsletter nothing is flagged, since everything was just discovered."""
    try:
        return date.fromisoformat(last_sent)
    except ValueError:
        return today


def render_html(sections: list[Section], today: date, cfg: dict, stats: dict, last_sent: str = "") -> str:
    cutoff = new_cutoff(today, last_sent)
    esc = html.escape
    site = cfg.get("site_url", "").rstrip("/")
    out = [
        '<div style="font-family:Arial,Helvetica,sans-serif;font-size:14px;line-height:1.45;'
        'max-width:720px;margin:0 auto;color:#1a1a1a">',
        f'<h1 style="font-size:22px;margin:0 0 4px">{esc(cfg.get("title", "Shows"))}</h1>',
        f'<div style="color:#666;margin-bottom:18px">Week of {today.strftime("%B %-d, %Y")}</div>',
    ]
    for s in sections:
        if not s.events:
            continue
        out.append(f'<h2 style="font-size:17px;border-bottom:1px solid #ddd;padding-bottom:4px;'
                   f'margin:24px 0 6px">{esc(s.title)} <span style="color:#888;font-weight:normal">'
                   f'({len(s.events)})</span></h2>')
        if s.note:
            out.append(f'<div style="color:#777;font-size:12px;margin-bottom:8px">{esc(s.note)}</div>')
        for e in s.events:
            who = esc(e.display_title)
            if e.followed:
                for name in e.followed:
                    who = who.replace(esc(name), f"<b>{esc(name)}</b>")
            title = f'<a href="{esc(e.url)}" style="color:#1a1a1a">{who}</a>' if e.url else who
            new = ' <span style="background:#fde68a;border-radius:3px;padding:0 4px;font-size:11px">NEW</span>' \
                if _since(e, cutoff) else ""
            out.append('<div style="margin:0 0 10px">')
            out.append(f'<div>{title}{new}</div>')
            out.append(f'<div style="color:#555">{esc(_when(e))} · {esc(_where(e))}'
                       f'{" · " + esc(e.details) if e.details and len(e.details) < 60 else ""}</div>')
            if e.reasons:
                out.append(f'<div style="color:#2563eb;font-size:12px">{esc(" | ".join(e.reasons))}</div>')
            out.append("</div>")
    if not any(s.events for s in sections):
        out.append("<p>No matching shows this week.</p>")
    out.append('<div style="margin-top:28px;padding-top:10px;border-top:1px solid #ddd;color:#777;font-size:12px">')
    if site:
        links = " · ".join(f'<a href="{site}/{f}">{label}</a>' for f, label in
                           [("following.ics", "following"), ("discover.ics", "might like"),
                            ("salsa.ics", "salsa"), ("all.ics", "everything")])
        out.append(f"<div>Subscribe to calendars: {links}</div>")
    if stats:
        out.append("<div>Sources this run: " + ", ".join(f"{esc(k)} {v}" for k, v in stats.items()) + "</div>")
    out.append("</div></div>")
    return "\n".join(out)


def render_text(sections: list[Section], today: date, cfg: dict) -> str:
    lines = [f"{cfg.get('title', 'Shows')} — week of {today.strftime('%B %-d, %Y')}", ""]
    for s in sections:
        if not s.events:
            continue
        lines += [f"== {s.title} ({len(s.events)}) =="]
        for e in s.events:
            lines.append(f"- {_when(e)}: {e.display_title} @ {_where(e)}")
            if e.reasons:
                lines.append(f"    {' | '.join(e.reasons)}")
        lines.append("")
    site = cfg.get("site_url", "").rstrip("/")
    if site:
        lines.append(f"Calendars: {site}/following.ics  {site}/discover.ics  {site}/salsa.ics")
    return "\n".join(lines)


def subject(sections: list[Section], today: date, cfg: dict) -> str:
    soon = next((s for s in sections if s.title == "This week & next"), None)
    picks = next((s for s in sections if s.title == "You might like"), None)
    bits = []
    if soon and soon.events:
        bits.append(f"{len(soon.events)} from artists you follow")
    if picks and picks.events:
        bits.append(f"{len(picks.events)} picks")
    tail = " — " + ", ".join(bits) if bits else ""
    return f"{cfg.get('title', 'Shows')}: week of {today.strftime('%b %-d')}{tail}"
