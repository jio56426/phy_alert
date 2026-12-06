"""Classifier for noise filtering, modality, geofencing, and topic tagging."""

from __future__ import annotations

from datetime import datetime
import re
from typing import Any
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")

NEGATIVE_DENYLIST = (
    "tender",
    "nit",
    "quotation",
    "pre-submission seminar",
    "presubmission",
    "viva-voce",
    "admission list",
    "holiday list",
    "attendance report",
    "retiring employees",
    "walk-in interview",
    "astrology",
    "allconferencealert",
    "yoga",
    "installation instructions",
    "inauguration of an exhibit",
    "biologics",
    "biosimilars",
)

POSITIVE_ALLOWLIST = (
    "physics",
    "astrophysics",
    "astronomy",
    "cosmology",
    "relativity",
    "gravitational",
    "quantum",
    "photonics",
    "optics",
    "plasma",
    "nuclear",
    "particle",
    "solar",
    "space science",
    "condensed matter",
    "statistical mechanics",
    "telescope",
    "spectroscopy",
    "jwst",
    "ligo",
    "aditya-l1",
    "rubin",
    "lsst",
    "ska",
)

_ONLINE_KEYWORDS = (
    "online",
    "virtual",
    "zoom",
    "webinar",
    "remote",
    "mooc",
    "streaming",
)

_KOLKATA_HOWRAH_TERMS = (
    "kolkata",
    "howrah",
    "bidhannagar",
    "salt lake",
    "shibpur",
    "belur",
    "jadavpur",
    "mukundapur",
    "park street",
    "college street",
    "newtown",
    "new town",
)

_WEST_BENGAL_TOWN_TERMS = (
    "iiser kolkata",
    "mohanpur",
    "haringhata",
    "kalyani",
    "kharagpur",
    "santiniketan",
    "burdwan",
    "bardhaman",
    "darjeeling",
    "siliguri",
    "malda",
    "nadia",
    "midnapore",
)

_WEST_BENGAL_STATE_TERMS = ("west bengal",)

_INDIA_OTHER_TERMS = (
    "pune",
    "bengaluru",
    "bangalore",
    "mumbai",
    "ahmedabad",
    "nainital",
    "chennai",
    "delhi",
    "new delhi",
    "hyderabad",
    "kanpur",
    "madras",
    "guwahati",
    "bhubaneswar",
    "trivandrum",
    "thiruvananthapuram",
    "indore",
    "roorkee",
    "varanasi",
    "chandigarh",
    "mohali",
    "tirupati",
    "udaipur",
    "kodaikanal",
    "india",
    "iucaa",
    "tifr",
    "icts",
    "isro",
    "iirs",
    "aries",
    "prl",
    "ncra",
    "rri",
    "iia",
    "imsc",
    "hri",
    "iop",
    "niser",
    "iisc",
)

_TOPIC_RULES: dict[str, tuple[str, ...]] = {
    "astrophysics": (
        "astrophysics",
        "astronomy",
        "cosmology",
        "galaxy",
        "galaxies",
        "exoplanet",
        "telescope",
        "jwst",
        "rubin",
        "lsst",
        "ska",
        "radio astronomy",
        "astroparticle",
    ),
    "solar-space": (
        "solar",
        "space science",
        "aditya-l1",
        "heliophysics",
        "planetary",
        "magnetosphere",
        "ionosphere",
        "satellite",
        "isro",
        "iirs",
    ),
    "gravitational-waves": (
        "gravitational",
        "ligo",
        "virgo",
        "kagra",
        "gwosc",
        "relativity",
        "black hole",
        "neutron star",
    ),
    "high-energy-physics": (
        "high energy",
        "high-energy",
        "particle",
        "hep",
        "nuclear",
        "cern",
        "lhc",
        "collider",
        "neutrino",
        "qcd",
        "astroparticle",
        "supergravity",
        "quantum field theory",
        "qft",
        "dark matter",
        "ads/ds",
        "ads/cft",
        "gauge theory",
    ),
    "quantum-condensed": (
        "quantum",
        "condensed matter",
        "statistical mechanics",
        "photonics",
        "optics",
        "laser",
        "superconduct",
        "topological",
        "spintronics",
        "spectroscopy",
        "entanglement",
        "majorana",
        "thermalisation",
        "thermalization",
        "many-body",
        "many-electron",
        "ultracold",
        "bose-hubbard",
        "dirac",
        "flat band",
        "magnetism",
    ),
    "computing-ml": (
        "machine learning",
        "deep learning",
        "artificial intelligence",
        "data science",
        "python",
        "computing",
        "simulation",
        "code/astro",
        "software",
    ),
}


def _contains_term(text: str, term: str) -> bool:
    if len(term) <= 4 and term.isalpha():
        return re.search(rf"\b{re.escape(term)}\b", text) is not None
    return term in text


