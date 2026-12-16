# BCA files through the same upload button

Status: approved 2026-12-16, plus "Showing the auction" added the same day. More changes may join before the build. Nothing built.

## Intent
ZAK Motors buys at BCA as well as Manheim. The one upload button takes either file and gives the same shortlist and max bids. This replaces the "BCA exports (dropped for now)" non-goal in `PLAN.md`.

## Goals
- Upload up to 4 Manheim files, or up to 4 BCA files, as one session. The two cannot be mixed (owner, 2026-12-16). The format is recognised from the headings; the user is never asked.
- A car with a serious problem in BCA's notes is dropped, with the reason shown.
- Minor notes are shown as flags on the car.
- Manheim results change only by the DVLA/DVSA rule and the auction label below.

## Non-goals
- Using BCA's CAP or Glass prices, or its Buy Now price.
- Auctions other than Manheim and BCA.
- Hosting.

## Anti-goals
- A damaged or non-running car priced as a sound one.
- A car losing points only because BCA does not give a field.
- Inventing a value BCA did not give.

## Approaches
| Option | Trade-off |
|---|---|
| **A second reader that produces the same `Car` (chosen)** | Everything after loading stays shared. A few rules need to know a field can be unknown. |
| Convert the BCA file into Manheim's layout first | No change to the loader, but missing fields would have to be made up. |
| Column mapping in a config file | Handles more auctions, but only two exist, and dates and notes need code anyway. |

## Reading the file
Sheet `Report`: headings on row 1, price sub-headings on rows 2-3, cars from row 4.

| BidSmart field | BCA column |
|---|---|
| reg, reg date | Registration Number, Registration Date |
| make, model, derivative | Make, Model, Derivative |
| engine, body, colour, fuel | Engine Size, Body, Colour, Fuel |
| gearbox | Transmission: "Manual Transmission" is Manual; CVT, CVT/Manual Mode, Auto Clutch and Automatic are Automatic |
| miles | Mileage, taken as miles |
| grade | Grade; "Unclassified" and "Unknown" are no grade |
| MOT expiry, services | MOT Expiry, Number of Services |
| lot, place | Lot Number, Sale Location |
| sale date | Start Date (no year: the year of the upload; a January sale uploaded in December is next year's) |
| VAT | "VAT Margin" is Margin; "VAT Qualifying" is Qualifying |

Unknown in BCA, so left unknown: keepers, vendor, odometer warranty, V5 status, write-off category.

- No points are lost for an unknown warranty or keeper count.
- V5 is flagged only when a note says there is no V5 or only a copy or front page.
- A car with service history but a count of 0 does not get the "no service history" penalty (3 of 134 in the sample files).
- A `01/01/0001` service date is blank.

## Notes: drop or flag
Both `Declarations` and `Additional Information` are read. The drop patterns live in `config/scoring.yaml`.

**Drop:** salvaged vehicle; serious accident damage; non-runner or will not start; "no guarantee only faults"; engine seized or needs new engine; no catalytic converter.

**Flag:** every other note, in BCA's own words. Examples: DVSA discrepancy, mileage unknown or incorrect (the DVLA/DVSA checks decide whether the car is dropped), key condition, odour, no V5, modified, imported, change of registration, ICE fault, AdBlue leak.

In the sample files this drops 5 of 52 Jazz and 6 of 82 A-Class, before the DVLA/DVSA checks.

Calls of mine to check:
- No points are lost for an unknown warranty, including on a car whose note says the mileage is unknown or incorrect. It is flagged only.
- A note the rules have never seen is flagged, not dropped. A new kind of serious wording would therefore need adding to the list.

## AutoTrader wording
In `config/autotrader.yaml`: `A150`/`A180 D`/`A200` and similar search as "A Class"; "Petrol/Electric" searches as Petrol Hybrid; make names are matched to AutoTrader's. These need one live search each to confirm.

## Screen and documents
- Button: **Upload auction files**.
- Empty state, upload history text, sale-time hint and error message name both auctions. The error reads: "This does not look like a Manheim or BCA export."
- "V5 is not held by Manheim" stays for Manheim cars only.
- `INSTALL.md`, `README.md`, `PLAN.md` updated; install zip rebuilt.

## Same checks, and DVLA/DVSA are accurate
BCA cars follow the same procedure as Manheim cars: every car is cross-checked with DVLA and DVSA, and what they say is treated as accurate. Where a listing disagrees with them, DVLA/DVSA wins. BCA's own "DVSA Mileage" column is not used.

## Showing the auction
The result of an upload says which auction it came from.

- Each upload in the history list, and the heading of its results, is marked **Manheim** or **BCA**.
- Each car is marked Manheim or BCA. This also applies in My Picks.
- The downloaded Excel has an Auction column.
- Uploads saved before this change are Manheim.

## Also in this batch: Claude Sonnet 5.5 instead of Haiku
The risk notes and the advert version check use `claude-sonnet-5-5`. Claude still never sets a price or bid.

- `config/claude.yaml`: change the model. Keep `effort: low` (Sonnet's default is higher). Confirm `max_tokens: 2000`, which includes thinking, does not cut answers off.
- `bidsmart/claude.py` already sends no `temperature` or `thinking`, which suits Sonnet 5.5. Add the server-side refusal fallback (`fallbacks="default"`, beta `server-side-fallback-2026-07-01`).
- Price per million tokens goes from $0.10 in / $0.50 out to $2 in / $10 out, about 20 times more.
- The advert check stays on compare until Sonnet's results are reviewed, because the earlier trial was on Haiku. Ask the owner before any paid trial.
- Update the tests, `CLAUDE.md` and `PLAN.md`.

## Constraints
- No new dependency.
- Lot, location, reg and BCA's note text are not sent to Claude.
- Test files are made-up rows; the real BCA files stay in `data/`, which git ignores.

## Done when
- Each step has its test and the full suite passes.
- Both sample files upload, alone and together; with a Manheim file they are refused.
- A live run shows AutoTrader prices for both Jazz and A-Class, or says "price missing".

## Left to the builder
How `Car` marks unknown fields and which auction a car came from; how the loader is split into files.
