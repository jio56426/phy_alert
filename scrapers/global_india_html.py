"""Tier 2 static HTML scrapers for Pan-India and Global online workshops."""

from __future__ import annotations

import re
import warnings
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urljoin
from zoneinfo import ZoneInfo

import requests
import urllib3
from bs4 import BeautifulSoup

from scrapers.robots import USER_AGENT, is_allowed_by_robots

REQUEST_TIMEOUT = 12

_DATE_PATTERNS = (
    re.compile(r"\b\d{4}-\d{2}-\d{2}\b"),
    re.compile(
        r"\b\d{1,2}(?:st|nd|rd|th)?\s+(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)[,\s]+\d{4}\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\s+\d{1,2}(?:st|nd|rd|th)?(?:\s*-\s*\d{1,2})?[,\s]+\d{4}\b",
        re.IGNORECASE,
    ),
    re.compile(r"\b\d{1,2}[/-]\d{1,2}[/-]20\d{2}\b"),
)

_NAV_NOISE = {
    "home",
    "about",
    "about us",
    "contact",
    "contact us",
    "login",
    "register",
    "menu",
    "skip to content",
    "privacy policy",
    "sitemap",
    "back",
    "more",
    "view all",
    "click here",
    "read more",
    "discover more",
    "registration link",
    "course material",
}

_EVENT_KEYWORDS = (
    "workshop",
    "school",
    "conference",
    "symposium",
    "seminar",
    "colloquium",
    "webinar",
    "lecture",
    "meeting",
    "course",
    "training",
    "hackathon",
    "jwebbinar",
    "summit",
    "congress",
    "forum",
)

GLOBAL_INDIA_SOURCES = [
    {
        "name": "ISRO / IIRS Outreach",
        "url": "https://www.iirs.gov.in/EDUSAT-News",
        "region_bucket": "india_other",
        "location_text": "IIRS Dehradun (Online)",
        "mode": "online",
        "strict_filter": True,
        "cost_hint": "free",
        "parser": "generic",
        "selectors": ("table a", ".view-content a", "main a", "#content a"),
    },
    {
        "name": "IUCAA Events",
        "url": "https://www.iucaa.in/en/iucaa-events",
        "region_bucket": "india_other",
        "location_text": "IUCAA, Pune",
        "mode": "offline",
        "strict_filter": False,
        "parser": "generic",
        "selectors": ("#content a", "main a", ".item-page a"),
        "require_event_keyword": True,
    },
    {
        "name": "IUCAA Outside Events",
        "url": "https://www.iucaa.in/en/16-english",
        "region_bucket": "india_other",
        "location_text": "India",
        "mode": "offline",
        "strict_filter": False,
        "parser": "generic",
        "selectors": ("#content a", "main a", ".blog a"),
        "require_event_keyword": True,
    },
    {
        "name": "IUCAA Colloquia & Seminars",
        "url": "https://web.iucaa.in/iucaa/jsp/Colloquia-Seminars-PublicTalk.jsp",
        "region_bucket": "india_other",
        "location_text": "IUCAA, Pune",
        "mode": "offline",
        "strict_filter": False,
        "parser": "iucaa_colloquia",
    },
    {
        "name": "ASI Meetings & Workshops",
        "url": "https://www.astron-soc.in/meetings",
        "region_bucket": "india_other",
        "location_text": "India",
        "mode": "offline",
        "strict_filter": False,
        "parser": "generic",
        "selectors": (".view-content a", "article a", "main a"),
        "require_event_keyword": True,
    },
    {
        "name": "ASI Announcements",
        "url": "https://www.astron-soc.in/announcement",
        "region_bucket": "india_other",
        "location_text": "India",
        "mode": "offline",
        "strict_filter": False,
        "parser": "generic",
        "selectors": (".view-content a", "main a"),
        "require_event_keyword": True,
    },
    {
        "name": "ARIES Aditya-L1 Support Cell",
        "url": "https://al1ssc.aries.res.in/",
        "region_bucket": "india_other",
        "location_text": "ARIES, Nainital",
        "mode": "offline",
        "strict_filter": False,
        "parser": "generic",
        "selectors": ("main a", ".content a", "table a"),
        "require_event_keyword": True,
    },
    {
        "name": "STScI JWebbinars",
        "url": "https://www.stsci.edu/jwst/science-execution/jwebbinars",
        "region_bucket": "global",
        "location_text": "Online (STScI)",
        "mode": "online",
        "strict_filter": False,
        "cost_hint": "free",
        "parser": "jwebbinars",
    },
    {
        "name": "LIGO GWOSC Workshops",
        "url": "https://gwosc.org/workshops/",
        "region_bucket": "global",
        "location_text": "Online / Global",
        "mode": "online",
        "strict_filter": False,
        "cost_hint": "free",
        "parser": "gwosc",
    },
    {
        "name": "Code/Astro",
        "url": "https://semaphorep.github.io/codeastro/",
        "region_bucket": "global",
        "location_text": "Online (Global)",
        "mode": "online",
        "strict_filter": False,
        "cost_hint": "free",
        "parser": "generic",
        "selectors": ("main a", "article a", ".content a"),
        "require_event_keyword": True,
    },
    {
        "name": "HSF Events",
        "url": "https://hepsoftwarefoundation.org/events.html",
        "region_bucket": "global",
        "location_text": "Online / Global",
        "mode": "online",
        "strict_filter": False,
        "parser": "hsf",
    },
    {
        "name": "ICTP Trieste (Events)",
        "url": "https://www.ictp.it/home/events",
        "region_bucket": "global",
        "location_text": "ICTP, Trieste (Public Events)",
        "mode": "offline",
        "strict_filter": False,
        "parser": "generic",
        "selectors": (".view-content a", "main a"),
        "require_event_keyword": False,
    },
    {
        "name": "RRI Bengaluru (Events)",
        "url": "https://www.rri.res.in/events",
        "region_bucket": "india_other",
        "location_text": "RRI, Bengaluru",
        "mode": "offline",
        "strict_filter": False,
        "parser": "generic",
        "selectors": ("main a", ".view-content a"),
        "require_event_keyword": False,
    },
    {
        "name": "INSPIRE-HEP Conferences (India)",
        "url": "https://inspirehep.net/api/conferences",
        "region_bucket": "india_other",
        "location_text": "India",
        "mode": "offline",
        "strict_filter": False,
        "parser": "inspire_india",
    },
    {
        "name": "INSPIRE-HEP Conferences (Global)",
        "url": "https://inspirehep.net/api/conferences",
        "region_bucket": "global",
        "location_text": "Global",
        "mode": "offline",
        "strict_filter": False,
        "parser": "inspire_global",
    },
]


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _clean(text: str | None) -> str:
    if not text:
        return ""
    return re.sub(r"\s+", " ", text).strip()