def is_noise(text: str, strict_filter: bool = False) -> bool:
    """Return True if the event matches the denylist or fails strict physics/astro allowlist."""
    lowered = (text or "").lower()
    if any(_contains_term(lowered, term) for term in NEGATIVE_DENYLIST):
        return True
    if strict_filter:
        if not any(_contains_term(lowered, term) for term in POSITIVE_ALLOWLIST):
            return True
    return False


def _is_contact_or_non_title(title: str, url: str) -> bool:
    lower_url = (url or "").strip().lower()
    if lower_url.startswith(("tel:", "mailto:")):
        return True
    stripped_title = (title or "").strip()
    if stripped_title.lower().startswith(("http://", "https://")):
        return True
    if "{{" in stripped_title or "}}" in stripped_title or "{%" in stripped_title:
        return True
    if sum(c.isalpha() for c in stripped_title) < 4:
        return True
    lowered = re.sub(r"[^a-z0-9\s]+", "", stripped_title.lower()).strip()
    if lowered in {
        "photo gallery",
        "video gallery",
        "image gallery",
        "media gallery",
        "read more",
        "view all",
        "click here",
        "about us",
        "contact us",
    }:
        return True
    return False


def _is_stale_archive(title: str, start_date: str | None, url: str = "") -> bool:
    """Reject archive entries whose date, title, or URL references a past year or archive path."""
    current_year = datetime.now(IST).year
    if start_date:
        try:
            if int(start_date[:4]) < current_year:
                return True
        except ValueError:
            pass
    years = [int(y) for y in re.findall(r"\b(19\d{2}|20\d{2})\b", title or "")]
    if years and max(years) < current_year:
        return True

    lower_url = (url or "").lower()
    if not start_date:
        if any(seg in lower_url for seg in ("/previous/", "/archive/", "/archived/", "/past-events/", "/past_events/")):
            return True
        url_years = [int(y) for y in re.findall(r"(?:^|[/\-_])(19\d{2}|20\d{2})(?:[/\-_]|$)", lower_url)]
        if url_years and max(url_years) < current_year:
            return True
    return False


_ONLINE_REGISTRATION_NOISE = re.compile(
    r"\b(?:online\s+(?:registration|application|form|payment|submission)|"
    r"(?:register|apply|submit|submitted)\s+online)\b",
    re.IGNORECASE,
)


def detect_mode(text: str, default_mode: str = "offline") -> str:
    """Classify modality as hybrid, online, or offline."""
    cleaned = _ONLINE_REGISTRATION_NOISE.sub(" ", text or "")
    lowered = cleaned.lower()
    if "hybrid" in lowered:
        return "hybrid"
    if any(_contains_term(lowered, kw) for kw in _ONLINE_KEYWORDS):
        return "online"
    if default_mode in {"online", "hybrid", "offline"}:
        return default_mode
    return "offline"


def detect_region_bucket(text: str, default_bucket: str = "global") -> str:
    """Geofence event into kolkata_howrah, west_bengal, india_other, or global."""
    lowered = (text or "").lower()
    if any(_contains_term(lowered, term) for term in _WEST_BENGAL_TOWN_TERMS):
        return "west_bengal"
    if any(_contains_term(lowered, term) for term in _KOLKATA_HOWRAH_TERMS):
        return "kolkata_howrah"
    if any(_contains_term(lowered, term) for term in _WEST_BENGAL_STATE_TERMS):
        return "west_bengal"
    if any(_contains_term(lowered, term) for term in _INDIA_OTHER_TERMS):
        return "india_other"
    if default_bucket in {"kolkata_howrah", "west_bengal", "india_other", "global"}:
        return default_bucket
    return "global"


_FREE_PATTERNS = (
    "no registration fee",
    "no fee",
    "registration is free",
    "free of cost",
    "free of charge",
    "tuition-free",
    "fee waived",
    "complimentary",
    "open to all",
    "free",
)

_PAID_PATTERNS = (
    "registration fee",
    "course fee",
    "fee:",
    "fees:",
    "inr",
    "rs.",
    "₹",
    "usd",
    "eur",
    "€",
    "£",
    "payment",
)


