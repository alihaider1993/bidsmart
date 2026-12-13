# BidSmart

Tells a used car dealer which cars in a Manheim UK auction export are worth bidding on, and the most to bid on each.

Built for ZAK Motors (Windsor). It runs on the dealer's own Windows PC, with the page open in a web browser.

**Input:** a Manheim search-results `.xlsx` (up to 1,000 cars).
**Output:** up to 100 cars, each with a maximum bid based on AutoTrader asking prices.

![BidSmart's uploaded files screen: every Manheim file uploaded, newest first, with how many cars it shortlisted](docs/images/uploaded-files.png)

![One uploaded file opened: the cars it shortlisted, each with a maximum bid and a Claude risk note](docs/images/shortlist.png)

*The uploaded files screen, and one file opened. The files, cars, registrations and prices are made up.*

## The problem

Thousands of cars are listed on auction websites every week, and a dealer can only bid on a few. Reviewing each car by hand, including cross-checking its MOT history, was slow and repetitive, and most of that time went on cars that were never worth bidding on.

## How the dealer finds cars today

Both British Car Auctions (BCA) and Manheim let a buyer filter the cars on offer by make and model, then download the results as an Excel sheet. The dealer uses that to search for **hot-selling cars with the most potential for profit**: cars that resell quickly and leave room between the price paid and the price they sell for.

BidSmart starts from that Excel sheet. Today it reads Manheim's; BCA's format is not supported yet.

## What the client asked for

Take the downloaded sheet and cut the time spent reviewing each car, using workflows and AI to shortlist the cars worth bidding on and reselling at a profit. BidSmart does this in two layers:

- **Workflow (fixed rules):** checks every car, scores and ranks them, prices the best from AutoTrader, and works out a maximum bid. These steps decide the shortlist and the bids, so every figure can be checked.
- **AI (Claude Haiku):** reads each shortlisted car's MOT history and writes a short note on what to inspect, and checks that the AutoTrader adverts behind a price are the same version of the car.

## What it does

- Checks every car against the DVLA and the DVSA MOT history, and drops the red flags (write-offs, export markers, mileage that goes backwards).
- Keeps every upload as its own session, so the screen is a history of the files uploaded, each with the cars it shortlisted. A file's sessions are kept for 90 days. You can choose up to four Manheim files at once: they are checked together as one upload, and a registration listed twice is used once.
- Scores and ranks the rest, then prices the best ones from comparable AutoTrader adverts.
- Works out a max bid you can check line by line. Cars selling under £5,000 come first.
- **Claude (AI), optional:** writes what to inspect on each shortlisted car from its MOT history, and checks that the AutoTrader adverts behind a price are the same version of the car.
- **My Picks:** the cars you will bid on, grouped by sale day, with a total and an Excel download.
- **Google Calendar:** each pick with a sale date gets an entry showing the price to stop at, with reminders. Removing the pick deletes it.
- **Settings:** costs, postcode, filters and bid limits.
- **Phone access** on the office Wi-Fi, behind a passcode.

Max bids come from fixed rules in `config/`. Claude never sets a price. In **Settings** the advert check is off, "Compare only" (the default: bids unchanged, the card shows what Claude would bid) or "Use for bids". Without a key BidSmart works the same, minus the notes and check. The command-line run does not use Claude.

**What is sent to Anthropic:** the car's description, age, miles and MOT history, and advert wording. Never the registration, lot, location, vendor or postcode.

The model is Claude Haiku 5.5. [LangGraph](https://www.langchain.com/langgraph) runs the car checks and the notes in parallel.

## How it works

```mermaid
flowchart LR
    A[Manheim export] --> B[Filter by age,<br>miles and make]
    B --> C[DVLA and DVSA<br>checks]
    C --> D[Drop, score<br>and rank]
    D --> E[AutoTrader<br>prices]
    E --> F[Max bids]
    F --> G[Web page,<br>My Picks, Excel]
    G --> H[Google Calendar]
```

The max bid for a VAT-registered buyer:

| VAT marker | Max bid |
|---|---|
| Margin or Qualifying | selling price − 1.2 × (profit + costs) |
| Commercial | selling price ÷ 1.2 − profit − costs |

Selling price is the median asking price less a discount. Costs are the buyer fee, transport and preparation.

## Install on the dealer's PC

Follow [INSTALL.md](INSTALL.md). To build the zip it refers to:

```powershell
.venv\Scripts\python.exe make_package.py   # writes output\BidSmart-install.zip
```

The zip holds only the program. Keys and Google files are copied by hand.

## Set up for development

Needs Windows and Python 3.12.

```powershell
py -3.12 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.lock
.venv\Scripts\python.exe -m playwright install chromium
copy .env.example .env      # then fill in the keys
.venv\Scripts\python.exe app.py
```

The page opens at http://127.0.0.1:8765.

| Task | Command |
|---|---|
| Install the test tools (once) | `.venv\Scripts\python.exe -m pip install -r requirements-dev.txt` |
| Run the tests | `.venv\Scripts\python.exe -m pytest -q` |
| Run an export from the command line | `.venv\Scripts\python.exe main.py "data\export.xlsx"` |
| Checks only, no AutoTrader | add `--no-prices` |

### Keys and secrets

| File | Holds | Needed for |
|---|---|---|
| `.env` | DVLA and DVSA keys (names in `.env.example`) | checking cars |
| `.env` | `ANTHROPIC_API_KEY` | Claude's notes and advert check (optional) |
| `credentials.json` | Google OAuth client, type "Desktop app", with the Calendar API enabled | calendar reminders (optional) |

These files are git-ignored, as are `data/`, `cache/` and `output/`, which hold customer data. Set the Google app's publishing status to "In production", or the sign-in expires every 7 days.

## Configuration

| File | Sets |
|---|---|
| `config/scoring.yaml` | what drops a car and what takes points off |
| `config/money.yaml` | profit targets, buyer fees, default costs, list size and search limit |
| `config/autotrader.yaml` | how Manheim names map to AutoTrader searches |
| `config/mot_wording.yaml` | short wording for MOT fails and advisories |
| `config/claude.yaml` | which Claude model, and how many notes at once |

## Project layout

```
app.py              starts the page
main.py             command-line run
bidsmart/
  loader, filters   read and narrow the export
  dvla, dvsa        vehicle and MOT lookups
  scorer, ranking   drop, score and order
  autotrader        comparable prices
  money, shortlist  max bids and the list
  claude, risk,
  advert_check      the optional AI steps
  picks, gcal       My Picks and calendar reminders
  web, web_static/  the page
config/             rules and values
tests/              pytest
```

The design and its decisions are in [PLAN.md](PLAN.md).

## AutoTrader use

Prices are read from AutoTrader's public search pages in a visible browser, slowly and only for candidate cars: at most 150 graded cars a run, plus cars with no grade. If AutoTrader blocks or shows a CAPTCHA, BidSmart stops and marks the price missing. It never tries to get around a block.

## Limits

- Max bids are **estimates**. The VAT working has **not yet been confirmed by an accountant**.
- **No repair cost** is taken off. Inspect the car first.
- Asking prices are not sale prices.
- Manheim gives a sale date but no time, and some cars have no date.
- The phone connection is not encrypted; use it on a trusted office network only.
- BCA exports are not supported.
- BidSmart does not measure how fast a model sells. The dealer chooses the makes and models in the auction search; BidSmart works out which cars in the sheet leave room for profit.