def _extract_date(text: str) -> str | None:
    for pattern in _DATE_PATTERNS:
        m = pattern.search(text)
        if m:
            return m.group(0)
    return None


def _has_event_keyword(text: str) -> bool:
    lowered = text.lower()
    return any(kw in lowered for kw in _EVENT_KEYWORDS)


def _fetch_soup(url: str) -> tuple[BeautifulSoup, int]:
    if not is_allowed_by_robots(url):
        raise PermissionError("Disallowed by robots.txt")
    headers = {"User-Agent": USER_AGENT}
    try:
        resp = requests.get(url, headers=headers, timeout=REQUEST_TIMEOUT)
    except requests.exceptions.SSLError:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", urllib3.exceptions.InsecureRequestWarning)
            resp = requests.get(url, headers=headers, timeout=REQUEST_TIMEOUT, verify=False)
    resp.raise_for_status()
    return BeautifulSoup(resp.text, "html.parser"), resp.status_code


def _make_item(
    source: dict[str, Any],
    title: str,
    url: str,
    start_date: str | None = None,
    extra_text: str = "",
) -> dict[str, Any]:
    return {
        "title": title,
        "source_name": source["name"],
        "source_tier": 2,
        "url": url,
        "start_date": start_date,
        "end_date": None,
        "registration_deadline": None,
        "mode": source["mode"],
        "region_bucket": source["region_bucket"],
        "location_text": source["location_text"],
        "topics": ["astrophysics"] if source["name"] == "STScI JWebbinars" else [],
        "cost_hint": source.get("cost_hint", "unknown"),
        "_strict_filter": source["strict_filter"],
        "_extra_text": extra_text,
    }


def _parse_jwebbinars(soup: BeautifulSoup, source: dict[str, Any]) -> list[dict[str, Any]]:
    """Extract JWebbinar rows from STScI tables instead of page navigation links."""
    base_url = source["url"]
    items: list[dict[str, Any]] = []
    seen_urls: set[str] = set()
    for row in soup.select("table tr"):
        cells = row.find_all("td")
        if not cells:
            continue
        first_cell = cells[0]
        a = first_cell.find("a", href=True)
        title = _clean(first_cell.get_text(" "))
        if not a or len(title) < 8:
            continue
        full_url = urljoin(base_url, a["href"])
        if full_url in seen_urls:
            continue
        seen_urls.add(full_url)

        row_text = _clean(row.get_text(" "))
        items.append(
            _make_item(
                source,
                title=title,
                url=full_url,
                start_date=_extract_date(row_text),
                extra_text=row_text[:400],
            )
        )
    return items


