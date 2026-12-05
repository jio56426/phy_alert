"""Shared polite User-Agent and robots.txt checker."""

from __future__ import annotations

import threading
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

import requests

USER_AGENT = (
    "PhyAlert/1.0 (Non-commercial student workshop aggregator; "
    "+https://github.com/phy_alert)"
)

_CACHE_LOCK = threading.Lock()
_ROBOTS_CACHE: dict[str, RobotFileParser | None] = {}


def is_allowed_by_robots(url: str, timeout: int = 5) -> bool:
    """Return True if robots.txt allows fetching url, False if explicitly disallowed."""
    parts = urlsplit(url)
    if not parts.scheme or not parts.netloc:
        return True

    origin = f"{parts.scheme}://{parts.netloc}"
    with _CACHE_LOCK:
        if origin in _ROBOTS_CACHE:
            rp = _ROBOTS_CACHE[origin]
            return True if rp is None else rp.can_fetch(USER_AGENT, url)

    robots_url = f"{origin}/robots.txt"
    rp: RobotFileParser | None = None
    try:
        resp = requests.get(
            robots_url,
            headers={"User-Agent": USER_AGENT},
            timeout=timeout,
        )
        if resp.status_code == 200 and resp.text:
            parsed = RobotFileParser()
            parsed.parse(resp.text.splitlines())
            rp = parsed
    except Exception:
        rp = None

    with _CACHE_LOCK:
        _ROBOTS_CACHE[origin] = rp

    return True if rp is None else rp.can_fetch(USER_AGENT, url)
