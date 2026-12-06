"""Normalize raw scraped workshop dictionaries into the canonical schema."""

from __future__ import annotations

import hashlib
import re
from datetime import date, datetime, timezone
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from zoneinfo import ZoneInfo

from dateutil import parser as date_parser

IST = ZoneInfo("Asia/Kolkata")

_TRACKING_PARAM_PREFIXES = ("utm_",)
_TRACKING_PARAMS = {
    "fbclid",
    "gclid",
    "mc_cid",
    "mc_eid",
    "ref",
    "source",
    "_hsenc",
    "_hsmi",
}


def clean_whitespace(text: str | None) -> str:
    """Collapse consecutive whitespace and strip leading/trailing spaces."""
    if not text:
        return ""
    return re.sub(r"\s+", " ", str(text)).strip()


def canonicalize_url(url: str | None) -> str:
    """Normalize a URL by stripping tracking query params, fragments, and trailing slashes."""
    raw = clean_whitespace(url)
    if not raw:
        return ""

    parts = urlsplit(raw)
    scheme = (parts.scheme or "https").lower()
    if scheme not in {"http", "https"} or not parts.netloc:
        return ""
    netloc = parts.netloc.lower()

    # Unwrap Google Alerts / Google redirect URLs (?url=... or ?q=...)
    if netloc in {"www.google.com", "google.com"} and parts.path == "/url":
        params = dict(parse_qsl(parts.query, keep_blank_values=False))
        target = params.get("url") or params.get("q")
        if target and target.startswith(("http://", "https://")):
            return canonicalize_url(target)

    path = parts.path or ""
    if path != "/":
        path = path.rstrip("/")
    else:
        path = ""

    filtered_query = [
        (k, v)
        for k, v in parse_qsl(parts.query, keep_blank_values=True)
        if not k.lower().startswith(_TRACKING_PARAM_PREFIXES)
        and k.lower() not in _TRACKING_PARAMS
    ]
    query = urlencode(filtered_query, doseq=True)

    return urlunsplit((scheme, netloc, path, query, ""))


def extract_domain(url: str) -> str:
    """Extract normalized domain name (without leading www.) from a URL."""
    if not url:
        return ""
    netloc = urlsplit(url).netloc.lower()
    if netloc.startswith("www."):
        netloc = netloc[4:]
    return netloc


def parse_date_ist(value: Any) -> str | None:
    """Parse a date/datetime value into YYYY-MM-DD in Asia/Kolkata, or return None."""
    if value is None:
        return None

    if isinstance(value, dict):
        # Indico API date objects often look like {"date": "2026-02-15", "time": "09:00:00", "tz": "..."}
        date_part = value.get("date")
        if not date_part:
            return None
        time_part = value.get("time")
        tz_part = value.get("tz")
        if time_part:
            combined = f"{date_part} {time_part}"
            try:
                dt = date_parser.parse(combined)
                if tz_part and dt.tzinfo is None:
                    try:
                        dt = dt.replace(tzinfo=ZoneInfo(tz_part))
                    except Exception:
                        dt = dt.replace(tzinfo=IST)
                elif dt.tzinfo is None:
                    dt = dt.replace(tzinfo=IST)
                return dt.astimezone(IST).date().isoformat()
            except (ValueError, TypeError, OverflowError):
                pass
        value = date_part

    if isinstance(value, datetime):
        dt = value if value.tzinfo is not None else value.replace(tzinfo=IST)
        return dt.astimezone(IST).date().isoformat()

    if isinstance(value, date):
        return value.isoformat()

    text = clean_whitespace(str(value))
    if not text:
        return None

    try:
        dt = date_parser.parse(text, fuzzy=True)
    except (ValueError, TypeError, OverflowError):
        return None

    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=IST)
    return dt.astimezone(IST).date().isoformat()


_MONTH_RE = (
    r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|"
    r"Jul(?:y)?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)"
)

_DEADLINE_RE = re.compile(
    r"(?:registration\s+deadline|abstract\s+submission\s+deadline|submission\s+deadline|"
    r"last\s+date(?:\s+(?:for|of)\s+(?:registration|application|submission))?|"
    r"apply\s+by|deadline(?:\s+for\s+registration)?)\s*[:\-–]?\s*([^\n.;]{4,45})",
    re.IGNORECASE,
)


