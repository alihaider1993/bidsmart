# BCA Upload and Sonnet 5.5 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The one upload button takes Manheim and BCA files, every result says which auction it came from, and Claude work runs on Sonnet 5.5.

**Architecture:** A second reader turns a BCA file into the same `Car` that the Manheim reader produces, so filtering, checking, pricing and ranking stay shared. A `Car` carries its auction and BCA's notes; a few scoring rules treat a missing BCA field as unknown, not bad.

**Tech Stack:** Python 3.12, openpyxl, pytest, `anthropic` 2.19.0, plain HTML/JS. No new dependency.

**Spec:** `docs/superpowers/specs/2026-12-16-bca-upload-design.md`

## Global Constraints

- Manheim results change only as Task 3 (DVLA/DVSA wins) and the auction label describe.
- BCA's CAP, Glass and Buy Now prices are never read.
- Claude is never sent a reg, lot, location, postcode or BCA note text, and never sets a price or bid. BidSmart works without it.
- Tests use made-up rows and never call a real API. `data/` is never committed or packaged.
- Points, thresholds and note patterns live in `config/`.
- Model ID: `claude-sonnet-5-5`; `effort: low`; `max_tokens: 2000`.
- Old saved sessions and picks must still open; they are Manheim.
- After each task: `.venv\Scripts\python.exe -m pytest -q` passes, then commit and push.

## Review Focus

1. A sale date read across New Year (uploaded 30 December, sale `04/01`) is next year, not a passed sale. (Task 1)
2. A BCA mileage of `0` or blank means unknown, not a car below its MOT reading. (Task 1)
3. A serious note in another case (`NON RUNNER`) still drops the car. (Task 2)
4. The same reg in a Manheim and a BCA file is used once, labelled with the listing kept. (Task 5)
5. Sessions and picks saved before this change open and show Manheim. (Task 5)

---

### Task 1: Read a BCA file

**Files:**
- Create: `bidsmart/cells.py` (move `_text`, `_date`, `_number`, `_grade` from `loader.py` as `text`, `day`, `number`, `grade`), `bidsmart/bca.py`
- Modify: `bidsmart/loader.py`, `bidsmart/models.py`, `bidsmart/graph.py`, `bidsmart/web.py`, `main.py`
- Test: `tests/test_bca.py`, `tests/test_loader.py`

**Interfaces (produces):**
- `Car` gains `auction: str = "Manheim"`, `notes: tuple[str, ...] = ()`, `service_history: bool = False`; `odometer_warranted: bool | None`.
- `loader.load_export(path: Path, today: date | None = None) -> list[Car]` picks the reader from the headings.
- `loader.NotAnExport(ValueError)` replaces `NotAManheimExport`.
- `bca.is_bca(rows: list[tuple]) -> bool`: row 1 has `Registration Number` and `Declarations`.
- `bca.read(rows: list[tuple], today: date) -> list[Car]`: headings on row 1, cars from row 4, blank rows skipped.
- `bca.sale_day(text: str | None, today: date) -> date | None`.

- [ ] **Step 1: Write the failing tests** in `tests/test_bca.py`. Build the workbook in the test: sheet `Report`, the headings below, two price sub-heading rows, then one row.

Headings: `Start Date, Sale Location, Lot Number, Registration Number, Make, Model, Derivative, Engine Size, Body, Colour, Transmission, Fuel, Grade, Mileage, Registration Date, Service History Present, Number of Services, Last Service Date, MOT Expiry, Declarations, Additional Information, VAT Type`.

Base row: `16/12 00:00, Walsall, U123AB, DE67 XYZ, HONDA, JAZZ, I-VTEC 102 EX, 1.3, Hatchback, BLUE, CVT, Petrol, 1, 38,354, 19/01/2018, Service Book, 0, 01/01/0001, 14/09/2027, "", "", VAT Margin`.

