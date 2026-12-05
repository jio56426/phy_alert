"""Tier 2 static HTML scrapers for Kolkata, Howrah, and West Bengal institutes."""

from __future__ import annotations

import re
import warnings
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from typing import Any, Callable
from urllib.parse import urljoin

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
        r"\b(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\s+\d{1,2}(?:st|nd|rd|th)?[,\s]+\d{4}\b",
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
    "download",
    "open",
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
    "summit",
    "congress",
    "refresher",
    "discussion meeting",
    "talk",
)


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
    title: str,
    url: str,
    source_name: str,
    region_bucket: str,
    location_text: str,
    start_date: str | None = None,
    strict_filter: bool = False,
    extra_text: str = "",
) -> dict[str, Any]:
    return {
        "title": title,
        "source_name": source_name,
        "source_tier": 2,
        "url": url,
        "start_date": start_date,
        "end_date": None,
        "registration_deadline": None,
        "mode": "offline",
        "region_bucket": region_bucket,
        "location_text": location_text,
        "topics": [],
        "cost_hint": "unknown",
        "_strict_filter": strict_filter,
        "_extra_text": extra_text,
    }


def _extract_generic_links(
    soup: BeautifulSoup,
    base_url: str,
    source_name: str,
    region_bucket: str,
    location_text: str,
    *,
    strict_filter: bool = False,
    selectors: tuple[str, ...] = (".entry-content a", "article a", "main a", "#content a", ".content a", "table a"),
    skip_phrases: tuple[str, ...] = (),
    require_event_keyword: bool = False,
) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    seen_urls: set[str] = set()

    # Stop at the first selector that matches inside the main content area so navbar/footer menus are avoided
    anchors = []
    for sel in selectors:
        found = soup.select(sel)
        if found:
            anchors = found
            break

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
        if any(phrase in title.lower() for phrase in skip_phrases):
            continue

        parent_text = _clean(a.parent.get_text(" ")) if a.parent else title
        if require_event_keyword and not _has_event_keyword(f"{title} {parent_text}"):
            continue

        full_url = urljoin(base_url, href)
        if full_url in seen_urls:
            continue
        seen_urls.add(full_url)

        start_date = _extract_date(parent_text) or _extract_date(title)

        items.append(
            _make_item(
                title=title,
                url=full_url,
                source_name=source_name,
                region_bucket=region_bucket,
                location_text=location_text,
                start_date=start_date,
                strict_filter=strict_filter,
                extra_text=parent_text[:300],
            )
        )
    return items


def scrape_snbncbs() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    url = "https://www.bose.res.in/InfoAnnouncements/ConferencesWorkshops.jsp"
    soup, status = _fetch_soup(url)
    items: list[dict[str, Any]] = []
    for row in soup.select("table tr"):
        row_text = _clean(row.get_text(" "))
        if not row_text or "no event found" in row_text.lower():
            continue
        a = row.find("a", href=True)
        title = _clean(a.get_text(" ")) if a else row_text
        if len(title) < 10 or "no event found" in title.lower():
            continue
        link = urljoin(url, a["href"]) if a else url
        items.append(
            _make_item(
                title=title,
                url=link,
                source_name="SNBNCBS Kolkata",
                region_bucket="kolkata_howrah",
                location_text="Salt Lake, Kolkata",
                start_date=_extract_date(row_text),
                extra_text=row_text[:300],
            )
        )
    return items, {"http_status": status}


def scrape_iacs_events() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    url = "https://iacs.res.in/Event"
    soup, status = _fetch_soup(url)
    items: list[dict[str, Any]] = []
    for row in soup.select("table tr"):
        cells = [_clean(c.get_text(" ")) for c in row.find_all(["td", "th"])]
        a = row.find("a", href=True)
        if not a or len(cells) < 2:
            continue
        # Row format: [index, title, posted_date, event_date, "Open"]
        title = cells[1]
        if len(title) < 10 or title.lower() in {"title", "event"}:
            continue
        link = urljoin(url, a["href"])
        date_text = cells[3] if len(cells) >= 4 else " ".join(cells)
        items.append(
            _make_item(
                title=title,
                url=link,
                source_name="IACS Kolkata (Events)",
                region_bucket="kolkata_howrah",
                location_text="Jadavpur, Kolkata",
                start_date=_extract_date(date_text),
                strict_filter=True,
                extra_text=" ".join(cells)[:300],
            )
        )
    return items, {"http_status": status}


