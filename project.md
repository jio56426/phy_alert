# Astrophysics & Physics Workshop Tracker (Online + Kolkata / Howrah / West Bengal)

## 1. AI Execution Guardrails (STRICT — READ BEFORE DOING ANYTHING)

You are building this project **one atomic task at a time**. Follow these rules without exception:

1. **One Task Per Turn:** Execute ONLY the single task requested by the user. Do NOT start, scaffold, or preview future tasks.
2. **Stop & Verify:** After completing a task, run the exact local verification commands listed in that task, report the real output, and **STOP**. Wait for the user to confirm before moving to the next task.
3. **Strict Scope:** Do NOT edit files outside the current task's "Files to Create / Touch" list unless fixing a direct import/syntax bug in the current task.
4. **Local First, Online Later:** Tasks 1–10 must run and pass 100% locally. Do NOT create `.github/workflows/` files or push anything until Task 11.
5. **Zero Hardcoded Secrets:** Never write `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`, Kill the Newsletter URLs, or personal Google Alerts RSS URLs into any tracked file or inside `site/`. Read them strictly from environment variables (`.env` locally, GitHub Secrets online).
6. **Zero Hallucinated URLs:** Only use the verified institutional URLs listed in this document. Never add commercial conference aggregators (e.g., `allconferencealert.com`).
7. **Crash Isolation:** Every individual scraper must be wrapped in `try/except` so one broken or slow university website never crashes the pipeline.
8. **All Modalities Kept:** All verified online, hybrid, and offline Seminars, Colloquia, and Workshops are kept and filterable by region (`India`, `West Bengal`, `Kolkata & Howrah`, `Global`).

### Four Simple Guardrails to Stay 100% Safe

1. **Never store personal contact info:** Only save `title`, dates, location, institute, and `url`. Never scrape or store coordinator emails or phone numbers.
2. **Use an honest User-Agent:** Identify the bot politely (e.g., `PhyAlert/1.0 (Non-commercial student workshop aggregator; +https://github.com/phy_alert)`). Never pretend to be Chrome.
3. **Never bypass logins or paywalls:** Stick strictly to publicly visible pages and official feeds.
4. **Respect blocks and `robots.txt`:** If an institute's server blocks a request or its `robots.txt` disallows bots, skip that site rather than trying to circumvent it.

---

## 2. Architecture & Tech Stack

* **Language:** Python 3.12 (`requests`, `beautifulsoup4`, `feedparser`, `icalendar`, `python-dateutil`, `python-dotenv`)
* **Frontend:** Vanilla HTML/CSS/JS inside `site/` (zero build tools, instant local testing via `python -m http.server`, zero-cost GitHub Pages hosting)
* **Storage:** Static JSON files in `data/` (`workshops.json`, `seen_ids.json`, `health.json`), copied to `site/data/` on every run
* **Notifications:** Telegram Bot API (batched digests, rate-limit safe)
* **Hosting & Automation (Phase D):** Public GitHub Repository + GitHub Actions (`Asia/Kolkata` cron) + GitHub Pages (`actions/deploy-pages@v4`)

### Target Directory Structure

```text
.
├── .env.example
├── .gitignore
├── requirements.txt
├── project.md
├── scrapers/
│   ├── __init__.py
│   ├── indico_adapter.py
│   ├── rss_adapter.py
│   ├── kolkata_wb_html.py
│   └── global_india_html.py
├── pipeline/
│   ├── __init__.py
│   ├── normalize.py
│   ├── classify.py
│   ├── dedupe.py
│   ├── notify_telegram.py
│   └── run_all.py
├── tests/
│   ├── test_pipeline.py
├── data/
│   ├── workshops.json
│   ├── seen_ids.json
│   └── health.json
├── site/
│   ├── index.html
│   ├── style.css
│   ├── app.js
│   └── data/            # Auto-synced copy of workshops.json & health.json
└── .github/
    └── workflows/
        ├── scrape_fast.yml
        └── keepalive.yml

```

### Canonical Workshop Schema (`data/workshops.json`)

