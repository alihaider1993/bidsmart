# BidSmart pricing and app (steps 8-13) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Turn scored cars into a priced shortlist with a max bid each, run by the customer from one local page.

**Architecture:** Repairs are a fixed amount by grade; ranking and money are plain code, with no LLM. AutoTrader is searched in rank order until the shortlist is full. A Streamlit page drives the same functions.

**Tech Stack:** Python 3.12, LangGraph, Playwright, openpyxl, Streamlit 1.68.0, pytest.

**Spec:** `PLAN.md`. Steps 1-7: `2026-12-09-bidsmart-pipeline.md`.

## Global Constraints
- Repair amounts by grade: 1 £0, 2 £100, 3 £250, 4 £500, 5 £900, in `config/money.yaml`.
- AutoTrader: one search at a time, at least 8 seconds apart, visible browser, at most 40 searches a run. On a block or CAPTCHA stop all searching. Never work around it.
- A missing grade or price gives no max bid. It is never treated as £0.
- Money values live in `config/money.yaml`; the customer's edits are saved in `output/settings.json`.
- Tests make no live API or website calls.
- Cache prices in `cache/` for 7 days.
- Commit and push after each task passes.

## Review Focus
1. A grade the export has never shown (e.g. 6 or U): no repair amount and no max bid, never £0 (Task 1).
2. AutoTrader blocks partway: cars already priced keep their bids, the rest show "price missing" (Task 2, 3).
3. A max bid of zero or less shows "not worth bidding", never a negative number (Task 3).
4. Customer clears a money box or types text: clear message, no crash, no silent £0 (Task 4).
5. The downloaded Excel opened with a cell starting `=` from the export (vendor, derivative) is stored as text (Task 3).

---

### Task 1 (step 8): Repair amounts and ranking
**Files:** Create `config/money.yaml`, `bidsmart/ranking.py`, `tests/test_ranking.py`.

**Produces:**
- `load_money_rules(path: Path = MONEY_PATH) -> dict`, with key `repairs_by_grade`.
- `repair_amount(grade: int | None, rules: dict) -> int | None`: None for no or unknown grade.
- `rank(results: list[Result], today: date, older_age: int) -> list[Result]`: scored cars only; cars aged `older_age`+ and the rest take turns, older first; within each: score desc, lower grade, newer, fewer miles.
- `config/money.yaml` key `shortlist_defaults`: `min_age` 6, `older_group_age` 10, `max_selling_price` 10000, `lower_section_below` 5000.

- [ ] Tests: each grade's amount; no grade and unknown grade give None; only scored cars ranked; each tie-break.
- [ ] Run: FAIL. Implement. Run: PASS.
- [ ] Live check: ranked list from a real export looks sensible to the owner.

### Task 2 (step 9): AutoTrader prices
**Files:** Create `bidsmart/autotrader.py`, `config/autotrader.yaml`, `tests/test_autotrader.py`. Delete `spikes/` (ask first).

**Consumes:** `read_cache`, `write_cache`, `Car`.
**Produces:**
- `search_url(car: Car, postcode: str, today: date) -> str`: year ±1, mileage ±10,000, write-offs excluded. Name mappings (e.g. `HILUX DIESEL` -> `Hilux`, `Petrol/Hybrid`, `Semi-Automatic` -> `Automatic`) in the YAML.
- `Advert(price: int, title: str, sponsored: bool)`; `parse_adverts(blocks: list[str]) -> list[Advert]`.
- `Price(ok: bool, low: int | None, median: int | None, high: int | None, matches: int, low_confidence: bool, error: str | None)`.
- `summarise(adverts: list[Advert], car: Car) -> Price`: drop sponsored and non-matching adverts; take the 5 closest (engine size, trim, year, mileage); 25th, 50th, 75th percentile of those; under 5 is low confidence.
- `class Blocked(RuntimeError)`; `PriceSession(cache_dir, postcode)` context manager with `.price(car: Car) -> Price`. Rejects cookies. After one `Blocked`, every later call returns not ok without loading a page.

- [ ] Tests on saved advert text: URL values for Kuga, Hilux and a hybrid; sponsored dropped; monthly finance figures ignored; trim fallback; percentiles; 4 matches low confidence; zero matches not ok; block stops later searches; 7-day cache.
- [ ] Run: FAIL. Implement. Run: PASS.
- [ ] Live check: 3 cars against a manual search by the owner.
- [ ] Live check: one van and one pickup. Record in `PLAN.md` whether AutoTrader shows their prices with or without VAT; if they cannot be searched, they show "price missing".