def scrape_iacs_seminars() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    url = "https://iacs.res.in/Seminars"
    soup, status = _fetch_soup(url)
    items: list[dict[str, Any]] = []
    # Page holds hundreds of historical rows; cap to top 30 most recent
    for row in soup.select("table tr")[:30]:
        cells = [_clean(c.get_text(" ")) for c in row.find_all(["td", "th"])]
        a = row.find("a", href=True)
        if not a or len(cells) < 3:
            continue
        # Row format: [index, title, full_details, seminar_date, "Download"]
        title = cells[1]
        if len(title) < 10 or title.lower() in {"title", "seminar"}:
            continue
        link = urljoin(url, a["href"])
        date_text = cells[3] if len(cells) >= 4 else " ".join(cells)
        items.append(
            _make_item(
                title=title,
                url=link,
                source_name="IACS Kolkata (Seminars)",
                region_bucket="kolkata_howrah",
                location_text="Jadavpur, Kolkata",
                start_date=_extract_date(date_text),
                strict_filter=False,
                extra_text=" ".join(cells)[:300],
            )
        )
    return items, {"http_status": status}


def scrape_bose_institute() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    url = "https://jcbose.ac.in/conferences"
    soup, status = _fetch_soup(url)
    items = _extract_generic_links(
        soup,
        url,
        "Bose Institute (CAPSS)",
        "kolkata_howrah",
        "Kolkata",
        strict_filter=True,
        selectors=("table a", ".content a", "main a"),
    )
    return items, {"http_status": status}


def scrape_icsp() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    url = "https://csp.res.in/"
    soup, status = _fetch_soup(url)
    items = _extract_generic_links(
        soup,
        url,
        "ICSP Mukundapur",
        "kolkata_howrah",
        "Mukundapur, Kolkata",
        selectors=("main a", ".content a", "table a"),
        require_event_keyword=True,
    )
    return items, {"http_status": status}


def scrape_presidency() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    url = "https://www.presiuniv.ac.in/web/event_details.php"
    soup, status = _fetch_soup(url)
    items: list[dict[str, Any]] = []
    seen: set[str] = set()
    for card in soup.select(".event, table tr, main li, .content li"):
        text = _clean(card.get_text(" "))
        if len(text) < 20:
            continue
        a = card.find("a", href=True)
        link = urljoin(url, a["href"]) if a else url
        title = _clean(a.get_text(" ")) if a and len(_clean(a.get_text(" "))) >= 15 else text[:140]
        if title in seen or title.lower() in _NAV_NOISE:
            continue
        seen.add(title)
        items.append(
            _make_item(
                title=title,
                url=link,
                source_name="Presidency University",
                region_bucket="kolkata_howrah",
                location_text="College Street, Kolkata",
                start_date=_extract_date(text),
                strict_filter=True,
                extra_text=text[:300],
            )
        )
    return items, {"http_status": status}


def scrape_rkmveri() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    url = "https://physics.rkmvu.ac.in/workshops-and-conferences/"
    soup, status = _fetch_soup(url)
    items = _extract_generic_links(
        soup,
        url,
        "RKMVERI Physics (Belur)",
        "kolkata_howrah",
        "Belur, Howrah",
        selectors=(".entry-content a", "article a", "main a"),
        require_event_keyword=True,
    )
    return items, {"http_status": status}


def scrape_jadavpur() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    url = "https://jadavpuruniversity.in/type-notifications/events/"
    soup, status = _fetch_soup(url)
    items = _extract_generic_links(
        soup,
        url,
        "Jadavpur University",
        "kolkata_howrah",
        "Jadavpur, Kolkata",
        strict_filter=True,
        selectors=("article a", ".entry-content a", "main a"),
        require_event_keyword=True,
    )
    return items, {"http_status": status}


def scrape_st_xaviers() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    url = "https://xas.sxccal.edu/events.html"
    soup, status = _fetch_soup(url)
    items = _extract_generic_links(
        soup,
        url,
        "St. Xavier's (FELO/XAS)",
        "kolkata_howrah",
        "Park Street, Kolkata",
        selectors=("main a", ".content a", "table a", "section a"),
        require_event_keyword=True,
    )
    return items, {"http_status": status}


def scrape_iapt_rc15() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    url = "https://www.iapt-rc15.org/ckmmswp.php"
    soup, status = _fetch_soup(url)
    items = _extract_generic_links(
        soup,
        url,
        "IAPT RC-15 (Kolkata/WB)",
        "kolkata_howrah",
        "Kolkata / West Bengal",
        selectors=("main a", "#content a", ".content a", "table a"),
        require_event_keyword=True,
    )
    return items, {"http_status": status}


def scrape_cessi() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    url = "https://cessi.iiserkol.ac.in/"
    soup, status = _fetch_soup(url)
    items = _extract_generic_links(
        soup,
        url,
        "CESSI (IISER Kolkata)",
        "west_bengal",
        "Mohanpur, West Bengal",
        selectors=("main a", ".content a", "article a"),
        require_event_keyword=True,
    )
    return items, {"http_status": status}


