"""Master pipeline runner: scrape, normalize, classify, deduplicate, and persist."""

from __future__ import annotations

import json
import os
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape as xml_escape

from dotenv import load_dotenv

from pipeline.classify import classify_event
from pipeline.dedupe import deduplicate_events
from pipeline.normalize import normalize_event
from scrapers.global_india_html import fetch_all_global_india
from scrapers.indico_adapter import fetch_all_indico
from scrapers.kolkata_wb_html import fetch_all_kolkata_wb
from scrapers.rss_adapter import fetch_all_rss

load_dotenv()

ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT_DIR / "data"
SITE_DATA_DIR = ROOT_DIR / "site" / "data"

WORKSHOPS_PATH = DATA_DIR / "workshops.json"
SEEN_IDS_PATH = DATA_DIR / "seen_ids.json"
HEALTH_PATH = DATA_DIR / "health.json"


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _load_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        with path.open("r", encoding="utf-8") as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError):
        return default


def _save_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2, ensure_ascii=False)
        f.write("\n")


def _write_rss_feed(workshops: list[dict[str, Any]], path: Path, limit: int = 50) -> None:
    """Write a static RSS 2.0 feed of tracked workshops into site/feed.xml."""
    path.parent.mkdir(parents=True, exist_ok=True)
    sorted_items = sorted(
        workshops,
        key=lambda e: (e.get("first_seen_utc") or "", e.get("start_date") or ""),
        reverse=True,
    )[:limit]

    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<rss version="2.0">',
        "  <channel>",
        "    <title>phy_alert — Astrophysics &amp; Physics Workshop Tracker</title>",
        "    <link>./</link>",
        "    <description>Verified astrophysics and physics workshops across Online, Kolkata/Howrah, and West Bengal.</description>",
    ]
    for ev in sorted_items:
        title = xml_escape(ev.get("title") or "Untitled")
        link = xml_escape(ev.get("url") or "")
        guid = xml_escape(ev.get("id") or link)
        dates = ev.get("start_date") or "Date TBA"
        if ev.get("end_date") and ev.get("end_date") != ev.get("start_date"):
            dates = f"{dates} to {ev['end_date']}"
        desc = xml_escape(
            f"{dates} | {ev.get('mode', 'offline')} | {ev.get('region_bucket', 'global')} | "
            f"{ev.get('source_name', '')} | cost: {ev.get('cost_hint', 'unknown')}"
        )
        lines.extend([
            "    <item>",
            f"      <title>{title}</title>",
            f"      <link>{link}</link>",
            f"      <guid isPermaLink=\"false\">{guid}</guid>",
            f"      <description>{desc}</description>",
            "    </item>",
        ])
    lines.extend(["  </channel>", "</rss>"])
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _merge_health(
    prev_health: dict[str, Any],
    current_health: dict[str, dict[str, Any]],
) -> dict[str, dict[str, Any]]:
    merged: dict[str, dict[str, Any]] = {}
    for name, curr in current_health.items():
        old = prev_health.get(name, {})
        if curr.get("status") == "ok":
            last_ok = curr.get("checked_utc") or _utc_now_iso()
            consecutive_failures = 0
        elif curr.get("status") == "skipped":
            last_ok = old.get("last_ok_utc")
            consecutive_failures = 0
        else:
            last_ok = old.get("last_ok_utc")
            consecutive_failures = int(old.get("consecutive_failures", 0)) + 1

        merged[name] = {
            "source_name": name,
            "url": curr.get("url"),
            "status": curr.get("status", "error"),
            "http_status": curr.get("http_status"),
            "count": int(curr.get("count", 0)),
            "error": curr.get("error"),
            "checked_utc": curr.get("checked_utc"),
            "last_ok_utc": last_ok,
            "consecutive_failures": consecutive_failures,
        }
    return merged


def run_pipeline() -> dict[str, Any]:
    """Execute the full scraping and processing pipeline."""
    prev_seen: dict[str, str] = _load_json(SEEN_IDS_PATH, {})
    prev_health: dict[str, Any] = _load_json(HEALTH_PATH, {})

    raw_events: list[dict[str, Any]] = []
    combined_health: dict[str, dict[str, Any]] = {}

    for fetcher in (
        fetch_all_indico,
        fetch_all_rss,
        fetch_all_kolkata_wb,
        fetch_all_global_india,
    ):
        try:
            events, health_map = fetcher()
            raw_events.extend(events)
            combined_health.update(health_map)
        except Exception as exc:
            print(f"[run_all] Scraper module {fetcher.__name__} failed: {exc}")

    processed: list[dict[str, Any]] = []
    for raw in raw_events:
        strict_filter = bool(raw.get("_strict_filter", False))
        extra_text = str(raw.get("_extra_text") or "")
        normalized = normalize_event(raw)
        if not normalized.get("title") or not normalized.get("url"):
            continue
        classified = classify_event(
            normalized,
            strict_filter=strict_filter,
            extra_text=extra_text,
        )
        if classified is not None:
            processed.append(classified)

    deduped = deduplicate_events(processed)

    # Preserve first_seen_utc for previously seen events and detect new ones
    new_events: list[dict[str, Any]] = []
    updated_seen = dict(prev_seen)
    now_iso = _utc_now_iso()

    for event in deduped:
        eid = event["id"]
        if eid in updated_seen:
            event["first_seen_utc"] = updated_seen[eid]
        else:
            event["first_seen_utc"] = event.get("first_seen_utc") or now_iso
            updated_seen[eid] = event["first_seen_utc"]
            new_events.append(event)

    # Sort by start_date ascending (nulls last), then title
    deduped.sort(key=lambda e: (e.get("start_date") is None, e.get("start_date") or "9999-12-31", e.get("title", "")))

    merged_health = _merge_health(prev_health, combined_health)

    _save_json(WORKSHOPS_PATH, deduped)
    _save_json(SEEN_IDS_PATH, updated_seen)
    _save_json(HEALTH_PATH, merged_health)

    SITE_DATA_DIR.mkdir(parents=True, exist_ok=True)
    shutil.copy2(WORKSHOPS_PATH, SITE_DATA_DIR / "workshops.json")
    shutil.copy2(HEALTH_PATH, SITE_DATA_DIR / "health.json")
    _write_rss_feed(deduped, ROOT_DIR / "site" / "feed.xml")

    seed_only = os.getenv("SEED_ONLY", "false").strip().lower() in {"1", "true", "yes"}
    if not seed_only:
        try:
            from pipeline.notify_telegram import send_notifications

            send_notifications(new_events, merged_health)
        except ImportError:
            pass

    return {
        "raw_count": len(raw_events),
        "deduped_count": len(deduped),
        "new_count": len(new_events),
        "sources_checked": len(merged_health),
        "seed_only": seed_only,
    }


if __name__ == "__main__":
    summary = run_pipeline()
    print(
        f"Pipeline complete: raw={summary['raw_count']} "
        f"deduped={summary['deduped_count']} "
        f"new={summary['new_count']} "
        f"sources={summary['sources_checked']} "
        f"seed_only={summary['seed_only']}"
    )