```json
{
  "id": "sha256_first_16_chars",
  "title": "Experimental High Energy Particle and Astroparticle Physics (EHEPAP-2026)",
  "source_name": "SINP Kolkata (Indico)",
  "source_tier": 1,
  "url": "[https://indico.saha.ac.in/event/12/](https://indico.saha.ac.in/event/12/)",
  "start_date": "2026-02-15",
  "end_date": "2026-02-23",
  "registration_deadline": null,
  "mode": "offline",
  "region_bucket": "kolkata_howrah",
  "location_text": "1/AF, Bidhannagar, Kolkata-700064, West Bengal",
  "topics": ["astroparticle", "high-energy-physics"],
  "cost_hint": "unknown",
  "first_seen_utc": "2026-12-04T15:15:00Z"
}

```

---

## 3. Atomic Task Breakdown

### PHASE A: Local Foundation & Core Logic

#### Task 1: Project Scaffold & Environment Setup

* **Goal:** Create the folder skeleton, dependencies, `.gitignore`, `.env.example`, and empty JSON data files.
* **Files to Create:** `requirements.txt`, `.gitignore`, `.env.example`, `scrapers/__init__.py`, `pipeline/__init__.py`, `data/workshops.json` (`[]`), `data/seen_ids.json` (`{}`), `data/health.json` (`{}`).
* **Dependencies (`requirements.txt`):** `requests`, `beautifulsoup4`, `feedparser`, `icalendar`, `python-dateutil`, `python-dotenv`, `pytest`.
* **`.gitignore`:** Must ignore `.env`, `__pycache__/`, `.venv/`, `*.pyc`, `.pytest_cache/`.
* **Verification:**
* [ ] `python -m venv .venv && source .venv/bin/activate && pip install -r requirements.txt` succeeds with 0 errors.
* [ ] All three JSON files in `data/` parse cleanly via `python -c "import json; [json.load(open(f)) for f in ['data/workshops.json','data/seen_ids.json','data/health.json']]"`.



---

#### Task 2: Normalizer & Two-Stage Deduplicator

* **Goal:** Standardize raw scraped dicts into the canonical schema and deduplicate cross-posted events.
* **Files to Create:** `pipeline/normalize.py`, `pipeline/dedupe.py`, `tests/test_pipeline.py`.
* **Requirements:**
* `normalize.py`: Clean whitespace, canonicalize URLs (strip UTM/tracking params and trailing slashes), parse dates to `YYYY-MM-DD` (defaulting to `Asia/Kolkata`), and generate deterministic 16-char `id = sha256(f"{norm_title}|{start_date}|{domain}")[:16]`.
* `dedupe.py`: Stage 1 matches canonical URL; Stage 2 matches normalized lowercase title tokens + start date within ±2 days. When duplicates collide, keep the record with the lower `source_tier` (higher authority) and merge non-null `registration_deadline`.


* **Verification:**
* [ ] `pytest tests/test_pipeline.py` passes tests for URL canonicalization, date parsing, and cross-posted duplicate merging (e.g., same event from Tier 1 Indico vs Tier 2 HTML).



---

#### Task 3: Classifier (Geofencing, Modality & Noise Filter)

* **Goal:** Tag `mode`, `region_bucket`, and `topics`, and block administrative/predatory noise.
* **Files to Create:** `pipeline/classify.py` (and add unit tests to `tests/test_pipeline.py`).
* **Requirements:**
* **Universal Negative Denylist (always reject):** `tender`, `nit`, `quotation`, `pre-submission seminar`, `viva-voce`, `admission list`, `holiday list`, `attendance report`, `retiring employees`, `walk-in interview`, `astrology`, `allconferencealert`, `yoga`.
* **Positive Physics/Astro Allowlist (enforced when `strict_filter=True` on multidisciplinary portals):** `physics`, `astrophysics`, `astronomy`, `cosmology`, `relativity`, `gravitational`, `quantum`, `photonics`, `optics`, `plasma`, `nuclear`, `particle`, `solar`, `space science`, `condensed matter`, `statistical mechanics`, `telescope`, `spectroscopy`, `jwst`, `ligo`, `aditya-l1`, `rubin`, `lsst`, `ska`.
* **Modality (`mode`):** `online` / `hybrid` if text matches `online`, `virtual`, `zoom`, `webinar`, `remote`, `mooc`, `hybrid`, `streaming`; otherwise `offline`.
* **Geofencing (`region_bucket`):**
* `kolkata_howrah`: Kolkata, Howrah, Bidhannagar, Salt Lake, Shibpur, Belur, Jadavpur, Mukundapur, Park Street, College Street, Newtown.
* `west_bengal`: Mohanpur, Haringhata, Kalyani, Kharagpur, Santiniketan, Burdwan, Bardhaman, Darjeeling, Siliguri, Malda, Nadia, Midnapore, West Bengal.
* `india_other`: Other Indian cities/institutes (Pune, Bengaluru, Mumbai, Ahmedabad, Nainital, Chennai, Delhi, etc.).
* `global`: Everything else.