def scrape_iiserk_calendar() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    url = "http://calendar.iiserkol.ac.in/upcoming_events/?calendar=seminar.calendar"
    soup, status = _fetch_soup(url)
    items = _extract_generic_links(
        soup,
        url,
        "IISER Kolkata Seminars",
        "west_bengal",
        "Mohanpur, West Bengal",
        strict_filter=True,
        selectors=("table a", "main a", ".content a", "ul li a"),
    )
    return items, {"http_status": status}


def scrape_iiserk_physics_conferences() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    url = "https://physics.iiserkol.ac.in/conferences.php"
    soup, status = _fetch_soup(url)
    items: list[dict[str, Any]] = []
    for panel in soup.select(".panel"):
        heading = panel.select_one(".panel-heading, h3, h4, strong")
        title = _clean(heading.get_text(" ")) if heading else ""
        body_text = _clean(panel.get_text(" "))
        if len(title) < 10:
            continue
        a = panel.find("a", href=True)
        link = urljoin(url, a["href"]) if a else url
        items.append(
            _make_item(
                title=title,
                url=link,
                source_name="IISER Kolkata Physics (Conferences)",
                region_bucket="west_bengal",
                location_text="IISER Kolkata, Mohanpur",
                start_date=_extract_date(body_text),
                strict_filter=False,
                extra_text=body_text[:400],
            )
        )
    return items, {"http_status": status}


def scrape_iiserk_physics_seminars() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    url = "https://physics.iiserkol.ac.in/seminar.php"
    soup, status = _fetch_soup(url)
    items: list[dict[str, Any]] = []
    for panel in soup.select(".panel"):
        for row in panel.select("li, tr, p"):
            text = _clean(row.get_text(" "))
            if len(text) < 25 or "seminar]" not in text.lower() and "colloquium" not in text.lower():
                continue
            if "the department organizes" in text.lower() or "interested to present" in text.lower():
                continue
            a = row.find("a", href=True)
            link = urljoin(url, a["href"]) if a else url
            items.append(
                _make_item(
                    title=text[:160],
                    url=link,
                    source_name="IISER Kolkata Physics (Seminars)",
                    region_bucket="west_bengal",
                    location_text="IISER Kolkata, Mohanpur",
                    start_date=_extract_date(text),
                    strict_filter=False,
                    extra_text=text[:400],
                )
            )
    return items, {"http_status": status}


def scrape_iitkgp_cts() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    url = "http://www.cts.iitkgp.ac.in/"
    soup, status = _fetch_soup(url)
    items = _extract_generic_links(
        soup,
        url,
        "IIT Kharagpur CTS",
        "west_bengal",
        "Kharagpur, West Bengal",
        selectors=("main a", "#content a", "table a"),
        require_event_keyword=True,
    )
    return items, {"http_status": status}


def scrape_iitkgp_sathi() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    url = "https://sathi.iitkgp.ac.in/news/"
    soup, status = _fetch_soup(url)
    items = _extract_generic_links(
        soup,
        url,
        "IIT Kharagpur SATHI",
        "west_bengal",
        "Kharagpur, West Bengal",
        selectors=(".entry-content a", "article a", "main a"),
        require_event_keyword=True,
    )
    return items, {"http_status": status}


def scrape_visva_bharati() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    url = "https://www.visvabharati.ac.in/home/all-workshops/"
    soup, status = _fetch_soup(url)
    items = _extract_generic_links(
        soup,
        url,
        "Visva-Bharati",
        "west_bengal",
        "Santiniketan, West Bengal",
        strict_filter=True,
        selectors=(".entry-content a", "article a", "main a", "table a"),
        require_event_keyword=True,
    )
    return items, {"http_status": status}


def scrape_kalyani() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    url = "https://klyuniv.ac.in/conference/"
    soup, status = _fetch_soup(url)
    items: list[dict[str, Any]] = []
    for row in soup.select("table tr"):
        cells = [_clean(c.get_text(" ")) for c in row.find_all(["td", "th"])]
        if len(cells) < 3 or cells[0].lower() == "title":
            continue
        title = cells[0]
        if len(title) < 12:
            continue
        a = row.find("a", href=True)
        link = urljoin(url, a["href"]) if a else url
        row_text = " ".join(cells)
        items.append(
            _make_item(
                title=title,
                url=link,
                source_name="University of Kalyani",
                region_bucket="west_bengal",
                location_text="Kalyani, West Bengal",
                start_date=_extract_date(row_text),
                strict_filter=True,
                extra_text=row_text[:300],
            )
        )
    return items, {"http_status": status}


