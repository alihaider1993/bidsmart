# BidSmart pipeline (steps 1-7) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Load a Manheim export, check every car with DVLA and DVSA, and sort each into filtered, dropped, unverified or scored.

**Architecture:** Plain functions in `bidsmart/`, one module per concern, joined by a LangGraph graph. No AI and no pricing yet.

**Tech Stack:** Python 3.12, openpyxl, httpx, LangGraph, PyYAML, pytest, Playwright (test of AutoTrader only).

**Spec:** `PLAN.md`. Steps 8-13 get their own plan after Task 2's result is known.

## Global Constraints
- Secrets only in `.env`; never printed, logged or committed.
- Scoring points and thresholds only in `config/scoring.yaml`.
- Every node is a plain function with its own test; tests make no live API calls.
- Cache API responses per reg in `cache/` for 7 days.
- About 10 lookups in parallel; retry with delay on rate limits. DVLA is paced to 2 requests a second.
- AutoTrader: 1-2 at a time, a few seconds apart; on a block or CAPTCHA stop. Never work around it.
- `data/`, `cache/` and `output/` hold customer data and are not committed.
- Commit and push to the private `origin` after each step passes (owner's instruction, 2026-12-09).

## Review Focus
1. Uploaded file is not a Manheim export: a clear error, not an empty shortlist (Task 3).
2. Reg unknown to DVLA/DVSA (private plate): car is unverified, run continues (Tasks 4, 5).
3. Failed lookup must not be cached, or the car stays unverified for 7 days (Task 4).
4. MOT test with no odometer reading is skipped, never read as 0 miles (Task 6).
5. Make filter typed in any case ("ford" matches "FORD") (Task 6).

---

### Task 1: Project setup
**Files:** Create `.gitignore`, `.env`, `.env.example`, `requirements.txt`, `pytest.ini`, `bidsmart/__init__.py`, `tests/test_setup.py`, `config/`, `cache/`, `output/`.

- [ ] `git init`; ignore `.env`, `.venv/`, `data/`, `cache/`, `output/`, `__pycache__/`, `.pytest_cache/`.
- [ ] `.env.example` lists the seven variables in `CLAUDE.md` with empty values; `.env` is a copy for the owner to fill in.
- [ ] Create `.venv`, install dependencies, pin installed versions in `requirements.txt`, run `playwright install chromium`.
- [ ] `tests/test_setup.py` imports every dependency. Run `pytest -q`: PASS.
- [ ] `git status --porcelain` shows neither `.env` nor `data/`.

### Task 2: Throwaway AutoTrader test
**Files:** Create `spikes/autotrader_spike.py` (not imported by `bidsmart/`).

- [ ] Take 3 common cars from `data/`; search AutoTrader with a visible browser, one at a time, 5 seconds apart.
- [ ] Print match count and asking prices for each. Stop at the first block or CAPTCHA and say so.
- [ ] Owner compares with a manual search. Record the outcome in `PLAN.md`.

### Task 3: Excel loader
**Files:** Create `bidsmart/models.py`, `bidsmart/loader.py`, `tests/test_loader.py`.

**Produces:** `load_export(path: Path) -> list[Car]`; `class NotAManheimExport(ValueError)`; frozen dataclass `Car` with `reg: str`, `reg_date: date`, `make: str`, `model: str`, `odometer_warranted: bool`, and these, each `| None`: `lot_no, location, derivative, body, fuel, trans, colour, vat, v5, vcar, last_service, vendor` (`str`), `event_date, mot_expiry` (`date`), `odometer_miles, grade, keepers, services` (`int`).

- [ ] Tests build a small workbook in `tmp_path` with the two header rows:
  - `test_merges_two_header_rows` ("Number Of"/"Keys" resolves; rows load)
  - `test_blanks_and_dash_are_none`
  - `test_km_converted_and_hours_is_none` (100,000 Km -> 62137; Hours -> None)
  - `test_colour_drops_trim` ("GREY(BLACK)" -> "GREY")
  - `test_wrong_file_raises` (missing "Reg No." -> `NotAManheimExport`)
- [ ] Run: FAIL. Implement. Run: PASS.
- [ ] Check on real files: 500 and 207 cars.

### Task 4: DVLA client
**Files:** Create `bidsmart/cache.py`, `bidsmart/dvla.py`, `tests/test_dvla.py`.

**Produces:** `read_cache(dir: Path, name: str, max_age_days: int = 7) -> dict | None`, `write_cache(dir: Path, name: str, data: dict) -> None`; `lookup_dvla(reg: str, client: httpx.Client, api_key: str, cache_dir: Path) -> DvlaResult` with `ok: bool`, `colour: str | None`, `marked_for_export: bool`, `error: str | None`.

POST `https://driver-vehicle-licensing.api.gov.uk/vehicle-enquiry/v1/vehicles`, header `x-api-key`, body `{"registrationNumber": reg}`. Check URL and field names against GOV.UK's current API docs first.

- [ ] Tests with `httpx.MockTransport`: `test_parses_colour_and_export_marker`, `test_404_is_not_ok` (no exception), `test_429_retried_then_succeeds`, `test_success_cached_second_call_makes_no_request`, `test_failure_not_cached`, `test_cache_older_than_7_days_ignored`.
- [ ] Run: FAIL. Implement. Run: PASS.
- [ ] Live check: one known reg matches GOV.UK vehicle check.

### Task 5: DVSA client
**Files:** Create `bidsmart/dvsa.py`, `tests/test_dvsa.py`.

**Consumes:** `read_cache`, `write_cache`.
**Produces:** `MotTest(date: date, passed: bool, miles: int | None, advisories: tuple[str, ...])`; `DvsaResult(ok: bool, tests: tuple[MotTest, ...], error: str | None)`; `DvsaClient(client: httpx.Client, client_id, client_secret, api_key, token_url, scope, cache_dir)` with `.lookup(reg: str) -> DvsaResult`. Tests are returned oldest first.

OAuth2 client-credentials token, reused until expiry; then GET `https://history.mot.api.gov.uk/v1/trade/vehicles/registration/{reg}` with bearer token and `X-API-Key`. Check URL and field names against DVSA's current API docs first.

- [ ] Tests: `test_token_requested_once_for_two_lookups`, `test_parses_tests_oldest_first`, `test_km_reading_converted`, `test_unread_odometer_is_none`, `test_vehicle_with_no_tests_is_ok_and_empty`, `test_404_is_not_ok`.
- [ ] Run: FAIL. Implement. Run: PASS.
- [ ] Live check: same reg matches GOV.UK "Check MOT history".

### Task 6: Filters and scorer
**Files:** Create `config/scoring.yaml`, `bidsmart/filters.py`, `bidsmart/scorer.py`, `tests/test_filters.py`, `tests/test_scorer.py`.

**Produces:** `Filters(min_age: float | None, max_age: float | None, max_miles: int | None, include_makes: tuple[str, ...], exclude_makes: tuple[str, ...])`, all optional; `exclusion_reason(car: Car, filters: Filters, today: date) -> str | None`; `score_car(car: Car, dvla: DvlaResult, dvsa: DvsaResult, today: date, rules: dict) -> Assessment`, where `Assessment(status: Literal["scored","dropped","unverified"], score: int | None, reasons: list[str], flags: list[str])`.

Rules, points and margins: `PLAN.md` "Rules", copied into the YAML. Order: dropped beats unverified beats scored. Budget is not a filter here (it needs prices).

- [ ] Filter tests: past event date excluded; today kept; no event date kept; `include_makes=("ford",)` keeps "FORD"; age and mileage limits.
- [ ] Scorer tests: one per drop rule (write-off S, write-off N, export marker, mileage drop of 1,001, odometer 1,001 under MOT); 1,000 not dropped; missing reading between two tests not a drop; colour mismatch and missing V5 flagged only; no grade, no odometer, failed lookup each unverified; under-3 with no MOT scores 100; one test per points rule; clean car scores 100.
- [ ] Run: FAIL. Implement. Run: PASS.

### Task 7: Graph without AI
**Files:** Create `bidsmart/graph.py`, `main.py`, `tests/test_graph.py`.

**Consumes:** everything above.
**Produces:** `run_pipeline(path: Path, filters: Filters, today: date, dvla: Callable[[str], DvlaResult], dvsa: Callable[[str], DvsaResult], max_concurrency: int = 10) -> list[Result]`, `Result(car: Car, status: Literal["filtered","scored","dropped","unverified"], score: int | None, reasons: list[str], flags: list[str])`.

- [ ] Tests with fake lookups: `test_every_car_has_one_result`; `test_lookup_that_raises_becomes_unverified`; `test_filtered_cars_are_not_looked_up`.
- [ ] Run: FAIL. Implement. Run: PASS.
- [ ] Live check: `python main.py <export> --limit 10`, then `--limit 100`: counts by status add up to the limit.
