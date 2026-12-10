# BidSmart

Shortlists cars from a Manheim UK Excel export for bidding. Input: Manheim search-results .xlsx (up to 500 rows). Output: 10-20 cars, each with an AutoTrader-based maximum bid. CAP prices are not used.

Full plan: see PLAN.md. Build one step at a time; do not start the next step until the current step's check passes.

## Stack
- Python 3.12, LangGraph (orchestrator). No LLM in the tool, and no repair costs.
- openpyxl/pandas for Excel, httpx for APIs, Playwright for AutoTrader, Streamlit for the customer's page, pytest for tests

## Rules
- Secrets live in `.env` only (DVLA_API_KEY, DVSA_CLIENT_ID, DVSA_CLIENT_SECRET, DVSA_API_KEY, DVSA_TOKEN_URL, DVSA_SCOPE). Never print or commit them. `.env` is in `.gitignore`.
- Every node is a plain function with its own test in `tests/`. Write the test, run it, show the result.
- Scoring points and thresholds live in `config/scoring.yaml`, never hard-coded.
- AutoTrader: only search shortlist candidates (at most 40 graded) and not-graded cars (not graded: up to twice each), 1-2 at a time, a few seconds apart. If blocked or shown a CAPTCHA, stop and mark "price missing". Never try to get around a block.
- Cache API responses per reg in `cache/` so re-runs don't re-call APIs.
