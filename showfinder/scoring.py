"""Decide which shows you'd care about and why."""
from __future__ import annotations

import logging
from dataclasses import dataclass, field

from .config import Artist, Genres
from .lastfm import LastFM
from .models import Event, norm

log = logging.getLogger(__name__)


@dataclass
class Scorer:
    artists: list[Artist]
    genres: Genres
    lastfm: LastFM
    weights: dict[str, float]
    similar_per_artist: int = 100
    max_tag_lookups: int = 600
    salsa_keywords: list[str] = field(default_factory=list)
    salsa_venues: list[str] = field(default_factory=list)

    def __post_init__(self):
        self.by_key: dict[str, Artist] = {}
        for a in self.artists:
            for k in a.keys:
                self.by_key[k] = a
        self.similar: dict[str, tuple[float, str]] = {}
        # performer (normalized) -> followed artists they share a bill with somewhere
        self.cobill: dict[str, set[str]] = {}
        self._tag_lookups = 0
        self._salsa_kw = [k.lower() for k in self.salsa_keywords]
        self._salsa_venues = {norm(v) for v in self.salsa_venues}

    # -- followed artists ---------------------------------------------------
    def followed_in(self, event: Event) -> list[Artist]:
        found: dict[str, Artist] = {}
        for p in event.performers:
            a = self.by_key.get(norm(p))
            if a:
                found[a.name] = a
        if not found and event.title:
            # Festivals / bills sometimes only list names in the title.
            t = f" {norm(event.title)} "
            for k, a in self.by_key.items():
                if len(k) >= 5 and f" {k} " in t:
                    found[a.name] = a
        return list(found.values())

    # -- similarity --------------------------------------------------------
    def build_similarity(self) -> None:
        if not self.lastfm.enabled:
            log.info("No LASTFM_API_KEY: discovery uses co-bills and genres only")
            return
        for a in self.artists:
            for name, match in self.lastfm.similar(a.name, self.similar_per_artist).items():
                if name in self.by_key:
                    continue
                if match > self.similar.get(name, (0.0, ""))[0]:
                    self.similar[name] = (match, a.name)
        log.info("Similarity map: %d artists", len(self.similar))

    def _tags(self, performer: str) -> dict[str, float]:
        if not self.lastfm.enabled or not (self.genres.like or self.genres.dislike or self._salsa_kw):
            return {}
        cached = self.lastfm.cache.get(f"lfm_tags:{norm(performer)}", self.lastfm.cache_days * 3)
        if cached is not None:
            return cached
        if self._tag_lookups >= self.max_tag_lookups:
            return {}
        self._tag_lookups += 1
        return self.lastfm.tags(performer)

    # -- salsa ---------------------------------------------------------------
    def is_salsa(self, event: Event, tags: dict[str, float] | None = None) -> bool:
        if "salsa" in event.tags or norm(event.venue) in self._salsa_venues:
            return True
        text = f"{event.title} {event.details} {' '.join(event.performers)}".lower()
        if any(k in text for k in self._salsa_kw):
            return True
        if tags and any(k in tags and tags[k] >= 0.3 for k in self._salsa_kw):
            return True
        return False

    # -- discovery score -------------------------------------------------------
    def note_cobills(self, events: list[Event]) -> None:
        """Remember who shares bills with artists you follow (e.g. their openers)."""
        for e in events:
            followed = [a.name for a in self.followed_in(e)]
            if not followed:
                continue
            for p in e.performers:
                k = norm(p)
                if k and k not in self.by_key:
                    self.cobill.setdefault(k, set()).update(followed)

    def score_performer(self, performer: str) -> tuple[float, list[str], dict]:
        w = self.weights
        score, reasons = 0.0, []
        key = norm(performer)

        match, via = self.similar.get(key, (0.0, ""))
        if match:
            score += w.get("similarity", 60) * match
            reasons.append(f"similar to {via} ({round(match * 100)}%)")

        tags = self._tags(performer)
        if tags and (self.genres.like or self.genres.dislike):
            canon = {}
            for t, v in tags.items():
                c = self.genres.canon(t)
                canon[c] = max(canon.get(c, 0.0), v)
            liked = {t: canon[t] * wt for t, wt in self.genres.like.items() if t in canon}
            disliked = {t: canon[t] * wt for t, wt in self.genres.dislike.items() if t in canon}
            if liked:
                score += w.get("genre", 35) * min(1.0, sum(liked.values()))
                reasons.append("tags: " + ", ".join(sorted(liked, key=liked.get, reverse=True)[:3]))
            if disliked:
                score -= w.get("dislike", 40) * min(1.0, sum(disliked.values()))
                reasons.append("but " + ", ".join(sorted(disliked)[:2]))

        mates = sorted(self.cobill.get(key, ()))
        if mates:
            score += w.get("cobill", 25)
            reasons.append("shares a bill with " + ", ".join(mates[:2]))
        return round(score, 1), reasons, tags

    def score_event(self, event: Event) -> tuple[float, list[str], bool]:
        """Best performer score for the event, the reasons, and whether it looks like salsa."""
        best, best_reasons, any_tags = 0.0, [], {}
        names = event.performers or ([event.title] if event.title else [])
        for p in names:
            if norm(p) in self.by_key:
                continue
            s, r, tags = self.score_performer(p)
            any_tags.update(tags or {})
            if s > best:
                best, best_reasons = s, [f"{p}: " + "; ".join(r)] if r else []
        return best, best_reasons, self.is_salsa(event, any_tags)
