# BidSmart

Shortlists cars from Manheim UK or BCA Excel exports for bidding. Input: Manheim search-results or BCA .xlsx (up to 1,000 rows). Output: up to 100 cars, each with an AutoTrader-based maximum bid. CAP prices are not used.

Full plan: see PLAN.md. Build one step at a time; do not start the next step until the current step's check passes.

## Stack
- Python 3.12, LangGraph (orchestrator). No repair costs.
- Claude Sonnet 5.5 (`anthropic` SDK, `config/claude.yaml`) writes MOT risk notes and checks AutoTrader adverts are the same version. It never sets a price or bid, is never sent a reg, lot, location or postcode, and BidSmart must work without it. `ANTHROPIC_API_KEY` is in `.env`; tests never call the real API.
- openpyxl for Excel, httpx for APIs (DVLA, DVSA, Google Calendar), Playwright for AutoTrader, pytest for tests
- The customer's page is served by Python's `http.server` (`bidsmart/web.py`) with plain HTML, CSS and JavaScript in `bidsmart/web_static/`

## Rules
- Secrets live in `.env` only (DVLA_API_KEY, DVSA_CLIENT_ID, DVSA_CLIENT_SECRET, DVSA_API_KEY, DVSA_TOKEN_URL, DVSA_SCOPE). Never print or commit them. `.env` is in `.gitignore`.
- Google sign-in files (`credentials.json`, `output/google_token.json`) are secrets too: never print, commit or package them.
- Every node is a plain function with its own test in `tests/`. Write the test, run it, show the result.
- Scoring points and thresholds live in `config/scoring.yaml`, never hard-coded.
- AutoTrader: only search shortlist candidates (at most 150 graded) and not-graded cars (not graded: up to twice each), 1-2 at a time, a few seconds apart. If blocked or shown a CAPTCHA, stop and mark "price missing". Never try to get around a block.
- Cache API responses per reg in `cache/` so re-runs don't re-call APIs.