```python
def test_reads_a_bca_car(tmp_path):
    (car,) = load_export(export(tmp_path), date(2026, 12, 14))
    assert (car.auction, car.reg, car.make, car.model) == ("BCA", "DE67XYZ", "HONDA", "JAZZ")
    assert (car.reg_date, car.event_date) == (date(2018, 1, 19), date(2026, 12, 16))
    assert (car.odometer_miles, car.grade, car.trans, car.vat) == (38354, 1, "Automatic", "Margin")
    assert (car.lot_no, car.location, car.colour, car.engine) == ("U123AB", "Walsall", "BLUE", "1.3")
    assert (car.services, car.service_history, car.last_service) == (0, True, None)
    assert (car.odometer_warranted, car.keepers, car.v5, car.vcar, car.vendor) == (None,) * 5

@pytest.mark.parametrize("text, gearbox", [("Manual Transmission", "Manual"), ("CVT/Manual Mode", "Automatic"),
                                          ("Auto Clutch", "Automatic"), ("Automatic", "Automatic")])
def test_gearbox(tmp_path, text, gearbox): ...   # car.trans == gearbox

@pytest.mark.parametrize("change, field", [({"Grade": "Unclassified"}, "grade"), ({"Grade": "Unknown"}, "grade"),
                                           ({"Mileage": "0"}, "odometer_miles"), ({"Mileage": ""}, "odometer_miles"),
                                           ({"Lot Number": "0"}, "lot_no")])
def test_unknown_values(tmp_path, change, field): ...   # getattr(car, field) is None

def test_notes_are_split_from_both_columns(tmp_path):
    (car,) = load_export(export(tmp_path, {"Declarations": "Change of Registration, Salvaged Vehicle",
                                           "Additional Information": "Interior Odour - Smoke"}), TODAY)
    assert car.notes == ("Change of Registration", "Salvaged Vehicle", "Interior Odour - Smoke")

@pytest.mark.parametrize("today, text, expected", [
    (date(2026, 12, 30), "04/01 00:00", date(2027, 1, 4)),
    (date(2027, 1, 2), "30/12 17:00", date(2026, 12, 30)),
    (date(2026, 12, 14), "16/12 00:00", date(2026, 12, 16))])
def test_sale_year_is_the_nearest(today, text, expected):
    assert sale_day(text, today) == expected

def test_neither_format_is_refused(tmp_path):
    ...  # NotAnExport, message starts "This does not look like a Manheim or BCA export."

def test_a_bca_file_missing_a_column_names_it(tmp_path):
    ...  # drop "Mileage": NotAnExport message contains "Mileage"
```

- [ ] **Step 2: Run** `pytest tests/test_bca.py -q`. Expected: FAIL (no `bidsmart.bca`).
- [ ] **Step 3: Implement** the interfaces. Column mapping is in the spec's "Reading the file". `service_history` is true when `Service History Present` is filled and not `No`. `VAT Type` drops the leading `VAT `. Rename the exception everywhere; `graph.run_pipeline` passes `today` to `load_export`. Manheim cars keep a `bool` warranty.
- [ ] **Step 4: Run** `pytest -q`. Expected: PASS.
- [ ] **Step 5: Commit** "Read BCA exports as well as Manheim's".

### Task 2: Drop serious notes, flag the rest

**Files:** Modify `bidsmart/scorer.py`, `config/scoring.yaml`; Test `tests/test_scorer.py`

**Interfaces:** consumes `Car.auction`, `notes`, `service_history`, `odometer_warranted`. Drop reason: `"BCA says: <reason>"`. Flag: `"BCA: <note>"`.

Add to `config/scoring.yaml`, matched in any case against all the notes joined with `", "`:

```yaml
serious_notes:
  - {pattern: 'salvaged', reason: salvaged vehicle}
  - {pattern: 'serious accident damage', reason: serious accident damage}
  - {pattern: 'non[- ]?runner|\bNR\b', reason: non-runner}
  - {pattern: 'only faults', reason: no guarantee, only faults}
  - {pattern: 'engine seized|needs new engine', reason: engine seized or needs a new one}
  - {pattern: 'no cat(alytic)? convert', reason: no catalytic converter}
```