* **Verification:**
* [ ] `pytest tests/test_pipeline.py` passes tests verifying noise rejection (viva PDF, astrology conference), strict vs non-strict filtering, and accurate `region_bucket` + `mode` assignment.



---

### PHASE B: Local Scrapers (Tier by Tier)

#### Task 4: Tier 1 — Unified Indico API Adapter

* **Goal:** Fetch structured upcoming events from Indico portals using `/export/categ/0.json?from=today&pretty=yes`.
* **Files to Create:** `scrapers/indico_adapter.py`.
* **Sources:**
* SINP Kolkata: `https://indico.saha.ac.in` (`region_bucket`: `kolkata_howrah`, `strict_filter`: `False`)
* VECC Kolkata: `https://events.vecc.gov.in` (`region_bucket`: `kolkata_howrah`, `strict_filter`: `False`)
* IUCAA GW Indico: `https://events.gw.iucaa.in` (`region_bucket`: `india_other`, `strict_filter`: `False`)
* ICTP Trieste: `https://indico.ictp.it` (`region_bucket`: `global`, `strict_filter`: `False`)
* Perimeter Institute: `https://events.perimeterinstitute.ca` (`region_bucket`: `global`, `strict_filter`: `False`)


* **Requirements:** 15-second HTTP timeout per request, custom `User-Agent`, return `(events_list, health_dict)` per source.
* **Verification:**
* [ ] Running `python -m scrapers.indico_adapter` prints fetched item counts and HTTP status per portal without crashing if one portal times out.



---

#### Task 5: Tier 1 — RSS & iCal Feed Adapter

* **Goal:** Fetch global astronomy/physics feeds via `feedparser` and `icalendar`.
* **Files to Create:** `scrapers/rss_adapter.py`.
* **Sources:**
* CADC International Astronomy Meetings: `https://www.cadc-ccda.hia-iha.nrc-cnrc.gc.ca/meetings/rssFeed`
* USRA / LPI Planetary Sciences: `https://www.hou.usra.edu/meetings/calendar/rss.xml`
* EGU Meetings: `https://www.egu.eu/meetings/rss/`
* MPS Solar System Seminars: `https://www.mps.mpg.de/news/seminars.rss`


* **Requirements:** Support reading optional private RSS feed URLs from env vars `KTN_FEEDS_JSON` and `GOOGLE_ALERTS_JSON` (skip gracefully if unset).
* **Verification:**
* [ ] Running `python -m scrapers.rss_adapter` prints parsed event counts from CADC/USRA/EGU/MPS with valid titles and URLs.



---

#### Task 6: Tier 2 — Kolkata, Howrah & West Bengal HTML Scrapers

