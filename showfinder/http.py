from __future__ import annotations

import logging
import time
from urllib.parse import urlparse

import requests

log = logging.getLogger(__name__)


class Fetcher:
    """Polite HTTP client: one session, per-host delay, simple retries."""

    def __init__(self, user_agent: str, delay: float = 1.0, timeout: float = 30,
                 host_delays: dict[str, float] | None = None):
        self.session = requests.Session()
        self.session.headers["User-Agent"] = user_agent
        self.delay = delay
        self.host_delays = host_delays or {}
        self.timeout = timeout
        self._last: dict[str, float] = {}

    def _wait(self, url: str) -> None:
        host = urlparse(url).netloc
        delay = self.host_delays.get(host, self.delay)
        last = self._last.get(host)
        if last is not None:
            gap = time.monotonic() - last
            if gap < delay:
                time.sleep(delay - gap)
        self._last[host] = time.monotonic()

    def get(self, url: str, params: dict | None = None, retries: int = 2) -> requests.Response | None:
        for attempt in range(retries + 1):
            self._wait(url)
            try:
                r = self.session.get(url, params=params, timeout=self.timeout)
            except requests.RequestException as e:
                log.warning("GET %s failed (%s)", url, e)
            else:
                if r.status_code == 200:
                    return r
                if r.status_code == 404:
                    return None
                log.warning("GET %s -> HTTP %s", url, r.status_code)
                if r.status_code not in (429, 500, 502, 503, 504):
                    return None
            time.sleep(2 * (attempt + 1))
        return None

    def text(self, url: str, params: dict | None = None) -> str | None:
        r = self.get(url, params=params)
        if r is None:
            return None
        if not r.encoding or r.encoding.lower() == "iso-8859-1":
            r.encoding = r.apparent_encoding or "utf-8"
        return r.text

    def json(self, url: str, params: dict | None = None):
        r = self.get(url, params=params)
        if r is None:
            return None
        try:
            return r.json()
        except ValueError:
            log.warning("GET %s returned invalid JSON", url)
            return None
