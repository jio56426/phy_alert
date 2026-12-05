# phy_alert — Astrophysics & Physics Workshop Tracker

Automated tracker for astrophysics and physics workshops, schools, and seminars across **Online (Global & India)**, **Kolkata / Howrah**, and **West Bengal**.

## Local Setup

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Run the pipeline locally without sending Telegram alerts:

```bash
SEED_ONLY=true python -m pipeline.run_all
```

Preview the static dashboard:

```bash
python -m http.server 8000 --directory site
```

Run unit tests:

```bash
pytest tests/test_pipeline.py
```

## GitHub Actions & Pages Deployment

1. Push this repository to a **public** GitHub repository.
2. Go to **Settings → Pages → Build and deployment → Source** and select **GitHub Actions**.
3. Go to **Settings → Secrets and variables → Actions** and add:
   - `TELEGRAM_BOT_TOKEN` — Bot token from `@BotFather`
   - `TELEGRAM_CHAT_ID` — Target chat or channel ID
4. Trigger **Scrape & Deploy PhyAlert** (`scrape_fast.yml`) manually with `seed_only=true` for the first run.

## Optional Tier 4 Private RSS Secrets

You can optionally configure private RSS bridges in GitHub Secrets (or `.env` locally) as JSON arrays of URLs or `{"name": "...", "url": "..."}` objects:

- `GOOGLE_ALERTS_JSON`: Personal Google Alerts RSS feeds for regional targets such as **M.P. Birla Planetarium**, **Science City Kolkata**, and regional West Bengal colleges.
- `KTN_FEEDS_JSON`: Kill the Newsletter RSS URLs for **AAS** / **ESO** / institutional email newsletters.

Example secret value:

```json
[
  {"name": "MP Birla Planetarium Alert", "url": "https://www.google.com/alerts/feeds/..."}
]
```