* **Goal:** Scrape static HTML tables and noticeboards for local campuses using `requests` + `BeautifulSoup`.
* **Files to Create:** `scrapers/kolkata_wb_html.py`.
* **Sources (each isolated in its own helper function):**
* **Kolkata & Howrah:**
* SNBNCBS: `https://www.bose.res.in/InfoAnnouncements/ConferencesWorkshops.jsp` (explicitly skip `"No event found"` rows)
* IACS: `https://iacs.res.in/Event` and `https://iacs.res.in/Seminars`
* Bose Institute (CAPSS): `https://jcbose.ac.in/conferences`
* ICSP Mukundapur: `https://csp.res.in/`
* Presidency Univ. (SoA): `https://www.presiuniv.ac.in/web/event_details.php` (`strict_filter=True`)
* RKMVERI Physics (Belur): `https://physics.rkmvu.ac.in/workshops-and-conferences/`
* Jadavpur Univ.: `https://jadavpuruniversity.in/type-notifications/events/` (`strict_filter=True`)
* St. Xavier's (FELO/XAS): `https://xas.sxccal.edu/events.html`
* IAPT RC-15: `https://www.iapt-rc15.org/ckmmswp.php`


* **West Bengal Corridor:**
* IISER Kolkata Physics & CESSI: `https://cessi.iiserkol.ac.in/`, `http://calendar.iiserkol.ac.in/upcoming_events/?calendar=seminar.calendar`, `https://physics.iiserkol.ac.in/conferences.php`, and `https://physics.iiserkol.ac.in/seminar.php`
* IIT Kharagpur CTS & SATHI: `http://www.cts.iitkgp.ac.in/` and `https://sathi.iitkgp.ac.in/news/`
* Visva-Bharati: `https://www.visvabharati.ac.in/home/all-workshops/` (`strict_filter=True`)
* Univ. of Kalyani: `https://klyuniv.ac.in/conference/` (`strict_filter=True`)




* **Verification:**
* [ ] Running `python -m scrapers.kolkata_wb_html` prints a clean per-institute summary table (status, count, errors) and completes in under 45 seconds.



---

#### Task 7: Tier 2 — Pan-India & Global Online HTML Scrapers

* **Goal:** Scrape verified national and global online workshop pages.
* **Files to Create:** `scrapers/global_india_html.py`.
* **Sources:**
* ISRO / IIRS Outreach: `https://www.iirs.gov.in/EDUSAT-News`
* IUCAA Events & Outside-IUCAA: `https://www.iucaa.in/en/iucaa-events` and `https://www.iucaa.in/en/16-english`
* Astronomical Society of India (ASI): `https://www.astron-soc.in/meetings` and `https://www.astron-soc.in/announcement`
* ICTP Trieste (Public Events): `https://www.ictp.it/home/events`
* RRI Bengaluru (Events): `https://www.rri.res.in/events`
* INSPIRE-HEP Conferences API (India & Global): `https://inspirehep.net/api/conferences`
* ARIES Aditya-L1 Support Cell: `https://al1ssc.aries.res.in/`
* STScI JWebbinars: `https://www.stsci.edu/jwst/science-execution/jwebbinars`
* LIGO GWOSC Workshops: `https://gwosc.org/workshops/`
* Code/Astro: `https://semaphorep.github.io/codeastro/`
* HSF Events: `https://hepsoftwarefoundation.org/events.html`


* **Verification:**
* [ ] Running `python -m scrapers.global_india_html` prints per-source counts and handles any SSL/timeout hiccups gracefully without crashing.



---

#### Task 8: Master Local Runner & Health Tracker

* **Goal:** Wire all scrapers → normalizer → classifier → deduplicator → JSON writers → `site/data/` sync.
* **Files to Create:** `pipeline/run_all.py`.
* **Requirements:**
* Run all 4 scraper modules, collect all raw items and per-source health stats (`last_ok_utc`, `status`, `count`, `consecutive_failures`).
* Diff against `data/seen_ids.json` to identify `new_events`.
* Write updated `data/workshops.json`, `data/seen_ids.json`, `data/health.json`, and copy `workshops.json` + `health.json` into `site/data/`.
* Respect `SEED_ONLY=true` env var (populates data without triggering notifications).


* **Verification:**
* [ ] Run `SEED_ONLY=true python -m pipeline.run_all` locally.
* [ ] Confirm `data/workshops.json`, `data/health.json`, and `site/data/workshops.json` are populated with valid, deduplicated, noise-free JSON.



---

### PHASE C: Local Web Dashboard & Telegram Testing

#### Task 9: Static Web Dashboard (`site/`)