def _parse_gwosc(soup: BeautifulSoup, source: dict[str, Any]) -> list[dict[str, Any]]:
    """Extract LIGO GWOSC workshops from main headings + sibling date paragraphs."""
    base_url = source["url"]
    items: list[dict[str, Any]] = []
    for h in soup.select("main h2, main h3"):
        title = _clean(h.get_text(" "))
        if len(title) < 10 or not _has_event_keyword(title):
            continue
        sibling_text = ""
        link = base_url
        sib = h.find_next_sibling()
        steps = 0
        while sib is not None and sib.name not in {"h2", "h3"} and steps < 4:
            sibling_text += " " + _clean(sib.get_text(" "))
            a = sib.find("a", href=True)
            if a and link == base_url:
                link = urljoin(base_url, a["href"])
            sib = sib.find_next_sibling()
            steps += 1
        items.append(
            _make_item(
                source,
                title=title,
                url=link,
                start_date=_extract_date(sibling_text) or _extract_date(title),
                extra_text=f"{title} {sibling_text}"[:400],
            )
        )
    return items


def _parse_hsf(soup: BeautifulSoup, source: dict[str, Any]) -> list[dict[str, Any]]:
    """Extract HSF events from event post headings + sibling metadata."""
    base_url = source["url"]
    items: list[dict[str, Any]] = []
    for h in soup.select("h2, h3"):
        a = h.find("a", href=True)
        title = _clean(h.get_text(" "))
        if not a or len(title) < 10:
            continue
        link = urljoin(base_url, a["href"])
        sib = h.find_next_sibling()
        sib_text = _clean(sib.get_text(" ")) if sib else ""
        date_val = _extract_date(title) or _extract_date(sib_text)
        items.append(
            _make_item(
                source,
                title=title,
                url=link,
                start_date=date_val,
                extra_text=f"{title} {sib_text}"[:400],
            )
        )
    return items


def _parse_iucaa_colloquia(soup: BeautifulSoup, source: dict[str, Any]) -> list[dict[str, Any]]:
    """Extract recent/forthcoming talks from IUCAA Colloquia-Seminars-PublicTalk.jsp."""
    base_url = source["url"]
    items: list[dict[str, Any]] = []
    seen_urls: set[str] = set()
    for row in soup.select("table tr")[:50]:
        cells = [_clean(c.get_text(" ")) for c in row.find_all(["td", "th"])]
        a = row.find("a", href=True)
        if not a or len(cells) < 3:
            continue
        date_venue = cells[0]
        speaker = cells[1]
        title = cells[2]
        if len(title) < 8 or title.lower() == "title":
            continue
        full_url = urljoin(base_url, a["href"].strip())
        if full_url in seen_urls:
            continue
        seen_urls.add(full_url)

        date_match = re.search(r"\b\d{1,2}-[A-Za-z]{3}-20\d{2}\b", date_venue)
        date_val = date_match.group(0) if date_match else _extract_date(date_venue)
        items.append(
            _make_item(
                source,
                title=title,
                url=full_url,
                start_date=date_val,
                extra_text=f"{date_venue} {speaker} {title}"[:400],
            )
        )
    return items


def _parse_generic(soup: BeautifulSoup, source: dict[str, Any]) -> list[dict[str, Any]]:
    base_url = source["url"]
    items: list[dict[str, Any]] = []
    seen_urls: set[str] = set()

    anchors = []
    for sel in source.get("selectors", ("main a", "article a", ".content a", "table a")):
        found = soup.select(sel)
        if found:
            anchors = found
            break

    require_kw = bool(source.get("require_event_keyword", False))

    for a in anchors:
        href = (a.get("href") or "").strip()
        if (
            not href
            or href.startswith("#")
            or href.startswith("javascript:")
            or href.startswith("mailto:")
            or href.startswith("tel:")
        ):
            continue
        title = _clean(a.get_text(" "))
        if (
            len(title) < 12
            or sum(c.isalpha() for c in title) < 4
            or title.lower() in _NAV_NOISE
            or title.lower().startswith(("http://", "https://"))
        ):
            continue

        parent_text = _clean(a.parent.get_text(" ")) if a.parent else title
        if require_kw and not _has_event_keyword(f"{title} {parent_text}"):
            continue

        full_url = urljoin(base_url, href)
        if full_url in seen_urls:
            continue
        seen_urls.add(full_url)

        start_date = _extract_date(parent_text) or _extract_date(title)
        items.append(
            _make_item(
                source,
                title=title,
                url=full_url,
                start_date=start_date,
                extra_text=parent_text[:300],
            )
        )
    return items


