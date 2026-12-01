"""Small JSON-backed stores kept in the repo (committed by the workflow)."""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any


class JsonStore:
    def __init__(self, path: Path):
        self.path = path
        self.data: dict[str, Any] = {}
        if path.exists():
            try:
                self.data = json.loads(path.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                self.data = {}

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, indent=1, sort_keys=True, ensure_ascii=False), encoding="utf-8")
        tmp.replace(self.path)


class Cache(JsonStore):
    """Key/value cache with per-entry timestamps."""

    def get(self, key: str, max_age_days: float = 30) -> Any:
        entry = self.data.get(key)
        if not entry:
            return None
        if time.time() - entry.get("t", 0) > max_age_days * 86400:
            return None
        return entry.get("v")

    def set(self, key: str, value: Any) -> None:
        self.data[key] = {"t": int(time.time()), "v": value}


class State(JsonStore):
    """Tracks when each show was first seen and when the newsletter last went out."""

    @property
    def first_seen(self) -> dict[str, str]:
        return self.data.setdefault("first_seen", {})

    @property
    def last_sent(self) -> str:
        return self.data.get("last_sent", "")

    @last_sent.setter
    def last_sent(self, value: str) -> None:
        self.data["last_sent"] = value

    def prune(self, keep_keys: set[str]) -> None:
        self.data["first_seen"] = {k: v for k, v in self.first_seen.items() if k in keep_keys}