- [ ] **Step 1: Write the failing tests** (use `make_car(auction="BCA", v5=None, vcar=None, ...)`):
  - each of `Salvaged Vehicle`, `Serious Accident Damage`, `NON RUNNER - Dash Lights up`, `No Guarantee Only Faults`, `Non Runner - Engine Seized`, `Fault - NO CAT CONVERTER` gives `status == "dropped"` and a reason starting `"BCA says: "`;
  - each of `DVSA Discrepancy`, `Mileage Incorrect - Vosa shows discrepancies`, `Miles - Unknown`, `Interior Odour - Smoke`, `NO V5 - buyer to apply` gives score 100 and the flag `"BCA: <note>"`;
  - a clean BCA car with `odometer_warranted=None, keepers=None` scores 100 with no flags (so no V5 flag);
  - `services=0, service_history=True` scores 100; `services=0, service_history=False` scores 90;
  - a Manheim car with `odometer_warranted=False` still scores 90.
- [ ] **Step 2: Run** `pytest tests/test_scorer.py -q`. Expected: the new tests FAIL.
- [ ] **Step 3: Implement.** The warranty penalty applies only when `odometer_warranted is False`; the V5 flag only when `auction == "Manheim"`; serious-note fragments are not repeated as flags.
- [ ] **Step 4: Run** `pytest -q`. Expected: PASS.
- [ ] **Step 5: Commit** "Drop BCA cars with serious notes and flag the rest".

### Task 3: DVLA and DVSA win

**Files:** Modify `bidsmart/dvsa.py`, `bidsmart/graph.py`; Test `tests/test_dvsa.py`, `tests/test_graph.py`

**Interfaces:** `mot_expiry(export_date, tests)` returns the latest `expires` from DVSA, or `export_date` when DVSA has none. A `Result.car` whose listed colour disagrees with DVLA carries DVLA's colour; the existing "Colour differs" flag keeps the listed one.

- [ ] **Step 1: Write the failing tests:** listing expiry 2027-09-29 with a DVSA expiry 2027-03-01 gives 2027-03-01; no DVSA expiry gives the listing's; listed `BLUE`, DVLA `GREY` gives `result.car.colour == "GREY"` and the flag `"Colour differs: listed BLUE, DVLA says GREY"`; a paint name containing DVLA's colour is left as listed. Update any existing test that expects the later of the two dates.
- [ ] **Step 2: Run** `pytest tests/test_dvsa.py tests/test_graph.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement.** Replace the colour in `graph.check` after `score_car`.
- [ ] **Step 4: Run** `pytest -q`. Expected: PASS.
- [ ] **Step 5: Commit** "Prefer DVLA and DVSA over the listing".

### Task 4: AutoTrader wording for BCA

**Files:** Modify `bidsmart/autotrader.py` (`_model`), `config/autotrader.yaml`; Test `tests/test_autotrader.py`

**Interfaces:** `config/autotrader.yaml` gains `model_patterns: {MERCEDES-BENZ: {'^A ?\d{3}( D)?$': A Class}}`, `make_names.MERCEDES-BENZ: Mercedes-Benz`, `fuel_names.Petrol/Electric: Petrol Hybrid`.

- [ ] **Step 1: Write the failing test:** `search_url` for `make="MERCEDES-BENZ"` with models `A150`, `A180 D`, `A200` has `model=A+Class` and `make=Mercedes-Benz`; `fuel="Petrol/Electric"` gives `fuel-type=Petrol+Hybrid`; `make="AUDI", model="A3"` stays `A3`.
- [ ] **Step 2: Run** `pytest tests/test_autotrader.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement.** Patterns apply only to their own make.
- [ ] **Step 4: Run** `pytest -q`. Expected: PASS.
- [ ] **Step 5: Commit** "Search AutoTrader with its names for BCA cars".

### Task 5: Show the auction

**Files:** Modify `bidsmart/cards.py`, `bidsmart/history.py`, `bidsmart/output.py`; Test `tests/test_cards.py`, `tests/test_history.py`, `tests/test_output.py`, `tests/test_graph.py`

**Interfaces (produces):** card key `"auction"`; session summary key `"auctions": list[str]`, sorted, from every car read (`["BCA", "Manheim"]` for a mixed upload, `["Manheim"]` when the saved file lacks it); Excel column `Auction` at the end of `CAR_HEADINGS` and in My Picks.