_SCRAPERS: list[tuple[str, str, Callable[[], tuple[list[dict[str, Any]], dict[str, Any]]]]] = [
    ("SNBNCBS Kolkata", "https://www.bose.res.in/InfoAnnouncements/ConferencesWorkshops.jsp", scrape_snbncbs),
    ("IACS Kolkata (Events)", "https://iacs.res.in/Event", scrape_iacs_events),
    ("IACS Kolkata (Seminars)", "https://iacs.res.in/Seminars", scrape_iacs_seminars),
    ("Bose Institute (CAPSS)", "https://jcbose.ac.in/conferences", scrape_bose_institute),
    ("ICSP Mukundapur", "https://csp.res.in/", scrape_icsp),
    ("Presidency University", "https://www.presiuniv.ac.in/web/event_details.php", scrape_presidency),
    ("RKMVERI Physics (Belur)", "https://physics.rkmvu.ac.in/workshops-and-conferences/", scrape_rkmveri),
    ("Jadavpur University", "https://jadavpuruniversity.in/type-notifications/events/", scrape_jadavpur),
    ("St. Xavier's (FELO/XAS)", "https://xas.sxccal.edu/events.html", scrape_st_xaviers),
    ("IAPT RC-15 (Kolkata/WB)", "https://www.iapt-rc15.org/ckmmswp.php", scrape_iapt_rc15),
    ("CESSI (IISER Kolkata)", "https://cessi.iiserkol.ac.in/", scrape_cessi),
    ("IISER Kolkata Seminars", "http://calendar.iiserkol.ac.in/upcoming_events/?calendar=seminar.calendar", scrape_iiserk_calendar),
    ("IISER Kolkata Physics (Conferences)", "https://physics.iiserkol.ac.in/conferences.php", scrape_iiserk_physics_conferences),
    ("IISER Kolkata Physics (Seminars)", "https://physics.iiserkol.ac.in/seminar.php", scrape_iiserk_physics_seminars),
    ("IIT Kharagpur CTS", "http://www.cts.iitkgp.ac.in/", scrape_iitkgp_cts),
    ("IIT Kharagpur SATHI", "https://sathi.iitkgp.ac.in/news/", scrape_iitkgp_sathi),
    ("Visva-Bharati", "https://www.visvabharati.ac.in/home/all-workshops/", scrape_visva_bharati),
    ("University of Kalyani", "https://klyuniv.ac.in/conference/", scrape_kalyani),
]


def _run_one(
    name: str,
    url: str,
    fn: Callable[[], tuple[list[dict[str, Any]], dict[str, Any]]],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    health: dict[str, Any] = {
        "source_name": name,
        "url": url,
        "status": "error",
        "http_status": None,
        "count": 0,
        "error": None,
        "checked_utc": _utc_now_iso(),
    }
    try:
        items, meta = fn()
        health["http_status"] = meta.get("http_status")
        health["status"] = "ok"
        health["count"] = len(items)
        return items, health
    except PermissionError as exc:
        health["status"] = "skipped"
        health["error"] = str(exc)
        return [], health
    except requests.exceptions.HTTPError as exc:
        status_code = exc.response.status_code if exc.response is not None else None
        health["http_status"] = status_code
        if status_code == 403:
            health["status"] = "skipped"
            health["error"] = "Blocked by server (HTTP 403) - respecting site block"
        else:
            health["error"] = f"{type(exc).__name__}: {exc}"
        return [], health
    except Exception as exc:
        health["error"] = f"{type(exc).__name__}: {exc}"
        return [], health


def fetch_all_kolkata_wb() -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]]]:
    """Run all Kolkata/Howrah/West Bengal HTML scrapers with crash isolation."""
    all_events: list[dict[str, Any]] = []
    health_map: dict[str, dict[str, Any]] = {}

    with ThreadPoolExecutor(max_workers=6) as pool:
        future_map = {
            pool.submit(_run_one, name, url, fn): name for name, url, fn in _SCRAPERS
        }
        for future in as_completed(future_map):
            name = future_map[future]
            items, health = future.result()
            all_events.extend(items)
            health_map[name] = health

    return all_events, health_map


if __name__ == "__main__":
    events, health_map = fetch_all_kolkata_wb()
    print(f"{'Institute':<28} {'Status':<8} {'HTTP':<6} {'Count':<6} Error")
    print("-" * 80)
    for name, _, _ in _SCRAPERS:
        h = health_map[name]
        err = (h.get("error") or "")[:60]
        print(f"{name:<28} {h['status']:<8} {str(h['http_status'] or '-'):<6} {h['count']:<6} {err}")
    print(f"\nTotal Kolkata/WB events fetched: {len(events)}")