def _fetch_inspire(source: dict[str, Any], india_only: bool) -> tuple[list[dict[str, Any]], int]:
    """Query the official INSPIRE-HEP Conferences JSON API for upcoming events."""
    today_ist = datetime.now(ZoneInfo("Asia/Kolkata")).date().isoformat()
    query = f"opening_date:>={today_ist}"
    if india_only:
        query += " and address.country_code:IN"

    api_url = "https://inspirehep.net/api/conferences"
    if not is_allowed_by_robots(api_url):
        raise PermissionError("Disallowed by robots.txt")

    resp = requests.get(
        api_url,
        params={"q": query, "size": 50, "sort": "mostrecent"},
        headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
        timeout=REQUEST_TIMEOUT,
    )
    resp.raise_for_status()
    hits = (resp.json().get("hits") or {}).get("hits") or []

    items: list[dict[str, Any]] = []
    for hit in hits:
        meta = hit.get("metadata") or {}
        titles = meta.get("titles") or []
        title = _clean(titles[0].get("title")) if titles else ""
        if not title:
            continue

        urls = meta.get("urls") or []
        event_url = (urls[0].get("value") if urls else None) or f"https://inspirehep.net/conferences/{hit.get('id')}"

        addrs = meta.get("addresses") or []
        loc_parts: list[str] = []
        if addrs:
            addr = addrs[0]
            cities = addr.get("cities") or []
            if cities:
                loc_parts.append(str(cities[0]))
            if addr.get("place_name"):
                loc_parts.append(str(addr["place_name"]))
            if addr.get("country"):
                loc_parts.append(str(addr["country"]))
        location_text = ", ".join(p for p in loc_parts if p) or source["location_text"]

        short_desc = _clean((meta.get("short_description") or {}).get("value"))
        items.append({
            "title": title,
            "source_name": source["name"],
            "source_tier": 1,
            "url": event_url,
            "start_date": meta.get("opening_date"),
            "end_date": meta.get("closing_date"),
            "registration_deadline": None,
            "mode": "offline",
            "region_bucket": source["region_bucket"],
            "location_text": location_text,
            "topics": [],
            "cost_hint": "unknown",
            "_strict_filter": False,
            "_extra_text": f"{title} {location_text} {short_desc}"[:500],
        })
    return items, resp.status_code


def fetch_source(source: dict[str, Any]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Fetch and parse one Pan-India or Global HTML/API source."""
    name = source["name"]
    url = source["url"]
    health: dict[str, Any] = {
        "source_name": name,
        "url": url,
        "status": "error",
        "http_status": None,
        "count": 0,
        "error": None,
        "checked_utc": _utc_now_iso(),
    }

    items: list[dict[str, Any]] = []
    try:
        parser_kind = source.get("parser", "generic")
        if parser_kind in {"inspire_india", "inspire_global"}:
            items, status = _fetch_inspire(source, india_only=(parser_kind == "inspire_india"))
            health["http_status"] = status
        else:
            soup, status = _fetch_soup(url)
            health["http_status"] = status
            if parser_kind == "jwebbinars":
                items = _parse_jwebbinars(soup, source)
            elif parser_kind == "gwosc":
                items = _parse_gwosc(soup, source)
            elif parser_kind == "hsf":
                items = _parse_hsf(soup, source)
            elif parser_kind == "iucaa_colloquia":
                items = _parse_iucaa_colloquia(soup, source)
            else:
                items = _parse_generic(soup, source)

        health["status"] = "ok"
        health["count"] = len(items)
    except PermissionError as exc:
        health["status"] = "skipped"
        health["error"] = str(exc)
    except requests.exceptions.HTTPError as exc:
        status_code = exc.response.status_code if exc.response is not None else None
        health["http_status"] = status_code
        if status_code == 403:
            health["status"] = "skipped"
            health["error"] = "Blocked by server (HTTP 403) - respecting site block"
        else:
            health["error"] = f"{type(exc).__name__}: {exc}"
    except Exception as exc:
        health["error"] = f"{type(exc).__name__}: {exc}"

    return items, health


def fetch_all_global_india() -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]]]:
    """Run all Pan-India and Global HTML scrapers with crash isolation."""
    all_events: list[dict[str, Any]] = []
    health_map: dict[str, dict[str, Any]] = {}

    with ThreadPoolExecutor(max_workers=6) as pool:
        future_map = {
            pool.submit(fetch_source, src): src["name"] for src in GLOBAL_INDIA_SOURCES
        }
        for future in as_completed(future_map):
            name = future_map[future]
            items, health = future.result()
            all_events.extend(items)
            health_map[name] = health

    return all_events, health_map


if __name__ == "__main__":
    events, health_map = fetch_all_global_india()
    print(f"{'Source':<32} {'Status':<8} {'HTTP':<6} {'Count':<6} Error")
    print("-" * 80)
    for src in GLOBAL_INDIA_SOURCES:
        name = src["name"]
        h = health_map[name]
        err = (h.get("error") or "")[:55]
        print(f"{name:<32} {h['status']:<8} {str(h['http_status'] or '-'):<6} {h['count']:<6} {err}")
    print(f"\nTotal Global/India events fetched: {len(events)}")
