"""Tier 1 Indico JSON API adapter."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

import requests

from scrapers.robots import USER_AGENT, is_allowed_by_robots

REQUEST_TIMEOUT = 15

INDICO_SOURCES = [
    {
        "name": "SINP Kolkata (Indico)",
        "base_url": "https://indico.saha.ac.in",
        "region_bucket": "kolkata_howrah",
        "strict_filter": False,
    },
    {
        "name": "VECC Kolkata (Indico)",
        "base_url": "https://events.vecc.gov.in",
        "region_bucket": "kolkata_howrah",
        "strict_filter": False,
    },
    {
        "name": "IUCAA GW (Indico)",
        "base_url": "https://events.gw.iucaa.in",
        "region_bucket": "india_other",
        "strict_filter": False,
    },
    {
        "name": "ICTP Trieste (Indico)",
        "base_url": "https://indico.ictp.it",
        "region_bucket": "global",
        "strict_filter": False,
    },
    {
        "name": "Perimeter Institute (Indico)",
        "base_url": "https://events.perimeterinstitute.ca",
        "region_bucket": "global",
        "strict_filter": False,
    },
]


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def fetch_indico_source(source: dict[str, Any]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Fetch upcoming events from a single Indico portal."""
    name = source["name"]
    base_url = source["base_url"].rstrip("/")
    export_url = f"{base_url}/export/categ/0.json?from=today&pretty=yes"
    headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}

    health: dict[str, Any] = {
        "source_name": name,
        "url": export_url,
        "status": "error",
        "http_status": None,
        "count": 0,
        "error": None,
        "checked_utc": _utc_now_iso(),
    }

    events: list[dict[str, Any]] = []
    try:
        if not is_allowed_by_robots(export_url):
            health["status"] = "skipped"
            health["error"] = "Disallowed by robots.txt"
            return [], health

        resp = requests.get(export_url, headers=headers, timeout=REQUEST_TIMEOUT)
        health["http_status"] = resp.status_code
        resp.raise_for_status()
        payload = resp.json()
        results = payload.get("results") or []

        for item in results:
            title = (item.get("title") or "").strip()
            event_url = (item.get("url") or "").strip()
            if not title or not event_url:
                continue

            location_parts = [
                (item.get("location") or "").strip(),
                (item.get("address") or "").strip(),
                (item.get("room") or "").strip(),
            ]
            location_text = ", ".join(p for p in location_parts if p)

            events.append({
                "title": title,
                "source_name": name,
                "source_tier": 1,
                "url": event_url,
                "start_date": item.get("startDate"),
                "end_date": item.get("endDate"),
                "registration_deadline": None,
                "mode": "offline",
                "region_bucket": source["region_bucket"],
                "location_text": location_text,
                "topics": [],
                "cost_hint": "unknown",
                "_strict_filter": source["strict_filter"],
                "_extra_text": (item.get("description") or "")[:500],
            })

        health["status"] = "ok"
        health["count"] = len(events)
    except Exception as exc:
        health["error"] = f"{type(exc).__name__}: {exc}"

    return events, health


def fetch_all_indico() -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]]]:
    """Fetch upcoming events from all configured Indico portals."""
    all_events: list[dict[str, Any]] = []
    health_map: dict[str, dict[str, Any]] = {}

    for source in INDICO_SOURCES:
        events, health = fetch_indico_source(source)
        all_events.extend(events)
        health_map[source["name"]] = health

    return all_events, health_map


if __name__ == "__main__":
    events, health_map = fetch_all_indico()
    for name, h in health_map.items():
        err = f" | err={h['error']}" if h.get("error") else ""
        print(f"[Indico] {name}: status={h['status']} http={h['http_status']} count={h['count']}{err}")
    print(f"Total Indico events fetched: {len(events)}")