_INSTITUTE_PATTERNS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("ICTS-TIFR", ("icts-tifr", "icts.res.in", "international centre for theoretical sciences")),
    ("HBCSE-TIFR", ("hbcse", "hbcse.tifr.res.in", "homi bhabha centre")),
    ("NCRA-TIFR", ("ncra", "ncra.tifr.res.in", "gmrt")),
    ("TIFR", ("tifr", "tifr.res.in", "tata institute of fundamental research")),
    ("IIA", ("iiap.res.in", "indian institute of astrophysics")),
    ("IUCAA", ("iucaa", "iucaa.in")),
    ("ARIES", ("aries.res.in", "aditya-l1 support cell")),
    ("ISRO / IIRS", ("isro", "iirs.gov.in")),
    ("IISER Kolkata", ("iiser kolkata", "iiser-k", "iiserkol.ac.in", "cessi")),
    ("SINP Kolkata", ("sinp", "saha.ac.in", "saha institute")),
    ("IACS Kolkata", ("iacs", "iacs.res.in")),
    ("SNBNCBS Kolkata", ("snbncbs", "bose.res.in", "s. n. bose")),
    ("Bose Institute", ("bose institute", "jcbose.ac.in")),
    ("VECC Kolkata", ("vecc", "vecc.gov.in")),
    ("ICSP Kolkata", ("icsp", "csp.res.in")),
    ("IIEST Shibpur", ("iiest", "iiests.ac.in")),
    ("Jadavpur University", ("jadavpur university", "jadavpuruniversity.in")),
    ("Presidency University", ("presidency university", "presiuniv.ac.in")),
    ("Calcutta University", ("calcutta university", "university of calcutta", "caluniv.ac.in")),
    ("RKMVERI Belur", ("rkmveri", "rkmvu.ac.in")),
    ("St. Xavier's Kolkata", ("st. xavier", "sxccal.edu")),
    ("IIT Kharagpur", ("iit kharagpur", "iitkgp.ac.in")),
    ("University of Kalyani", ("kalyani", "klyuniv.ac.in")),
    ("Visva-Bharati", ("visva-bharati", "visva bharati", "visvabharati.ac.in")),
    ("M.P. Birla Planetarium", ("birla planetarium", "mpbirlaplanetarium")),
    ("Science City Kolkata", ("science city", "sciencecitykolkata")),
    ("Perimeter Institute", ("perimeter institute", "perimeterinstitute.ca")),
    ("ICTP Trieste", ("ictp", "ictp.it")),
    ("STScI", ("stsci", "stsci.edu", "jwebbinar")),
    ("LIGO / GWOSC", ("ligo", "gwosc")),
    ("ESO", ("eso.org", "european southern observatory")),
    ("AAS", ("american astronomical society", "aas.org")),
)


def detect_institute(text: str, url: str = "") -> str | None:
    """Identify an institute name from text or URL domain."""
    combined = f"{text or ''} {url or ''}".lower()
    for label, keywords in _INSTITUTE_PATTERNS:
        if any(_contains_term(combined, kw) for kw in keywords):
            return label
    return None


def enrich_aggregator_source(source_name: str, text: str, url: str) -> str:
    """Include the detected institute (or domain) in source_name for RSS/Alert/KTN feeds."""
    is_feed = any(
        tag in (source_name or "").lower()
        for tag in ("rss", "alert", "ktn", "feed", "newsletter")
    )
    if not is_feed:
        return source_name

    institute = detect_institute(text, url)
    if institute and institute.lower() not in (source_name or "").lower():
        return f"{institute} · {source_name}"

    netloc = urlsplit(url or "").netloc.lower()
    if netloc.startswith("www."):
        netloc = netloc[4:]
    if netloc and netloc not in {"google.com", "kill-the-newsletter.com"} and netloc not in (source_name or "").lower():
        return f"{netloc} · {source_name}"

    return source_name


def detect_cost_hint(text: str, default_cost: str = "unknown") -> str:
    """Classify workshop cost as free, paid, or unknown."""
    lowered = (text or "").lower()
    if any(_contains_term(lowered, kw) for kw in _FREE_PATTERNS):
        return "free"
    if any(kw in lowered for kw in _PAID_PATTERNS):
        return "paid"
    if default_cost in {"free", "paid", "unknown"}:
        return default_cost
    return "unknown"


def detect_topics(text: str, existing_topics: list[str] | None = None) -> list[str]:
    """Tag topics from text while preserving any existing topic tags."""
    lowered = (text or "").lower()
    topics = {t.lower() for t in (existing_topics or []) if t}
    for topic, keywords in _TOPIC_RULES.items():
        if any(_contains_term(lowered, kw) for kw in keywords):
            topics.add(topic)
    return sorted(topics)


def classify_event(
    event: dict[str, Any],
    *,
    strict_filter: bool = False,
    extra_text: str = "",
) -> dict[str, Any] | None:
    """Filter noise and enrich an event with mode, region_bucket, and topics.

    Returns None if the event is rejected by the noise/allowlist filter.
    """
    combined_text = " ".join(
        filter(
            None,
            [
                event.get("title", ""),
                event.get("location_text", ""),
                event.get("url", ""),
                extra_text,
            ],
        )
    )

    if _is_contact_or_non_title(event.get("title", ""), event.get("url", "")):
        return None

    if _is_stale_archive(event.get("title", ""), event.get("start_date"), event.get("url", "")):
        return None

    if is_noise(combined_text, strict_filter=strict_filter):
        return None

    updated = dict(event)
    updated["source_name"] = enrich_aggregator_source(
        updated.get("source_name", ""), combined_text, updated.get("url", "")
    )
    updated["mode"] = detect_mode(combined_text, default_mode=event.get("mode", "offline"))
    updated["region_bucket"] = detect_region_bucket(
        combined_text, default_bucket=event.get("region_bucket", "global")
    )

    updated["topics"] = detect_topics(combined_text, existing_topics=event.get("topics"))
    updated["cost_hint"] = detect_cost_hint(
        combined_text, default_cost=event.get("cost_hint", "unknown")
    )
    return updated