- [ ] **Step 1: Write the failing tests:** card of a BCA car has `auction == "BCA"`; a mixed session lists both; a session `.json` without the key lists `["Manheim"]`; a `Car` unpickled without `auction` reads `"Manheim"`; `write_picks` with a card lacking `auction` writes `Manheim`; the Shortlist and Dropped sheets have the `Auction` column filled; two files listing the same reg give one checked car with that listing's auction.
- [ ] **Step 2: Run** those four test files. Expected: FAIL.
- [ ] **Step 3: Implement.** Change the Notes sheet line "Manheim gave no grade" to "the auction gave no grade".
- [ ] **Step 4: Run** `pytest -q`. Expected: PASS.
- [ ] **Step 5: Commit** "Show which auction each car and upload came from".

### Task 6: Screen wording, documents and package

**Files:** Modify `bidsmart/web_static/index.html`, `app.js`, `style.css` if needed, `INSTALL.md`, `README.md`, `PLAN.md`, `CLAUDE.md`; Test `tests/test_web.py`

- [ ] **Step 1: Write the failing test** in `tests/test_web.py`: uploading a made-up BCA file gives a session whose `/api/state` has `auctions == ["BCA"]` and cards with `auction == "BCA"`.
- [ ] **Step 2: Run** `pytest tests/test_web.py -q`, then make it pass.
- [ ] **Step 3: Change the screen.** Button **Upload auction files**. Empty state, history text and sale-time hint say "Manheim or BCA" / "the auction's file". A chip reading `Manheim`, `BCA` or `Manheim and BCA` on each upload row and in the results heading; a chip on each car card and pick row (`c.auction || "Manheim"`).
- [ ] **Step 4: Update the documents:** both formats, the drop and flag rules, and remove "BCA exports are not supported" and the BCA non-goal.
- [ ] **Step 5: Look at it.** Run `.venv\Scripts\python.exe app.py`, upload a made-up BCA file, and take screenshots at 375px and 1440px. Expected: labels visible, no horizontal scroll.
- [ ] **Step 6: Run** `pytest -q`, then commit "Upload Manheim or BCA files from one button".

### Task 7: Claude Sonnet 5.5

**Files:** Modify `config/claude.yaml`, `bidsmart/claude.py`, `CLAUDE.md`, `PLAN.md`, `README.md`; Test `tests/test_claude.py`, `tests/test_risk.py`, `tests/test_advert_check.py`

**Interfaces:** `Claude.ask` is unchanged for callers. It calls `client.beta.messages.parse(..., betas=["server-side-fallback-2026-07-01"], fallbacks="default")`.

- [ ] **Step 1: Change the tests:** `CONFIG` and the request assertion use `claude-sonnet-5-5`; `FakeClient` answers on `beta.messages`; assert `sent["betas"]` and `sent["fallbacks"]` as above and that `temperature` and `thinking` are absent; add to the risk and advert tests a car with `notes=("NOTE-XYZ",)` and assert no request contains `NOTE-XYZ`.
- [ ] **Step 2: Run** `pytest tests/test_claude.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement** and set `model: claude-sonnet-5-5`. Leave the advert check's setting as it is (compare).
- [ ] **Step 4: Run** `pytest -q`. Expected: PASS.
- [ ] **Step 5: Commit** "Use Claude Sonnet 5.5 for notes and advert checks".

### Task 8: Check on the real files

No code unless a check fails.

- [ ] **Step 1:** Load both `data\BCA (n).xlsx` files. Expected: 52 and 82 cars, of which 5 and 6 match a serious note. Load the three Manheim exports. Expected: the same car counts as before.
- [ ] **Step 2: Ask the owner** before the live run: it calls DVLA, DVSA and AutoTrader, and Claude costs money (about $1.20 on the earlier trial's scale).
- [ ] **Step 3:** Upload one Jazz, one A-Class and one Manheim file together. Expected: AutoTrader prices for both BCA models or "price missing"; `A Class` searches show A-Class adverts; Claude's answers are not cut off.
- [ ] **Step 4:** Run `python make_package.py`. Expected: the zip holds `bidsmart/bca.py` and `cells.py`, and no `.env`, credentials or `data/` files.
- [ ] **Step 5:** Commit and push any fixes, and record the trial in `PLAN.md`.
