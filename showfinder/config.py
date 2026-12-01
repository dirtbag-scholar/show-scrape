from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from .models import norm

ROOT = Path(__file__).resolve().parent.parent


@dataclass
class Artist:
    name: str
    tags: list[str] = field(default_factory=list)
    aliases: list[str] = field(default_factory=list)
    songkick_url: str = ""
    spotify_id: str = ""

    @property
    def keys(self) -> set[str]:
        return {norm(self.name), *(norm(a) for a in self.aliases)} - {""}


@dataclass
class Genres:
    like: dict[str, float] = field(default_factory=dict)
    dislike: dict[str, float] = field(default_factory=dict)
    aliases: dict[str, str] = field(default_factory=dict)

    def canon(self, tag: str) -> str:
        t = tag.strip().lower()
        return self.aliases.get(t, t)


@dataclass
class Settings:
    raw: dict[str, Any]
    artists: list[Artist]
    genres: Genres
    root: Path

    def __getitem__(self, key: str) -> Any:
        return self.raw[key]

    def get(self, key: str, default: Any = None) -> Any:
        return self.raw.get(key, default)

    @property
    def tz(self) -> str:
        return self.raw.get("timezone", "America/Los_Angeles")


def _load_yaml(path: Path) -> Any:
    if not path.exists():
        return {}
    with path.open(encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def _weighted(entries: list[Any] | None, genres: Genres) -> dict[str, float]:
    out: dict[str, float] = {}
    for e in entries or []:
        if isinstance(e, str):
            out[genres.canon(e)] = 1.0
        elif isinstance(e, dict) and e.get("tag"):
            out[genres.canon(str(e["tag"]))] = float(e.get("weight", 1.0))
    return out


def load_artists(path: Path) -> list[Artist]:
    data = _load_yaml(path)
    items = data.get("artists", []) if isinstance(data, dict) else data
    artists = []
    for item in items or []:
        if isinstance(item, str):
            artists.append(Artist(name=item))
        elif isinstance(item, dict) and item.get("name"):
            artists.append(
                Artist(
                    name=str(item["name"]),
                    tags=[str(t).lower() for t in item.get("tags") or []],
                    aliases=[str(a) for a in item.get("aliases") or []],
                    songkick_url=item.get("songkick_url") or "",
                    spotify_id=item.get("spotify_id") or "",
                )
            )
    return artists


def load(root: Path | None = None) -> Settings:
    root = root or ROOT
    raw = _load_yaml(root / "config.yaml")
    gdata = _load_yaml(root / "genres.yaml")
    genres = Genres(aliases={str(k).lower(): str(v).lower() for k, v in (gdata.get("aliases") or {}).items()})
    genres.like = _weighted(gdata.get("like"), genres)
    genres.dislike = _weighted(gdata.get("dislike"), genres)
    return Settings(raw=raw, artists=load_artists(root / "artists.yaml"), genres=genres, root=root)