* **Goal:** Build a clean, dark-mode responsive dashboard that reads `./data/workshops.json` and `./data/health.json`.
* **Files to Create:** `site/index.html`, `site/style.css`, `site/app.js`.
* **Features:**
* **Location & Mode Tabs:** `All`, `Online (Global)`, `Online (India)`, `Kolkata & Howrah`, `West Bengal`.
* **Search & Topic Pills:** Live text search + topic filter chips (`Astrophysics`, `Solar & Space`, `Gravitational Waves`, `HEP`, `Quantum/Condensed`, `Computing/ML`).
* **Smart Sorting:** Toggle between `Upcoming Soonest` and `Newly Added`; checkbox to hide past events (using visitor's local IST date).
* **Source Health Drawer:** Collapsible panel rendering `health.json` (green/red status dot, item count, last fetch time per institute).


* **Verification:**
* [ ] Run `python -m http.server 8000 --directory site`, open `http://localhost:8000`, and verify tabs, search, topic filters, and health drawer work with 0 browser console errors.



---

#### Task 10: Telegram Batched Digest Notifier (Local Test)

* **Goal:** Send clean, rate-limit-safe HTML digests for newly discovered workshops.
* **Files to Create:** `pipeline/notify_telegram.py` (and hook into `pipeline/run_all.py`).
* **Requirements:**
* Skip if `SEED_ONLY=true` or if `TELEGRAM_BOT_TOKEN` / `TELEGRAM_CHAT_ID` are missing.
* Group `new_events` into max 3 digests: `[ONLINE]`, `[KOLKATA / HOWRAH]`, `[WEST BENGAL / INDIA]`.
* Cap at 8 items per message, set `disable_web_page_preview: true`, and sleep `3` seconds between messages.
* Send a short maintainer alert if any source hits `consecutive_failures >= 3`.


* **Verification:**
* [ ] Add real token/chat ID to local `.env`, run a dry test with 2 mock new events, and confirm the formatted digest arrives in Telegram.



---

### PHASE D: Going Online (GitHub Actions + GitHub Pages)

#### Task 11: Production GitHub Actions Workflow & Pages Deploy

* **Goal:** Automate twice-daily scraping, JSON commits, Telegram alerts, and GitHub Pages deployment.
* **Files to Create:** `.github/workflows/scrape_fast.yml`.
* **Requirements:**
* Cron schedule: `cron: '17 7,19 * * *'` with `timezone: 'Asia/Kolkata'` + `workflow_dispatch` with `seed_only` boolean input.
* `timeout-minutes: 15`, `concurrency` group with `cancel-in-progress: true`.
* Permissions: `contents: write`, `pages: write`, `id-token: write`.
* Auto-commit `data/workshops.json`, `data/seen_ids.json`, `data/health.json` only if `git diff --staged --quiet` detects changes.
* Deploy `./site` via `actions/upload-pages-artifact@v3` + `actions/deploy-pages@v4`.


* **Verification:**
* [ ] Push repo to a **public** GitHub repository, set Secrets (`TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`), set **Settings → Pages → Source: GitHub Actions**.
* [ ] Trigger `workflow_dispatch` with `seed_only=true` and confirm green run + live GitHub Pages URL.



---

#### Task 12: 60-Day Cron Keepalive & Tier 4 Private RSS Secrets

* **Goal:** Prevent GitHub from silently disabling the cron job after 60 days of inactivity and document private RSS bridge setup.
* **Files to Create:** `.github/workflows/keepalive.yml`, `README.md` (concise setup & secrets guide).
* **Requirements:**
* `keepalive.yml` runs monthly (`cron: '23 6 1 * *'`, `timezone: 'Asia/Kolkata'`) and calls GitHub's workflow enable API (`PUT /repos/${{ github.repository }}/actions/workflows/scrape_fast.yml/enable`).
* `README.md` documents how to optionally add `GOOGLE_ALERTS_JSON` (for M.P. Birla Planetarium, Science City, and regional WB colleges) and `KTN_FEEDS_JSON` (for AAS/ESO newsletters) in GitHub Secrets.


* **Verification:**
* [ ] YAML syntax validated and `keepalive.yml` runs cleanly via manual `workflow_dispatch`.
