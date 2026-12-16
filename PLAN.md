# BidSmart design and build plan

Updated 2026-12-09. Lines marked **(builder's call)** were not discussed with the owner and can be changed.

## Where we are (2026-12-10)
- Steps 1-12 done. 2026-12-10: the Streamlit page was replaced by ZAK Motors' own screen, with My Picks, Google Calendar reminders, Settings and phone access (`docs/superpowers/plans/2026-12-10-new-screen-picks-calendar.md`). 438 tests pass.
- Next: the owner makes the Google connection (`credentials.json`) and the calendar is tested against a real account; a live run from the new screen; then install on the owner's PC and ZAK Motors' PC (`python make_package.py` makes `output\BidSmart-install.zip`).
- Start the page: `.venv\Scripts\python.exe app.py`.
- 2026-12-10: the owner removed repair costs from the tool altogether.
- 2026-12-10: Claude Haiku added for MOT risk notes and the advert version check (`docs/superpowers/plans/2026-12-10-claude-risk-notes-and-advert-check.md`). Trial on real cars 2026-12-11 (compare mode): 40 notes and 91 advert checks cost about $0.06; the checks added about 6 minutes. Of 10 notes checked by hand, none invented a fault but 4 miscounted or misdescribed how often. The check would change 17 of 40 bids, 11 of them resting on only 1 or 2 adverts, so it stays on compare. Then (same day) the code was made to count visits and repeat faults for Claude, and the check may only set a price with 3 or more adverts left: the notes were rerun (about 1p), the 10 had no miscounts but 3 loose wordings, and the check now changes 6 of 40 bids. DVSA's public pages say nothing on passing MOT history to a processor: ask DVSA before handover.
- 2026-12-10: non-fault MOT notes are now ignored (`ignore_advisories` in `config/scoring.yaml`). Owner confirmed on GOV.UK that LL72FZB's drop is correct.
- 2026-12-13: the main screen is now **Uploaded files**: every upload is a session (`output/sessions/`, 90 days, `bidsmart/history.py`) listed newest first with its cars read, cars shortlisted, sale range and price age; there is no "Today's cars". Up to 4 files can be uploaded together as one session. Passed sales stay visible but are greyed and cannot be picked. The single saved run of earlier versions (`output/latest.pkl`) is imported once as a session.
- Run the checks: `.venv\Scripts\python.exe main.py "data\<export>.xlsx"` (add `--no-prices` to skip AutoTrader); tests: `.venv\Scripts\python.exe -m pytest -q`.

- 2026-12-16: the owner switched Claude from Haiku 5.5 to Sonnet 5.5 (about 20 times the price per token). The trial above was on Haiku, so the advert check stays on compare until Sonnet's results are reviewed.

- 2026-12-16: BCA exports added, in the same upload button. Live test (both BCA samples, 134 cars, plus 20 Manheim): 79 on the shortlist, AutoTrader not blocked, Mercedes searches matched A-Class adverts, about 17 minutes. Sonnet 5.5 (79 notes, 98 advert checks) cost about $0.91 at list price with no cut-off answers; its check would change 20 of 59 bids (10 lower), against 6 of 40 on Haiku, so it stays on compare until reviewed. The notes have not been checked by hand.

- 2026-12-16 (owner): an upload is all Manheim or all BCA; a mix is refused. The live test above mixed them before this rule.

## Purpose
A paying customer, ZAK Motors (ZAK MOTORS LTD, used car dealer, Windsor, SL4 4QF), a VAT-registered car buyer, takes a Manheim UK search export (up to 1,000 cars) and needs to know which are worth bidding on (up to 100) and the most to bid on each. They run the tool themselves.

**Goals:** a trustworthy shortlist; a max bid the customer can check line by line; usable without a developer.

**Non-goals:** placing bids; CAP pricing; hosting or user accounts; other auctions.

**Failure, even if it runs:** a bad or unchecked car presented as sound; a max bid that loses money; a missing value silently treated as good.

## Approaches
| Option | Trade-off |
|---|---|
| **Local web page (chosen)** | Easy to use and see progress; needs installing on the customer's PC. Streamlit at first, replaced by our own page on 2026-12-10 |
| Double-click script producing Excel | Quicker to build; poor visibility of progress and errors |
| Hosted website | Any device; hosting, logins, and AutoTrader more likely to block a server |

## Constraints
- Python 3.12, LangGraph, Playwright, pytest. The page uses Python's own web server.
- AutoTrader is the only price source and is scraped. Search 1-2 at a time, a few seconds apart. On a block or CAPTCHA, stop and mark "price missing". Never work around a block.
- DVLA and DVSA keys are available. The owner's API keys are used and sit in `.env` on the customer's PC.

## Flow
1. Customer uploads the export and sets filters and money values.
2. A registration is unique: if an export lists one twice, only one row is used (the soonest sale still to come, else one with no date, else the latest that passed) and the other is set aside as filtered (owner, 2026-12-13). Then filter by age, mileage and make. Hide sales dated before today; mark today's "check sale time". Keep cars with no event date **(builder's call)**.
3. DVLA and DVSA lookup per reg (about 10 in parallel, retry with delay on rate limits, cache 7 days). DVLA allows only 2 requests a second on a new key, so its calls are paced: about 8 minutes for 1,000 uncached cars.
4. Drop red flags, score the rest out of 100, set aside unverified cars.
5. Rank the scored cars, older and newer taking turns.
6. AutoTrader search in rank order.
7. Calculate max bids, apply the max bid limit, show up to 100 cars plus the other lists. Download as Excel **(builder's call)**, with a "Keepers" column (Manheim's "Number of Keepers") after Miles, and with an "MOT fails" column on every car list: each fail in a few words, one line per year (`config/mot_wording.yaml`). Before it, an "MOT expiry" column shows DVSA's date, or the export's if DVSA has none; scoring uses the same. Next to it, an "MOT advisories" column does the same for advisories and minor faults, without non-fault notes. Passes and fails fixed at the test are left out.

