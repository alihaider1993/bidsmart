# BidSmart design and build plan

Updated 2026-12-09. Lines marked **(builder's call)** were not discussed with the owner and can be changed.

## Where we are (end of 2026-12-09)
- Steps 1-7 done and pushed; 102 tests pass. First 100 cars of the 500-car export: 92 scored, 7 dropped, 1 filtered.
- Next: write the task plan for steps 8-13, then build step 8 (reviewer).
- Waiting on the owner: should non-fault MOT notes (for example "child seat fitted") be ignored in repeated advisories? Recommended: yes.
- Waiting on the owner: check LL72FZB on GOV.UK (listed 18,326 miles, MOT reading 74,274 on 18/09/2026).
- Run the checks: `.venv\Scripts\python.exe main.py "data\<export>.xlsx" --limit 100`; tests: `.venv\Scripts\python.exe -m pytest -q`.

## Purpose
A paying customer, a VAT-registered car buyer, takes a Manheim UK search export (up to 500 cars) and needs to know which 10-20 are worth bidding on and the most to bid on each. They run the tool themselves.

**Goals:** a trustworthy shortlist; a max bid the customer can check line by line; usable without a developer.

**Non-goals:** placing bids; CAP pricing; hosting or user accounts.

**Failure, even if it runs:** a bad or unchecked car presented as sound; a max bid that loses money; a missing value silently treated as good.

## Approaches
| Option | Trade-off |
|---|---|
| **Local Streamlit page (chosen)** | Easy to use and see progress; needs installing on the customer's PC |
| Double-click script producing Excel | Quicker to build; poor visibility of progress and errors |
| Hosted website | Any device; hosting, logins, and AutoTrader more likely to block a server |

## Constraints
- Python 3.12, LangGraph, Claude Sonnet 5.5 (reviewer only), Playwright, Streamlit, pytest.
- AutoTrader is the only price source and is scraped. Search 1-2 at a time, a few seconds apart. On a block or CAPTCHA, stop and mark "price missing". Never work around a block.
- DVLA and DVSA keys are available. The owner's API keys are used and sit in `.env` on the customer's PC. Use a separate Anthropic key with a spend limit, so it can be revoked on its own **(builder's call)**.

## Flow
1. Customer uploads the export and sets filters and money values.
2. Filter by age, mileage and make. Hide sales dated before today; mark today's "check sale time". Keep cars with no event date **(builder's call)**.
3. DVLA and DVSA lookup per reg (about 10 in parallel, retry with delay on rate limits, cache 7 days). DVLA allows only 2 requests a second on a new key, so its calls are paced: about 4 minutes for 500 uncached cars.
4. Drop red flags, score the rest out of 100, set aside unverified cars.
5. Reviewer reads MOT advisories and grade, estimates repairs, ranks about 30 candidates.
6. AutoTrader search for the candidates.
7. Apply budget, calculate max bids, show 10-20 cars plus the unverified list. Download as Excel **(builder's call)**.

If the budget or missing prices leave fewer than 20, price the next-ranked cars, up to 40 searches in a run **(builder's call)**.

## Excel export
- Row 1 is a notice; headers are rows 2-3 ("Number Of" over "Keys").
- Columns used: Lot No, Location, Event date, Manufacturer, Model, Derivative, Reg Date, Reg No., Body, Odometer, Odometer unit, Odometer warranted, Fuel, Trans, Colour (Trim), VAT, V5, VCar, Vehicle Grade, MOT Expiry, Number of Keepers, Services, Date of last Service (odometer), Vendor.
- CAP columns are empty in both samples and are ignored.
- Blanks are normal and load as None.
- Odometer in Km is converted to miles. Hours counts as no odometer **(builder's call)**.

## Rules
Points and thresholds live in `config/scoring.yaml`.

**Dropped (with a reason):**
- Any write-off marker in `VCar` (Cat S or Cat N)
- DVLA export marker set
- MOT mileage went down by more than 1,000 miles **(builder's call: margin)**
- Manheim odometer below latest MOT reading by more than 1,000 miles **(builder's call: margin)**

Convert units before comparing mileages, and show the readings behind any drop.

**Flagged (shown, no drop):** DVLA colour differs from listing; V5 not held by Manheim.

**Unverified (separate list, never ranked with checked cars):** no grade, no odometer, or a DVLA/DVSA lookup that failed. A car under 3 years old with no MOT history is not a failed lookup.

**Points off (start at 100):** grade 4 -15, grade 5 -25; 2+ MOT fails in 3 years -15 (fails fixed at the test station do not count); same advisory 2+ years -10 each (max -20); MOT history gap -10 (over 18 months between tests or since the last one, allowing for the 2020 Covid extension, **builder's call**); odometer not warranted -10; no service history -10; over 15,000 miles a year -10; each keeper over 3 -5; MOT due within 30 days -5.

Cars under 3 years old (from Reg Date) are MOT exempt: no points off for missing MOT history.

## Filters
Customer sets: minimum age/maximum age, maximum mileage, makes to include or exclude, budget per car. Budget excludes cars whose max bid is above it **(builder's call)**.

## AutoTrader price
- Comparable cars: same make, model, fuel and gearbox, year ±1, mileage ±10,000 **(builder's call)**.
- Show a selling range: 25th percentile, median, 75th percentile of asking prices **(builder's call)**.
- Fewer than 5 matches: "low confidence".
- No result: the customer can type a price and the max bid is recalculated.

### Test result (step 2, 2026-12-09)
- Three searches in a visible Playwright browser returned prices with no block or CAPTCHA. This does not show how 30 searches in a run will be treated, or a headless browser.
- 24-26 adverts read per search, out of 189-390 results (first page only). Medians: Kuga £8,997, Corsa £7,840, Qashqai £9,650.
- For step 9: reject cookies; skip adverts marked "Ad"; the search does not match trim or engine size; first-page results depend on sort order and postcode.

## Money
**Selling price** = median asking price minus the asking-price discount.

**Costs** = repairs + buyer fee + transport + preparation.

| Item | Value |
|---|---|
| Profit target | By selling price: under £5,000 £500; £5,000-9,999 £800; £10,000-19,999 £1,200; £20,000+ £2,000 |
| Buyer fee | By selling price: under £5,000 £300; £5,000-15,000 £400; over £15,000 £500 **(builder's call: bands)**. Own line in output |
| Transport | £200 flat per car |
| Preparation | £300 per car |
| Asking-price discount | 5% |
| Repairs | Reviewer's estimate, labelled "rough guess" |

All values are editable on the page and saved between runs.

**Max bid** for a VAT-registered buyer **(builder's call: the customer's accountant must confirm before handover)**:

| VAT marker | Max bid |
|---|---|
| Margin or Qualifying | selling price - 1.2 × (profit + costs) |
| Commercial (VAT added to hammer price) | selling price / 1.2 - profit - costs |

## Build steps and checks
Build one at a time; do not start the next until the check passes.

| # | Build | Check |
|---|---|---|
| 1 | Project setup: git, folders, .env, requirements.txt, .gitignore | pip install works; .env not in git status |
| 2 | Throwaway AutoTrader test | 3 real searches: either prices come back, or we know it blocks and revisit the design |
| 3 | Excel loader | Row counts 500 and 207; headers merged; blanks are None |
| 4 | DVLA client | One known reg matches GOV.UK vehicle check |
| 5 | DVSA client | Same reg matches GOV.UK "Check MOT history" |
| 6 | Filters and scorer | Fake cars: mileage drop and write-off are dropped; colour mismatch flagged; missing grade unverified; under-3 with no MOT not penalised |
| 7 | LangGraph graph, no AI | 10 then 100 cars: every car filtered, dropped, unverified or scored, none missing |
| 8 | Reviewer | 5 cars: reasons and repair estimates make sense; check cost in Console |
| 9 | AutoTrader agent | 3 cars match a manual search; stops cleanly if blocked |
| 10 | Max bids and output | Hand calculation matches for one Margin and one Commercial car |
| 11 | Streamlit page | Upload to download works, including typing in a missing price |
| 12 | Full run | Real 100-200 car export: time it, cost it, sanity-check the shortlist |
| 13 | One-click installer | Installs and runs on a PC without Python |

## Layout
bidsmart/ (loader.py, dvla.py, dvsa.py, scorer.py, reviewer.py, autotrader.py, money.py, output.py, graph.py), app.py, config/, tests/, data/, cache/, output/

## Before handover
- DVSA revokes an API key unused for 90 days, and the client secret expires every 2 years. The handover notes must say so.
- Test the installer on a PC with Windows Smart App Control on. It blocks some unsigned Python files (it blocked pandas 3.1.2 during setup).
- Accountant confirms the VAT formulas.
- Check whether AutoTrader van prices include VAT (during step 9).
- Check that the DVLA and DVSA terms allow the owner's keys to be used on the customer's PC.