def extract_date_range(text: str | None) -> tuple[str | None, str | None]:
    """Extract (start_date, end_date) in YYYY-MM-DD from free text containing ranges or single dates."""
    if not text:
        return None, None
    cleaned = clean_whitespace(text)

    # 1. Explicit ISO range: 2027-01-05 to 2027-01-09
    m_iso_range = re.search(r"\b(\d{4}-\d{2}-\d{2})\s*(?:to|[-–—])\s*(\d{4}-\d{2}-\d{2})\b", cleaned, re.IGNORECASE)
    if m_iso_range:
        return parse_date_ist(m_iso_range.group(1)), parse_date_ist(m_iso_range.group(2))

    # 1b. Two space-separated D Month YYYY dates: 13 Aug 2026 17 Dec 2026
    m_dmy_pair = re.search(
        rf"\b(\d{{1,2}}(?:st|nd|rd|th)?\s+{_MONTH_RE}[,\s]+20\d{{2}})\s+(\d{{1,2}}(?:st|nd|rd|th)?\s+{_MONTH_RE}[,\s]+20\d{{2}})\b",
        cleaned,
        re.IGNORECASE,
    )
    if m_dmy_pair:
        return parse_date_ist(m_dmy_pair.group(1)), parse_date_ist(m_dmy_pair.group(2))

    # 2. Month D1-D2, YYYY: Aug 2-6, 2027
    m_mdy_range = re.search(
        rf"\b({_MONTH_RE})\s+(\d{{1,2}})(?:st|nd|rd|th)?\s*[-–—]\s*(\d{{1,2}})(?:st|nd|rd|th)?[,\s]+(20\d{{2}})\b",
        cleaned,
        re.IGNORECASE,
    )
    if m_mdy_range:
        month, d1, d2, year = m_mdy_range.groups()
        return parse_date_ist(f"{month} {d1}, {year}"), parse_date_ist(f"{month} {d2}, {year}")

    # 3. D1-D2 Month YYYY: 8-19 Feb 2027
    m_dmy_range = re.search(
        rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s*[-–—]\s*(\d{{1,2}})(?:st|nd|rd|th)?\s+({_MONTH_RE})[,\s]+(20\d{{2}})\b",
        cleaned,
        re.IGNORECASE,
    )
    if m_dmy_range:
        d1, d2, month, year = m_dmy_range.groups()
        return parse_date_ist(f"{d1} {month} {year}"), parse_date_ist(f"{d2} {month} {year}")

    # 4. Month1 D1 - Month2 D2, YYYY: Jan 28 - Feb 2, 2027
    m_cross_range = re.search(
        rf"\b({_MONTH_RE})\s+(\d{{1,2}})(?:st|nd|rd|th)?\s*[-–—]\s*({_MONTH_RE})\s+(\d{{1,2}})(?:st|nd|rd|th)?[,\s]+(20\d{{2}})\b",
        cleaned,
        re.IGNORECASE,
    )
    if m_cross_range:
        m1, d1, m2, d2, year = m_cross_range.groups()
        return parse_date_ist(f"{m1} {d1}, {year}"), parse_date_ist(f"{m2} {d2}, {year}")

    # 5. Single dates with explicit 4-digit year
    for pattern in (
        r"\b20\d{2}-\d{2}-\d{2}\b",
        rf"\b\d{{1,2}}(?:st|nd|rd|th)?\s+{_MONTH_RE}[,\s]+20\d{{2}}\b",
        rf"\b{_MONTH_RE}\s+\d{{1,2}}(?:st|nd|rd|th)?[,\s]+20\d{{2}}\b",
        r"\b\d{1,2}[/-]\d{1,2}[/-]20\d{2}\b",
    ):
        m = re.search(pattern, cleaned, re.IGNORECASE)
        if m:
            parsed = parse_date_ist(m.group(0))
            if parsed:
                return parsed, parsed

    return None, None


def extract_registration_deadline(text: str | None) -> str | None:
    """Extract registration or submission deadline date from text."""
    if not text:
        return None
    cleaned = clean_whitespace(text)
    for m in _DEADLINE_RE.finditer(cleaned):
        snippet = m.group(1)
        d, _ = extract_date_range(snippet)
        if d:
            return d
    return None


def normalize_title_for_id(title: str) -> str:
    """Normalize title for deterministic ID generation."""
    tokens = re.findall(r"[a-z0-9]+", clean_whitespace(title).lower())
    return " ".join(tokens)


def make_workshop_id(title: str, start_date: str | None, url: str) -> str:
    """Generate deterministic 16-char SHA-256 prefix for a workshop."""
    norm_title = normalize_title_for_id(title)
    date_str = start_date or ""
    domain = extract_domain(url)
    payload = f"{norm_title}|{date_str}|{domain}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


def utc_now_iso() -> str:
    """Return current UTC timestamp in ISO-8601 Z format."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def normalize_event(raw: dict[str, Any]) -> dict[str, Any]:
    """Normalize a raw scraped dictionary into the canonical workshop schema."""
    title = clean_whitespace(raw.get("title"))
    url = canonicalize_url(raw.get("url"))
    start_date = parse_date_ist(raw.get("start_date"))
    end_date = parse_date_ist(raw.get("end_date"))
    registration_deadline = parse_date_ist(raw.get("registration_deadline"))

    extra_text = clean_whitespace(raw.get("_extra_text"))
    combined_for_dates = f"{title} {extra_text}".strip()

    # Check title first for explicit ranges/dates when start_date wasn't provided or was a single date inside a range
    title_start, title_end = extract_date_range(title)
    if title_start:
        if not start_date or (title_end and title_end != title_start and start_date == title_end):
            start_date = title_start
            end_date = title_end

    if not start_date:
        extracted_start, extracted_end = extract_date_range(combined_for_dates)
        start_date = extracted_start
        end_date = end_date or extracted_end

    if not end_date:
        end_date = start_date

    if not registration_deadline:
        registration_deadline = extract_registration_deadline(combined_for_dates)

    source_name = clean_whitespace(raw.get("source_name")) or "Unknown"
    try:
        source_tier = int(raw.get("source_tier", 2))
    except (TypeError, ValueError):
        source_tier = 2

    location_text = clean_whitespace(raw.get("location_text"))
    mode = clean_whitespace(raw.get("mode")) or "offline"
    region_bucket = clean_whitespace(raw.get("region_bucket")) or "global"
    cost_hint = clean_whitespace(raw.get("cost_hint")) or "unknown"

    raw_topics = raw.get("topics") or []
    topics = sorted({clean_whitespace(t).lower() for t in raw_topics if clean_whitespace(t)})

    first_seen_utc = clean_whitespace(raw.get("first_seen_utc")) or utc_now_iso()
    event_id = make_workshop_id(title, start_date, url)

    return {
        "id": event_id,
        "title": title,
        "source_name": source_name,
        "source_tier": source_tier,
        "url": url,
        "start_date": start_date,
        "end_date": end_date,
        "registration_deadline": registration_deadline,
        "mode": mode,
        "region_bucket": region_bucket,
        "location_text": location_text,
        "topics": topics,
        "cost_hint": cost_hint,
        "first_seen_utc": first_seen_utc,
    }