### Task 3 (step 10): Max bids and output
**Files:** Create `bidsmart/money.py`, `bidsmart/shortlist.py`, `bidsmart/output.py`, `config/money.yaml`, `tests/test_money.py`, `tests/test_shortlist.py`, `tests/test_output.py`. Modify `main.py`.

**Produces:**
- `Settings(transport: int = 200, preparation: int = 300, discount: float = 0.05, max_selling_price: int | None = 10000, postcode: str)`; profit and fee bands added to `config/money.yaml`.
- `Bid(selling: int, profit: int, buyer_fee: int, repairs: int, transport: int, preparation: int, max_bid: int | None)`; `max_bid(median: int, repairs: int, vat: str, settings: Settings, rules: dict) -> Bid`. Round down to whole pounds; None when zero or less. Unknown VAT marker raises `ValueError`.
- `Line(result: Result, repairs: int, price: Price | None, bid: Bid | None, note: str | None)`; `build_shortlist(ranked: list[Result], price: Callable[[Car], Price], settings, rules, size: int = 20, max_searches: int = 40) -> Shortlist(cars: list[Line], left_out: list[Line])`. Cars whose selling price is over `max_selling_price` are left out. The result is ordered with selling prices under `lower_section_below` first, and `write_excel` and the page show those two sections.
- `reprice(line: Line, typed_price: int, settings, rules) -> Line`.
- `write_excel(shortlist: Shortlist, unverified: list[Result], dropped: list[Result], path: Path) -> None`. Repair column headed "Repairs (by grade)"; a sheet states the VAT working is unconfirmed until the accountant signs off.

Test values (median 10,000, repairs 100, defaults): selling 9,500; profit 800; fee 400; Margin and Qualifying max bid 7,340; Commercial 6,116.

- [ ] Tests: the three VAT cases above; each profit and fee band edge (4,999 / 5,000 / 10,000 / 15,000 / 15,001 / 20,000); zero-or-less is None; unknown VAT; stops at 20 priced; stops at 40 searches; over the price limit skipped and next car priced; under-£5,000 section first; no repair amount means no search and a note; `reprice`; Excel sheets, headings and `=` text.
- [ ] Run: FAIL. Implement. Run: PASS.
- [ ] Live check: `main.py` end to end; owner checks one Margin and one Commercial bid by hand.

### Task 4 (step 11): Customer page
**Files:** Create `app.py`, `bidsmart/settings.py`, `tests/test_settings.py`, `tests/test_app.py`. Modify `bidsmart/graph.py`.

**Produces:** `load_settings(path) -> Saved | None` and `save_settings(path, saved)` with `Saved(settings, repairs)`; `bidsmart/run.py` holds the real run shared by the page and `main.py`; `run_pipeline(..., on_progress: Callable[[int, int], None] | None = None)`, called from the caller's thread (use graph streaming).

Page: upload; filters; money boxes (including the five repair amounts) and postcode; "Build shortlist" with progress; shortlist, unverified and dropped tables; type a price for a car; "Download shortlist". Run Playwright in its own thread and confirm it works under Streamlit on Windows.

- [ ] Tests: settings round trip and damaged file; progress counts; with Streamlit `AppTest`, empty postcode and wrong file each show a message.
- [ ] Run: FAIL. Implement. Run: PASS.
- [ ] Live check: upload to download in a browser, including typing in a price.

### Task 5 (step 12): Full run
- [ ] Fresh export of 100-200 cars with future sale dates.
- [ ] Record in `PLAN.md`: run time, searches used, whether AutoTrader blocked.
- [ ] Owner or customer sanity-checks the shortlist.

### Task 6 (step 13): Installer
Needs an answer first: is Smart App Control on for the customer's PC (Windows Security > App & browser control)?

- [ ] Choose with the owner: setup script on top of python.org's signed Python (free; test that Windows does not block the script), or a code-signed installer (certificate costs money).
- [ ] Build it, with a desktop shortcut and handover notes (key expiry dates, how to update).
- [ ] Check: installs and runs on a PC without Python, with Smart App Control on.