The 100 places go first to cars selling under £5,000, then to the rest in rank order (owner's rule, 2026-12-10). Graded cars are priced in rank order until 100 such cheaper cars are found, up to 150 graded searches in a run **(builder's call)**. Owner, 2026-12-13: raised from 500 rows, 40 cars and 60 searches; the search limit is the builder's call and raises the AutoTrader load.

## My Picks and reminders (2026-12-10)
- Picks are saved in `output/picks.json` and survive restarts and new uploads; a newer export updates a picked car's sale date and max bid. If it drops the car or leaves nothing to bid, the pick and its calendar entry say "Do not bid"; if the car could not be priced again, they keep the old bid and say "not rechecked". A picks file that cannot be read is set aside, never written over. Calendar entries list the car's warnings.
- Each pick with a sale date has a Google Calendar entry showing the reg and the price to stop at, with reminders at 6pm the day before and 8am on the day (email too, if ticked). Removing the pick deletes the entry. Manheim gives no sale time, so the customer types it.
- Without Google connected, picks still work and are sent once connected.
- Phone: on the office Wi-Fi only, behind a passcode (6 characters or more, 5 tries). Off until a passcode is set. Phones cannot upload or change settings. The connection is not encrypted, so it is for the office network only.

## Excel export
- Row 1 is a notice; headers are rows 2-3 ("Number Of" over "Keys").
- Columns used: Lot No, Location, Event date, Manufacturer, Model, Derivative, Reg Date, Reg No., Body, Odometer, Odometer unit, Odometer warranted, Fuel, Trans, Colour (Trim), VAT, V5, VCar, Vehicle Grade, MOT Expiry, Number of Keepers, Services, Date of last Service (odometer), Vendor.
- CAP columns are empty in both samples and are ignored.
- Blanks are normal and load as None.
- Odometer in Km is converted to miles. Hours counts as no odometer **(builder's call)**.

## BCA exports (owner, 2026-12-16)
See `docs/superpowers/specs/2026-12-16-bca-upload-design.md`. Sheet `Report`: headings on row 1, cars from row 4. CAP, Glass and Buy Now prices are not read. Serious notes drop a car (`serious_notes` in `config/scoring.yaml`); other notes, including DVSA discrepancy and mileage unknown or incorrect, are flagged. A note with new serious wording is only flagged until added to the list. Unknown in BCA, and costing no points: keepers, odometer warranty, V5, write-off category.

## Rules
Points and thresholds live in `config/scoring.yaml`.

**Dropped (with a reason):**
- Any write-off marker in `VCar` (Cat S or Cat N)
- DVLA export marker set
- DVLA or DVSA has no record of the registration
- MOT mileage went down by more than 1,000 miles **(builder's call: margin)**
- Manheim odometer below latest MOT reading by more than 1,000 miles **(builder's call: margin)**

Convert units before comparing mileages, and show the readings behind any drop.

**Flagged (shown, no drop):** DVLA colour differs from listing (DVLA's is shown); V5 not held by Manheim.

DVLA and DVSA findings are treated as accurate and win over either listing (owner, 2026-12-16).

**Not graded (owner's change, 2026-12-10):** no Manheim grade but otherwise checked. Scored with the grade 4 points **(builder's call)** and ranked with the graded cars, so they can take shortlist places, marked "Not graded". Every one is searched, a second time if no price comes back. Those without a place are all listed on their own sheet; unpriced ones have no selling price or max bid.

**No odometer in the listing (graded or not):** when DVLA and DVSA both answer and the MOT history has a mileage, the last MOT reading is used and noted (owner's rule, 2026-12-10); such a car is not unverified.

**Unverified (separate list, never ranked with checked cars):** no odometer and no MOT mileage to use, or a DVLA/DVSA lookup that failed (busy or unreachable). A car DVLA or DVSA has no record of is dropped instead (owner's rule, 2026-12-10). A car under 3 years old with no MOT history is not a failed lookup.

**Points off (start at 100):** grade 4 -15, grade 5 -25; 2+ MOT fails in 3 years -15 (fails fixed at the test station do not count); same advisory 2+ years -10 each (max -20); MOT history gap -10 (over 18 months between tests or since the last one, allowing for the 2020 Covid extension, **builder's call**); odometer not warranted -10; no service history -10; over 15,000 miles a year -10; each keeper over 3 -5; MOT due within 30 days -5.

Cars under 3 years old (from Reg Date) are MOT exempt: no points off for missing MOT history.

## Filters
Customer sets: minimum age/maximum age, maximum mileage, makes to include or exclude, and the highest and lowest max bid.

Defaults for this customer, who mostly buys cars worth under £5,000 and some under £10,000 (all editable):
- Skip cars under 6 years old **(builder's call: age)**.
- Leave out cars whose max bid is under £1,000 (added 2026-12-10).
- Leave out cars whose max bid is over £20,000 (changed 2026-12-10 from a £10,000 selling price limit).
- Price 10-years-and-older and 6-10-year cars in turn, older first.
- Show the shortlist in two sections, under £5,000 first.

## AutoTrader price
- Comparable cars: same make, model, fuel and gearbox, year ±1, mileage ±10,000 **(builder's call)**.
- Show a selling range: 25th percentile, median, 75th percentile of asking prices **(builder's call)**.
- Fewer than 5 matches: "low confidence".
- No result: the customer can type a price and the max bid is recalculated.
- AutoTrader sometimes drops the model from a search and shows an empty page. That is reported as a failed search and not cached.
- AutoTrader mixes paid and "You may also like" adverts of other models into results. Every advert is checked for make, model, year and mileage before it counts.
- The price comes from the 5 closest adverts: same engine size, then closest trim, year and mileage. Fewer than 5 is "low confidence".
- Vans and pickups use the van search. Prices shown "+VAT" have 20% added so all selling prices include VAT.

### Test result (step 2, 2026-12-09)
- Three searches in a visible Playwright browser returned prices with no block or CAPTCHA. This does not show how 30 searches in a run will be treated, or a headless browser.
- 24-26 adverts read per search, out of 189-390 results (first page only). Medians: Kuga £8,997, Corsa £7,840, Qashqai £9,650.
- For step 9: reject cookies; skip adverts marked "Ad"; the search does not match trim or engine size; first-page results depend on sort order and postcode.

## Money
**Selling price** = median asking price minus the asking-price discount.

**Costs** = buyer fee + transport + preparation. No repair cost.

| Item | Value |
|---|---|
| Profit target | By selling price: under £5,000 £500; £5,000-9,999 £800; £10,000-19,999 £1,200; £20,000+ £2,000 |
| Buyer fee | By selling price: under £5,000 £300; £5,000-15,000 £400; over £15,000 £500 **(builder's call: bands; owner, 2026-12-13: approximate and fine for this project)**. Own line in output |
| Transport | £200 flat per car |
| Preparation | £300 per car |
| Asking-price discount | 5% |

All values are editable on the page and saved between runs. The AutoTrader search postcode defaults to SL4 4QF (ZAK Motors).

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
| 8 | Ranking | Ranked list from a real export looks sensible |
| 9 | AutoTrader agent | 3 cars match a manual search; stops cleanly if blocked |
| 10 | Max bids and output | Hand calculation matches for one Margin and one Commercial car |
| 11 | Customer's page | Upload to download works, including typing in a missing price |
| 12 | Full run | Real 100-200 car export: time it, cost it, sanity-check the shortlist |
| 13 | One-click installer | Installs and runs on a PC without Python |

## Layout
bidsmart/ (loader.py, dvla.py, dvsa.py, scorer.py, ranking.py, autotrader.py, money.py, output.py, graph.py, cards.py, picks.py, gcal.py, latest.py, history.py, web.py, web_static/), app.py, config/, tests/, data/, cache/, output/

## Before handover
- DVSA revokes an API key unused for 90 days, and the client secret expires every 2 years. The handover notes must say so.
- Test the installer on a PC with Windows Smart App Control on. It blocks some unsigned Python files (it blocked pandas 3.1.2 during setup).
- Accountant confirms the VAT formulas. Owner, 2026-12-13: Manheim invoices show 0 VAT, which I read as no VAT on top of the hammer price for Qualifying cars, so treating them like Margin is right. Not yet confirmed for Commercial cars, where the formula adds VAT to the hammer price.
- DVSA confirmed (owner, 2026-12-13) that sending MOT history, without the registration, to Anthropic is OK.
- Google connection made, and checked that the sign-in still works after more than 7 days.
- Check that the DVLA and DVSA terms allow the owner's keys to be used on the customer's PC.
