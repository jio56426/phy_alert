"""Unit tests for pipeline normalization and deduplication."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pipeline.classify import classify_event
from pipeline.dedupe import deduplicate_events
from pipeline.normalize import (
    canonicalize_url,
    extract_date_range,
    extract_registration_deadline,
    normalize_event,
    parse_date_ist,
)


def test_url_canonicalization():
    raw = "https://indico.saha.ac.in/event/12/?utm_source=twitter&utm_medium=social&id=5#section"
    assert canonicalize_url(raw) == "https://indico.saha.ac.in/event/12?id=5"

    raw_slash = "https://www.bose.res.in/InfoAnnouncements/"
    assert canonicalize_url(raw_slash) == "https://www.bose.res.in/InfoAnnouncements"

    assert canonicalize_url("javascript:alert(1)") == ""
    assert canonicalize_url("data:text/html,<script>alert(1)</script>") == ""

    g_redirect = "https://www.google.com/url?rct=j&sa=t&url=https%3A%2F%2Fwww.icts.res.in%2Fprogram%2Ftest%2F%3Futm_source%3Dga"
    assert canonicalize_url(g_redirect) == "https://www.icts.res.in/program/test"


def test_date_parsing_ist():
    assert parse_date_ist("2026-02-15") == "2026-02-15"
    # 2026-02-15T20:00:00Z is 2026-02-16 01:30:00 IST
    assert parse_date_ist("2026-02-15T20:00:00Z") == "2026-02-16"
    assert parse_date_ist({"date": "2026-03-01", "time": "10:00:00", "tz": "Asia/Kolkata"}) == "2026-03-01"
    assert parse_date_ist("not-a-date") is None
    assert parse_date_ist(None) is None


def test_deterministic_id():
    e1 = normalize_event({
        "title": "  Experimental High   Energy Physics  ",
        "url": "https://indico.saha.ac.in/event/12/?utm_source=x",
        "start_date": "2026-02-15",
        "source_name": "SINP",
        "source_tier": 1,
    })
    e2 = normalize_event({
        "title": "Experimental High Energy Physics",
        "url": "https://indico.saha.ac.in/event/12/",
        "start_date": "2026-02-15",
        "source_name": "SINP",
        "source_tier": 1,
    })
    assert e1["id"] == e2["id"]
    assert len(e1["id"]) == 16


def test_dedupe_stage1_url_and_tier_priority():
    tier2 = normalize_event({
        "title": "Astroparticle Workshop",
        "url": "https://indico.saha.ac.in/event/12/?utm_campaign=feed",
        "start_date": "2026-02-15",
        "registration_deadline": "2026-02-01",
        "source_name": "HTML Noticeboard",
        "source_tier": 2,
    })
    tier1 = normalize_event({
        "title": "Astroparticle Workshop (EHEPAP)",
        "url": "https://indico.saha.ac.in/event/12/",
        "start_date": "2026-02-15",
        "registration_deadline": None,
        "source_name": "SINP Indico",
        "source_tier": 1,
    })
    result = deduplicate_events([tier2, tier1])
    assert len(result) == 1
    assert result[0]["source_tier"] == 1
    assert result[0]["source_name"] == "SINP Indico"
    assert result[0]["registration_deadline"] == "2026-02-01"


def test_dedupe_stage2_title_and_date_window():
    tier2 = normalize_event({
        "title": "International Symposium on Gravitational Waves",
        "url": "https://csp.res.in/gw-symposium",
        "start_date": "2026-04-10",
        "registration_deadline": "2026-03-25",
        "source_name": "ICSP HTML",
        "source_tier": 2,
    })
    tier1 = normalize_event({
        "title": "International Symposium on Gravitational Waves",
        "url": "https://events.gw.iucaa.in/event/99",
        "start_date": "2026-04-12",  # within +2 days
        "registration_deadline": None,
        "source_name": "IUCAA GW Indico",
        "source_tier": 1,
    })
    far_event = normalize_event({
        "title": "International Symposium on Gravitational Waves",
        "url": "https://events.gw.iucaa.in/event/150",
        "start_date": "2026-04-20",  # >2 days apart
        "source_name": "IUCAA GW Indico",
        "source_tier": 1,
    })
    result = deduplicate_events([tier2, tier1, far_event])
    assert len(result) == 2
    merged = [r for r in result if r["start_date"] == "2026-04-12"][0]
    assert merged["source_tier"] == 1
    assert merged["registration_deadline"] == "2026-03-25"


def test_classify_noise_rejection():
    viva = normalize_event({
        "title": "PhD Viva-Voce Notice for Mr. X (Physics)",
        "url": "https://example.edu/viva.pdf",
        "start_date": "2026-05-01",
    })
    assert classify_event(viva, strict_filter=False) is None

    astrology = normalize_event({
        "title": "International Conference on Vedic Astrology",
        "url": "https://allconferencealert.com/astro",
        "start_date": "2026-05-02",
    })
    assert classify_event(astrology, strict_filter=False) is None

    phone = normalize_event({
        "title": "+91-33 2473 4971",
        "url": "tel:+913324734971",
        "start_date": None,
        "region_bucket": "kolkata_howrah",
    })
    assert classify_event(phone, strict_filter=False) is None

    template_title = normalize_event({
        "title": "{{news.News_text}}",
        "url": "https://cessi.iiserkol.ac.in/",
        "region_bucket": "west_bengal",
    })
    assert classify_event(template_title, strict_filter=False) is None

    gallery = normalize_event({
        "title": "📷 Photo Gallery",
        "url": "https://sathi.iitkgp.ac.in/gallery",
        "region_bucket": "west_bengal",
    })
    assert classify_event(gallery, strict_filter=False) is None

    stale_archive = normalize_event({
        "title": "Winter School on AstroParticle Physics (WAPP 2009)",
        "url": "https://jcbose.ac.in/conferences/wapp2009",
        "region_bucket": "kolkata_howrah",
    })
    assert classify_event(stale_archive, strict_filter=False) is None

    stale_prev_url = normalize_event({
        "title": "Winter School on AstroParticle Physics",
        "url": "https://jcbose.ac.in/conference/previous/wapp11",
        "region_bucket": "kolkata_howrah",
    })
    assert classify_event(stale_prev_url, strict_filter=False) is None

    presub = normalize_event({
        "title": "[Presubmission Open Seminar] Ria Kar (PhD Research Scholar)",
        "url": "https://calendar.iiserkol.ac.in/event/1",
        "region_bucket": "west_bengal",
    })
    assert classify_event(presub, strict_filter=False) is None

    raw_url_title = normalize_event({
        "title": "https://www.facebook.com/cessi.iiserkol/",
        "url": "https://www.facebook.com/cessi.iiserkol/",
        "region_bucket": "west_bengal",
    })
    assert classify_event(raw_url_title, strict_filter=False) is None


def test_classify_strict_vs_non_strict():
    history = normalize_event({
        "title": "Annual Workshop on Modern Bengali Literature",
        "url": "https://jadavpuruniversity.in/events/lit",
        "start_date": "2026-05-10",
        "location_text": "Jadavpur, Kolkata",
    })
    assert classify_event(history, strict_filter=True) is None
    assert classify_event(history, strict_filter=False) is not None

    quantum = normalize_event({
        "title": "Workshop on Quantum Optics and Photonics",
        "url": "https://jadavpuruniversity.in/events/quantum",
        "start_date": "2026-05-12",
        "location_text": "Jadavpur, Kolkata",
    })
    classified = classify_event(quantum, strict_filter=True)
    assert classified is not None
    assert classified["region_bucket"] == "kolkata_howrah"
    assert classified["mode"] == "offline"
    assert "quantum-condensed" in classified["topics"]


def test_classify_region_and_mode():
    online_india = normalize_event({
        "title": "Online Webinar on Aditya-L1 Solar Data Analysis",
        "url": "https://al1ssc.aries.res.in/webinar",
        "start_date": "2026-06-01",
        "location_text": "ARIES, Nainital (Zoom)",
    })
    res = classify_event(online_india, strict_filter=True)
    assert res is not None
    assert res["mode"] == "online"
    assert res["region_bucket"] == "india_other"
    assert "solar-space" in res["topics"]

    wb_event = normalize_event({
        "title": "CESSI Hybrid School on Astrophysics",
        "url": "https://cessi.iiserkol.ac.in/school",
        "start_date": "2026-06-15",
        "location_text": "IISER Kolkata, Mohanpur",
    })
    res_wb = classify_event(wb_event, strict_filter=False)
    assert res_wb is not None
    assert res_wb["mode"] == "hybrid"
    assert res_wb["region_bucket"] == "west_bengal"
    assert "astrophysics" in res_wb["topics"]


def test_classify_offline_all_regions_kept():
    offline_global = normalize_event({
        "title": "ICTP School on Cosmology",
        "url": "https://indico.ictp.it/event/1",
        "start_date": "2026-07-01",
        "location_text": "Trieste, Italy",
        "mode": "offline",
        "region_bucket": "global",
    })
    res_global = classify_event(offline_global)
    assert res_global is not None
    assert res_global["mode"] == "offline"
    assert res_global["region_bucket"] == "global"

    offline_india = normalize_event({
        "title": "IUCAA Workshop on Radio Astronomy",
        "url": "https://www.iucaa.in/event/2",
        "start_date": "2026-07-05",
        "location_text": "Pune, India",
        "mode": "offline",
        "region_bucket": "india_other",
    })
    res_india = classify_event(offline_india)
    assert res_india is not None
    assert res_india["mode"] == "offline"
    assert res_india["region_bucket"] == "india_other"

    offline_kolkata = normalize_event({
        "title": "SINP Workshop on Astroparticle Physics",
        "url": "https://indico.saha.ac.in/event/12",
        "start_date": "2026-07-10",
        "location_text": "Bidhannagar, Kolkata",
        "mode": "offline",
        "region_bucket": "kolkata_howrah",
    })
    res_kol = classify_event(offline_kolkata)
    assert res_kol is not None
    assert res_kol["mode"] == "offline"
    assert res_kol["region_bucket"] == "kolkata_howrah"


def test_classify_cost_hint():
    free_ev = normalize_event({
        "title": "Online School on Astrophysics (No Registration Fee)",
        "url": "https://example.edu/free",
        "start_date": "2026-08-01",
        "mode": "online",
    })
    assert classify_event(free_ev)["cost_hint"] == "free"

    paid_ev = normalize_event({
        "title": "Hands-on Quantum Workshop (Registration Fee: Rs. 1000)",
        "url": "https://example.edu/paid",
        "start_date": "2026-08-05",
        "location_text": "Kolkata",
    })
    assert classify_event(paid_ev)["cost_hint"] == "paid"

    online_reg_only = normalize_event({
        "title": "Summer School on Quantum Gravity",
        "url": "https://indico.saha.ac.in/event/99",
        "start_date": "2026-08-10",
        "location_text": "Bidhannagar, Kolkata",
    })
    res_reg = classify_event(
        online_reg_only,
        extra_text="In-person school. Online registration is mandatory before July 1.",
    )
    assert res_reg is not None
    assert res_reg["mode"] == "offline"


def test_date_range_and_deadline_extraction():
    assert extract_date_range("Aug 2-6, 2027 - Asteroseismic Science Consortium") == (
        "2027-08-02",
        "2027-08-06",
    )
    assert extract_date_range("5th IAGRG School from 8-19 Feb 2027 at IISER Kolkata") == (
        "2027-02-08",
        "2027-02-19",
    )
    assert extract_date_range("Jan 28 - Feb 2, 2027 Workshop") == (
        "2027-01-28",
        "2027-02-02",
    )
    assert (
        extract_registration_deadline("Last date for registration: January 15, 2027.")
        == "2027-01-15"
    )

    ev = normalize_event({
        "title": "5th IAGRG School from 8-19 Feb 2027 at IISER Kolkata",
        "url": "https://www.astron-soc.in/announcement/1",
        "start_date": "19 Feb 2027",
        "_extra_text": "Apply by: 2027-01-20.",
    })
    assert ev["start_date"] == "2027-02-08"
    assert ev["end_date"] == "2027-02-19"
    assert ev["registration_deadline"] == "2027-01-20"

    assert extract_date_range("scientific activity 13 Aug 2026 17 Dec 2026 PWF") == (
        "2026-08-13",
        "2026-12-17",
    )

    spec_ev = normalize_event({
        "title": "A discussion meeting on Spectroscopy of Advanced Materials",
        "url": "https://iacs.res.in/event/1",
        "start_date": "2026-03-30",
        "location_text": "Jadavpur, Kolkata",
    })
    res_spec = classify_event(spec_ev, strict_filter=True)
    assert res_spec is not None
    assert "quantum-condensed" in res_spec["topics"]
    assert "astrophysics" not in res_spec["topics"]


def test_rss_and_ktn_institute_enrichment():
    ktn_ev = normalize_event({
        "title": "Online School on String Theory and Quantum Gravity",
        "url": "https://www.icts.res.in/program/stqg2027",
        "start_date": "2027-01-10",
        "source_name": "KTN Feed #1",
        "source_tier": 4,
    })
    res = classify_event(ktn_ev, strict_filter=True)
    assert res is not None
    assert res["source_name"] == "ICTS-TIFR · KTN Feed #1"

    alert_ev = normalize_event({
        "title": "Astronomy Workshop at M.P. Birla Planetarium",
        "url": "https://www.google.com/url?url=https%3A%2F%2Fexample.org%2Fnews",
        "start_date": "2027-02-01",
        "source_name": "Birla & Science City Alert",
        "source_tier": 4,
    })
    res_alert = classify_event(alert_ev, strict_filter=True)
    assert res_alert is not None
    assert res_alert["url"] == "https://example.org/news"
    assert res_alert["source_name"] == "M.P. Birla Planetarium · Birla & Science City Alert"

