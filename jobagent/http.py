"""Polite HTTP client: identifies itself, rate-limits per host, retries on 5xx.

This agent only reads PUBLIC job-board endpoints that the platforms publish for
displaying their openings. It does not rotate IPs, spoof fingerprints or try to
get around bot protection. If a site blocks it, that source is skipped.
"""
from __future__ import annotations

import time
from urllib.parse import urlparse

import requests

USER_AGENT = "job-agent/0.1 (personal job search; +https://github.com/yiminzhou28/job-agent)"
_MIN_INTERVAL = 1.0  # seconds between requests to the same host
_last_hit: dict[str, float] = {}
_session = requests.Session()
_session.headers.update({"User-Agent": USER_AGENT, "Accept": "application/json, */*"})


class SourceBlocked(Exception):
    """Raised when a site answers 401/403/429 — we respect that and move on."""


def _wait(host: str) -> None:
    last = _last_hit.get(host, 0.0)
    delta = time.monotonic() - last
    if delta < _MIN_INTERVAL:
        time.sleep(_MIN_INTERVAL - delta)
    _last_hit[host] = time.monotonic()


def request(method: str, url: str, *, retries: int = 2, timeout: int = 30, **kw):
    host = urlparse(url).netloc
    for attempt in range(retries + 1):
        _wait(host)
        r = _session.request(method, url, timeout=timeout, **kw)
        if r.status_code in (401, 403, 429):
            raise SourceBlocked(f"{host} answered {r.status_code}; skipping this source")
        if r.status_code >= 500 and attempt < retries:
            time.sleep(2 ** attempt)
            continue
        r.raise_for_status()
        return r
    raise RuntimeError("unreachable")


def get_json(url: str, **kw):
    return request("GET", url, **kw).json()


def post_json(url: str, payload: dict, **kw):
    return request("POST", url, json=payload, **kw).json()


def get_text(url: str, **kw) -> str:
    return request("GET", url, **kw).text
