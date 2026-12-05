"""Tier 1 RSS, Atom, and iCalendar feed adapter."""

from __future__ import annotations

import json
import os
import re
from datetime import datetime, timezone
from typing import Any

import feedparser
import requests
from bs4 import BeautifulSoup
from dotenv import load_dotenv
from icalendar import Calendar

from scrapers.robots import USER_AGENT, is_allowed_by_robots

load_dotenv()

REQUEST_TIMEOUT = 15

RSS_SOURCES = [
    {
        "name": "CADC Astronomy Meetings (RSS)",
        "url": "https://www.cadc-ccda.hia-iha.nrc-cnrc.gc.ca/meetings/rssFeed",
        "region_bucket": "global",
        "strict_filter": False,
        "source_tier": 1,
    },
    {
        "name": "USRA / LPI Planetary Sciences (RSS)",
        "url": "https://www.hou.usra.edu/meetings/calendar/rss.xml",
        "region_bucket": "global",
        "strict_filter": False,
        "source_tier": 1,
    },
    {
        "name": "EGU Meetings (RSS)",
        "url": "https://www.egu.eu/meetings/rss/",
        "region_bucket": "global",
        "strict_filter": True,
        "source_tier": 1,
    },
    {
        "name": "MPS Solar System Seminars (RSS)",
        "url": "https://www.mps.mpg.de/news/seminars.rss",
        "region_bucket": "global",
        "strict_filter": False,
        "source_tier": 1,
    },
]


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _strip_html(text: str | None) -> str:
    if not text:
        return ""
    return re.sub(r"\s+", " ", BeautifulSoup(text, "html.parser").get_text(" ")).strip()


def _load_env_feeds(env_var: str, label_prefix: str) -> list[dict[str, Any]]:
    raw = os.getenv(env_var, "").strip()
    if not raw:
        return []
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        return []

    feeds: list[dict[str, Any]] = []
    if isinstance(parsed, list):
        for idx, item in enumerate(parsed, start=1):
            if isinstance(item, str) and item.strip():
                feeds.append({
                    "name": f"{label_prefix} #{idx}",
                    "url": item.strip(),
                    "region_bucket": "global",
                    "strict_filter": True,
                    "source_tier": 4,
                })
            elif isinstance(item, dict) and item.get("url"):
                feeds.append({
                    "name": item.get("name") or f"{label_prefix} #{idx}",
                    "url": str(item["url"]).strip(),
                    "region_bucket": item.get("region_bucket", "global"),
                    "strict_filter": bool(item.get("strict_filter", True)),
                    "source_tier": int(item.get("source_tier", 4)),
                })
    return feeds


def _parse_ical(content: bytes, source: dict[str, Any]) -> list[dict[str, Any]]:
    cal = Calendar.from_ical(content)
    events: list[dict[str, Any]] = []
    for component in cal.walk():
        if component.name != "VEVENT":
            continue
        title = str(component.get("summary") or "").strip()
        url = str(component.get("url") or source["url"]).strip()
        if not title:
            continue

        dtstart = component.get("dtstart")
        dtend = component.get("dtend")
        start_val = dtstart.dt if dtstart else None
        end_val = dtend.dt if dtend else None
        location = str(component.get("location") or "").strip()
        desc = _strip_html(str(component.get("description") or ""))[:500]

        events.append({
            "title": title,
            "source_name": source["name"],
            "source_tier": source.get("source_tier", 1),
            "url": url,
            "start_date": start_val,
            "end_date": end_val,
            "registration_deadline": None,
            "mode": "offline",
            "region_bucket": source.get("region_bucket", "global"),
            "location_text": location,
            "topics": [],
            "cost_hint": "unknown",
            "_strict_filter": source.get("strict_filter", False),
            "_extra_text": desc,
        })
    return events


def _parse_feed(content: bytes, source: dict[str, Any]) -> list[dict[str, Any]]:
    parsed = feedparser.parse(content)
    events: list[dict[str, Any]] = []
    for entry in parsed.entries:
        title = _strip_html(entry.get("title"))
        url = (entry.get("link") or "").strip()
        if not title or not url:
            continue

        start_val = (
            entry.get("ev_startdate")
            or entry.get("published")
            or entry.get("updated")
        )
        end_val = entry.get("ev_enddate")
        location = _strip_html(entry.get("ev_location") or "")
        summary = _strip_html(entry.get("summary") or entry.get("description") or "")[:500]

        events.append({
            "title": title,
            "source_name": source["name"],
            "source_tier": source.get("source_tier", 1),
            "url": url,
            "start_date": start_val,
            "end_date": end_val,
            "registration_deadline": None,
            "mode": "offline",
            "region_bucket": source.get("region_bucket", "global"),
            "location_text": location,
            "topics": [],
            "cost_hint": "unknown",
            "_strict_filter": source.get("strict_filter", False),
            "_extra_text": summary,
        })
    return events


def fetch_rss_source(source: dict[str, Any]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Fetch and parse a single RSS/Atom or iCalendar feed."""
    name = source["name"]
    url = source["url"]
    is_private = source.get("source_tier") == 4
    safe_url = "[private-feed]" if is_private else url
    headers = {"User-Agent": USER_AGENT}
    health: dict[str, Any] = {
        "source_name": name,
        "url": safe_url,
        "status": "error",
        "http_status": None,
        "count": 0,
        "error": None,
        "checked_utc": _utc_now_iso(),
    }

    events: list[dict[str, Any]] = []
    try:
        if not is_private and not is_allowed_by_robots(url):
            health["status"] = "skipped"
            health["error"] = "Disallowed by robots.txt"
            return [], health

        resp = requests.get(url, headers=headers, timeout=REQUEST_TIMEOUT)
        health["http_status"] = resp.status_code
        resp.raise_for_status()

        content_type = (resp.headers.get("Content-Type") or "").lower()
        if "text/calendar" in content_type or url.lower().endswith(".ics") or resp.content.lstrip().startswith(b"BEGIN:VCALENDAR"):
            events = _parse_ical(resp.content, source)
        else:
            events = _parse_feed(resp.content, source)

        health["status"] = "ok"
        health["count"] = len(events)
    except Exception as exc:
        err_msg = f"{type(exc).__name__}: {exc}"
        if is_private:
            err_msg = err_msg.replace(url, "[private-feed]")
        health["error"] = err_msg

    return events, health


def fetch_all_rss() -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]]]:
    """Fetch all configured public and optional private RSS/iCal feeds."""
    sources = list(RSS_SOURCES)
    sources.extend(_load_env_feeds("KTN_FEEDS_JSON", "KTN Feed"))
    sources.extend(_load_env_feeds("GOOGLE_ALERTS_JSON", "Google Alert"))

    all_events: list[dict[str, Any]] = []
    health_map: dict[str, dict[str, Any]] = {}

    for source in sources:
        events, health = fetch_rss_source(source)
        all_events.extend(events)
        health_map[source["name"]] = health

    return all_events, health_map


if __name__ == "__main__":
    events, health_map = fetch_all_rss()
    for name, h in health_map.items():
        err = f" | err={h['error']}" if h.get("error") else ""
        print(f"[RSS] {name}: status={h['status']} http={h['http_status']} count={h['count']}{err}")
    print(f"Total RSS/iCal events fetched: {len(events)}")
