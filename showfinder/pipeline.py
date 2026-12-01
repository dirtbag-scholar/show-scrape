"""Collect → merge → filter by area → classify/score."""
from __future__ import annotations

import logging
import os
from collections import defaultdict
from datetime import date, timedelta

from .areas import assign_area, load_areas
from .config import Settings
from .http import Fetcher
from .lastfm import LastFM
from .models import Event, norm
from .scoring import Scorer
from .sources import bandsintown, ical, songkick, thelist
from .state import Cache, State

log = logging.getLogger(__name__)


def collect(settings: Settings, fetcher: Fetcher, cache: Cache, today: date) -> list[Event]:
    src = settings.get("sources", {})
    events: list[Event] = []
    report: dict[str, int] = {}

    def add(name: str, got: list[Event]):
        report[name] = report.get(name, 0) + len(got)
        events.extend(got)

    if src.get("thelist", {}).get("enabled"):
        add("thelist", thelist.fetch(src["thelist"], fetcher, today))
    if src.get("songkick_metro", {}).get("enabled"):
        add("songkick_metro", songkick.fetch_metro(src["songkick_metro"], fetcher))
    if src.get("ical_feeds"):
        add("ical", ical.fetch(src["ical_feeds"], fetcher))

    sk = src.get("songkick_artists", {})
    if sk.get("enabled"):
        targets = settings.artists if sk.get("scope", "all") == "all" else \
            [a for a in settings.artists if "anywhere" in a.tags]
        for a in targets:
            add("songkick_artists", songkick.fetch_artist(a, fetcher, cache))

    app_id = os.environ.get("BANDSINTOWN_APP_ID", "")
    if src.get("bandsintown", {}).get("enabled") and app_id:
        for a in settings.artists:
            add("bandsintown", bandsintown.fetch_artist(a, app_id, fetcher))

    for name, n in report.items():
        log.info("source %-16s %5d events", name, n)
    settings.raw["_source_report"] = report
    return events


def merge(events: list[Event]) -> list[Event]:
    """Merge the same show reported by several sources."""
    groups: dict[tuple, list[Event]] = defaultdict(list)
    for e in events:
        groups[(e.date, norm(e.venue)[:12])].append(e)
    out: list[Event] = []
    for evs in groups.values():
        merged: list[Event] = []
        for e in evs:
            pk = {norm(p) for p in e.performers} or {norm(e.title)}
            target = None
            for m in merged:
                mk = {norm(p) for p in m.performers} or {norm(m.title)}
                if pk & mk:
                    target = m
                    break
            if target is None:
                merged.append(e)
                continue
            seen = {norm(p) for p in target.performers}
            target.performers += [p for p in e.performers if norm(p) not in seen]
            target.sources = sorted(set(target.sources) | set(e.sources))
            for attr in ("city", "time", "details", "url", "title", "region", "country"):
                if not getattr(target, attr) and getattr(e, attr):
                    setattr(target, attr, getattr(e, attr))
            if target.lat is None and e.lat is not None:
                target.lat, target.lon = e.lat, e.lon
            target.tags = sorted(set(target.tags) | set(e.tags))
        out.extend(merged)
    return out


def classify(events: list[Event], settings: Settings, scorer: Scorer, state: State, today: date) -> list[Event]:
    areas = load_areas(settings.get("areas", {}))
    min_score = float(settings["scoring"].get("min_score", 30))
    scorer.note_cobills(events)
    kept: list[Event] = []
    for e in events:
        followed = scorer.followed_in(e)
        area = assign_area(e, followed, areas)
        if area is None:
            continue
        # A tagged artist's show outside the Bay only counts for that artist.
        if area != "bay" and not followed:
            continue
        e.area = area
        e.followed = [a.name for a in followed]
        score, reasons, salsa = scorer.score_event(e)
        if salsa and "salsa" not in e.tags:
            e.tags.append("salsa")
        if followed:
            e.category = "following"
            # Openers worth noting (similar/genre match), not just "shares a bill".
            e.reasons = [r for r in reasons if "similar to" in r or "tags:" in r]
        elif area == "bay" and salsa:
            e.category = "salsa"
            e.score, e.reasons = score, reasons
        elif area == "bay" and score >= min_score:
            e.category = "discover"
            e.score, e.reasons = score, reasons
        else:
            continue
        e.first_seen = state.first_seen.setdefault(e.key, today.isoformat())
        kept.append(e)
    kept.sort(key=lambda e: (e.date, e.venue))
    return kept


def run(settings: Settings, today: date, fetcher: Fetcher | None = None) -> list[Event]:
    req = settings.get("request", {})
    fetcher = fetcher or Fetcher(req.get("user_agent", "show-scrape"), req.get("delay_seconds", 1.0),
                                 req.get("timeout_seconds", 30), req.get("host_delays"))
    data = settings.root / "data"
    cache = Cache(data / "cache.json")
    state = State(data / "state.json")
    sc = settings.get("scoring", {})
    lfm = LastFM(os.environ.get("LASTFM_API_KEY", ""), fetcher, cache, sc.get("cache_days", 30))
    scorer = Scorer(
        artists=settings.artists,
        genres=settings.genres,
        lastfm=lfm,
        weights=sc.get("weights", {}),
        similar_per_artist=int(sc.get("similar_per_artist", 100)),
        max_tag_lookups=int(sc.get("max_tag_lookups_per_run", 600)),
        salsa_keywords=settings.get("salsa", {}).get("keywords", []),
        salsa_venues=settings.get("salsa", {}).get("venues", []),
    )
    try:
        scorer.build_similarity()
        raw = collect(settings, fetcher, cache, today)
        end = today + timedelta(days=int(settings.get("horizon_days", 180)))
        window = [e for e in raw if today <= e.date <= end]
        merged = merge(window)
        log.info("%d raw → %d in window → %d after merge", len(raw), len(window), len(merged))
        events = classify(merged, settings, scorer, state, today)
    finally:
        cache.save()
    state.prune({e.key for e in events})
    state.save()
    return events
