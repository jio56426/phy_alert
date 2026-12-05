"""Two-stage deduplicator for cross-posted workshops."""

from __future__ import annotations

import re
from datetime import date
from typing import Any

from pipeline.normalize import canonicalize_url


def _title_tokens(title: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", (title or "").lower()))


def _titles_match(tokens_a: set[str], tokens_b: set[str]) -> bool:
    if not tokens_a or not tokens_b:
        return False
    if tokens_a == tokens_b:
        return True
    if min(len(tokens_a), len(tokens_b)) < 3:
        return False
    intersection = len(tokens_a & tokens_b)
    union = len(tokens_a | tokens_b)
    return (intersection / union) >= 0.85


def _dates_within_window(date_a: str | None, date_b: str | None, max_days: int = 2) -> bool:
    if not date_a or not date_b:
        return False
    try:
        da = date.fromisoformat(date_a)
        db = date.fromisoformat(date_b)
    except ValueError:
        return False
    return abs((da - db).days) <= max_days


def _merge_records(existing: dict[str, Any], candidate: dict[str, Any]) -> dict[str, Any]:
    """Keep the higher-authority record (lower source_tier) and merge non-null metadata."""
    existing_tier = int(existing.get("source_tier", 99))
    candidate_tier = int(candidate.get("source_tier", 99))

    if candidate_tier < existing_tier:
        primary, secondary = dict(candidate), existing
    else:
        primary, secondary = dict(existing), candidate

    if not primary.get("registration_deadline") and secondary.get("registration_deadline"):
        primary["registration_deadline"] = secondary["registration_deadline"]

    if not primary.get("end_date") and secondary.get("end_date"):
        primary["end_date"] = secondary["end_date"]

    if not primary.get("location_text") and secondary.get("location_text"):
        primary["location_text"] = secondary["location_text"]

    merged_topics = sorted(set(primary.get("topics") or []) | set(secondary.get("topics") or []))
    primary["topics"] = merged_topics

    return primary


def deduplicate_events(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Deduplicate normalized events via Stage 1 (canonical URL) and Stage 2 (title + date ±2d)."""
    kept: list[dict[str, Any]] = []
    url_index: dict[str, int] = {}

    for event in events:
        canon_url = canonicalize_url(event.get("url"))

        # Stage 1: Exact canonical URL match
        if canon_url and canon_url in url_index:
            idx = url_index[canon_url]
            kept[idx] = _merge_records(kept[idx], event)
            # Update URL index if primary switched
            new_url = canonicalize_url(kept[idx].get("url"))
            if new_url:
                url_index[new_url] = idx
            continue

        # Stage 2: Normalized title tokens + start_date within ±2 days
        cand_tokens = _title_tokens(event.get("title", ""))
        cand_date = event.get("start_date")
        matched_idx: int | None = None

        for idx, existing in enumerate(kept):
            if _dates_within_window(existing.get("start_date"), cand_date, max_days=2):
                if _titles_match(_title_tokens(existing.get("title", "")), cand_tokens):
                    matched_idx = idx
                    break

        if matched_idx is not None:
            kept[matched_idx] = _merge_records(kept[matched_idx], event)
            new_url = canonicalize_url(kept[matched_idx].get("url"))
            if new_url:
                url_index[new_url] = matched_idx
            if canon_url:
                url_index[canon_url] = matched_idx
            continue

        new_idx = len(kept)
        kept.append(event)
        if canon_url:
            url_index[canon_url] = new_idx

    return kept
