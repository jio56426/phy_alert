"""Telegram batched digest notifier (rate-limit safe)."""

from __future__ import annotations

import html
import os
import sys
import time
from typing import Any

import requests
from dotenv import load_dotenv

load_dotenv()

MAX_ITEMS_PER_MESSAGE = 8
RATE_LIMIT_SLEEP_SECONDS = 3
REQUEST_TIMEOUT = 15


def group_events(events: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    """Group new events into at most 3 digest buckets."""
    groups: dict[str, list[dict[str, Any]]] = {
        "[ONLINE]": [],
        "[KOLKATA / HOWRAH]": [],
        "[WEST BENGAL / INDIA]": [],
    }

    for ev in events:
        mode = ev.get("mode", "offline")
        region = ev.get("region_bucket", "global")
        if mode == "online":
            groups["[ONLINE]"].append(ev)
        elif region == "kolkata_howrah":
            groups["[KOLKATA / HOWRAH]"].append(ev)
        elif region in {"west_bengal", "india_other"}:
            groups["[WEST BENGAL / INDIA]"].append(ev)

    return {k: v for k, v in groups.items() if v}


def format_digest(header: str, events: list[dict[str, Any]]) -> str:
    """Format up to MAX_ITEMS_PER_MESSAGE events into a Telegram HTML message."""
    capped = events[:MAX_ITEMS_PER_MESSAGE]
    lines = [f"<b>{html.escape(header)}</b> ({len(events)} new)"]
    for ev in capped:
        title = html.escape(ev.get("title") or "Untitled")
        url = html.escape(ev.get("url") or "")
        date_str = html.escape(ev.get("start_date") or "Date TBA")
        source = html.escape(ev.get("source_name") or "")
        lines.append(f'• <a href="{url}">{title}</a>\n  <i>{date_str}</i> — {source}')

    if len(events) > MAX_ITEMS_PER_MESSAGE:
        extra = len(events) - MAX_ITEMS_PER_MESSAGE
        lines.append(f"\n<i>+{extra} more on the dashboard.</i>")

    return "\n\n".join(lines)


def format_health_alert(health_map: dict[str, dict[str, Any]]) -> str | None:
    """Return a maintainer alert message when a source hits 3, 10, or 30 consecutive failures."""
    failing = [
        h
        for h in health_map.values()
        if int(h.get("consecutive_failures", 0)) in {3, 10, 30}
    ]
    if not failing:
        return None

    lines = ["<b>[MAINTAINER ALERT]</b> Sources failing ≥3 runs:"]
    for h in failing[:10]:
        name = html.escape(h.get("source_name") or "Unknown")
        fails = int(h.get("consecutive_failures", 0))
        err = html.escape((h.get("error") or "unknown error")[:100])
        lines.append(f"• {name} ({fails}x): <code>{err}</code>")
    return "\n".join(lines)


def _post_telegram(token: str, chat_id: str, text: str) -> None:
    api_url = f"https://api.telegram.org/bot{token}/sendMessage"
    payload = {
        "chat_id": chat_id,
        "text": text,
        "parse_mode": "HTML",
        "disable_web_page_preview": True,
    }
    resp = requests.post(api_url, json=payload, timeout=REQUEST_TIMEOUT)
    resp.raise_for_status()


def send_notifications(
    new_events: list[dict[str, Any]],
    health_map: dict[str, dict[str, Any]],
    *,
    dry_run: bool = False,
) -> int:
    """Send batched Telegram digests for new events and optional maintainer alerts.

    Returns the number of messages sent (or formatted in dry_run mode).
    """
    seed_only = os.getenv("SEED_ONLY", "false").strip().lower() in {"1", "true", "yes"}
    if seed_only and not dry_run:
        print("[Telegram] SEED_ONLY=true; skipping notifications.")
        return 0

    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.getenv("TELEGRAM_CHAT_ID", "").strip()
    if (not token or not chat_id) and not dry_run:
        print("[Telegram] TELEGRAM_BOT_TOKEN or TELEGRAM_CHAT_ID missing; skipping.")
        return 0

    messages: list[str] = []
    grouped = group_events(new_events)
    for header, items in grouped.items():
        messages.append(format_digest(header, items))

    alert = format_health_alert(health_map)
    if alert:
        messages.append(alert)

    if not messages:
        return 0

    sent = 0
    for idx, msg in enumerate(messages):
        if dry_run:
            print(f"--- Telegram Message {idx + 1} ---")
            print(msg)
            sent += 1
        else:
            try:
                _post_telegram(token, chat_id, msg)
                sent += 1
            except Exception as exc:
                print(f"[Telegram] Failed to send message {idx + 1}: {exc}")
            if idx < len(messages) - 1:
                time.sleep(RATE_LIMIT_SLEEP_SECONDS)

    return sent


if __name__ == "__main__":
    dry = "--dry-run" in sys.argv
    mock_events = [
        {
            "title": "Experimental High Energy Particle and Astroparticle Physics (EHEPAP-2026)",
            "source_name": "SINP Kolkata (Indico)",
            "url": "https://indico.saha.ac.in/event/12",
            "start_date": "2026-02-15",
            "mode": "offline",
            "region_bucket": "kolkata_howrah",
        },
        {
            "title": "STScI JWebbinar: JWST NIRSpec Data Reduction",
            "source_name": "STScI JWebbinars",
            "url": "https://www.stsci.edu/jwst/science-execution/jwebbinars",
            "start_date": "2026-03-10",
            "mode": "online",
            "region_bucket": "global",
        },
    ]
    mock_health = {
        "Example Broken Source": {
            "source_name": "Example Broken Source",
            "consecutive_failures": 3,
            "error": "TimeoutError: Read timed out",
        }
    }
    count = send_notifications(mock_events, mock_health, dry_run=dry)
    print(f"Notifications processed: {count} (dry_run={dry})")
