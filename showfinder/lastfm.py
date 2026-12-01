"""Last.fm API: similar artists and artist tags (free key: https://www.last.fm/api/account/create)."""
from __future__ import annotations

import logging

from .http import Fetcher
from .models import norm
from .state import Cache

log = logging.getLogger(__name__)
API = "https://ws.audioscrobbler.com/2.0/"


class LastFM:
    def __init__(self, api_key: str, fetcher: Fetcher, cache: Cache, cache_days: float = 30):
        self.key = api_key
        self.fetcher = fetcher
        self.cache = cache
        self.cache_days = cache_days

    @property
    def enabled(self) -> bool:
        return bool(self.key)

    def _call(self, method: str, **params) -> dict | None:
        if not self.key:
            return None
        data = self.fetcher.json(API, params={"method": method, "api_key": self.key,
                                              "format": "json", "autocorrect": 1, **params})
        if not isinstance(data, dict) or "error" in data:
            return None
        return data

    def similar(self, artist: str, limit: int = 100) -> dict[str, float]:
        """Return {normalized name: match 0–1} for artists similar to `artist`."""
        ck = f"lfm_similar:{norm(artist)}:{limit}"
        cached = self.cache.get(ck, self.cache_days)
        if cached is not None:
            return cached
        data = self._call("artist.getsimilar", artist=artist, limit=limit)
        out: dict[str, float] = {}
        if data:
            for a in data.get("similarartists", {}).get("artist", []) or []:
                try:
                    out[norm(a["name"])] = round(float(a.get("match", 0)), 3)
                except (KeyError, ValueError, TypeError):
                    continue
            self.cache.set(ck, out)
        return out

    def tags(self, artist: str, top: int = 10) -> dict[str, float]:
        """Return {tag: weight 0–1} for the artist's top tags."""
        ck = f"lfm_tags:{norm(artist)}"
        cached = self.cache.get(ck, self.cache_days * 3)
        if cached is not None:
            return cached
        data = self._call("artist.gettoptags", artist=artist)
        out: dict[str, float] = {}
        if data is not None:
            for t in (data.get("toptags", {}).get("tag", []) or [])[:top]:
                try:
                    out[t["name"].strip().lower()] = round(int(t.get("count", 0)) / 100, 2)
                except (KeyError, ValueError, TypeError):
                    continue
            self.cache.set(ck, out)
        return out
