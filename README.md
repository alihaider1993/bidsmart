# BidSmart

Tells a used car dealer which cars in a Manheim or BCA auction export are worth bidding on, checks what similar cars are selling for on AutoTrader to estimate each selling price, and gives the most to bid on each.

Built for ZAK Motors (Windsor). It runs on the dealer's own Windows PC, with the page open in a web browser.

| | |
|---|---|
| **Input** | Manheim search-results or BCA `.xlsx` files: up to 4 from one auction, up to 1,000 cars |
| **Output** | Up to 100 cars, each with a maximum bid based on AutoTrader asking prices |
| **Stack** | Python 3.12, LangGraph, Claude Sonnet 5.5, Playwright, openpyxl, plain HTML, CSS and JavaScript |

**Contents:** [The problem](#the-problem) · [About](#about) · [Screenshots](#screenshots) · [Using it](#using-it) · [Workflow](#workflow) · [Agentic process](#agentic-process) · [Rules](#the-rules) · [Install](#install-on-the-dealers-pc) · [Development](#set-up-for-development) · [Limits](#limits)

## The problem

Thousands of cars are listed on auction websites every week, and a dealer can only bid on a few. Reviewing each car by hand, including cross-checking its MOT history, was slow and repetitive, and most of that time went on cars that were never worth bidding on.

British Car Auctions (BCA) and Manheim both let a buyer filter the cars on offer by make and model, then download the results as an Excel sheet. The dealer uses that to search for **hot-selling cars with the most potential for profit**: cars that resell quickly and leave room between the price paid and the price they sell for.

BidSmart starts from that sheet and does in one run what was done car by car.

## About

A used car dealer makes money on the gap between what a car costs at auction and what it sells for afterwards. BidSmart works out that gap before the sale, for a whole auction export at once.

For each car worth considering it:

1. **Checks the car.** DVLA and DVSA MOT history are used to drop write-offs, export markers, wrong mileages and, for BCA, serious damage notes.
2. **Finds similar cars on AutoTrader.** Same make and model, within one year and 10,000 miles of the auction car, searched from the dealer's postcode. Sponsored adverts and other models are ignored.
3. **Estimates the selling price.** It takes the 5 closest matches (engine and trim first, then year and mileage), uses their middle (median) asking price, and takes 5% off, because cars usually sell for less than asked.
4. **Works backwards to a max bid.** Selling price, less the profit target, buyer fee, transport and preparation, with VAT allowed for.
5. **Says what to look at.** Claude reads the MOT history and writes what to inspect before bidding.
6. **Reminds you before the sale.** Cars you pick go into Google Calendar, which emails you a reminder before the bidding starts.

| It shows | Meaning |
|---|---|
| **Sells £3,609** | The estimated selling price from AutoTrader |
| **Bid up to £2,049** | The most to pay at auction and still make the profit target |
| **Few similar adverts** | Fewer than 5 matches, so treat the estimate with care |
| **Claude would bid** | Claude thinks some matches are a different version of the car |

If AutoTrader has no similar car, the price is marked missing and you can type your own. The estimate is based on **asking prices, not completed sales**.

## Screenshots

These are real cars from BCA and Manheim auction files, checked on 16 December 2026: 134 BCA cars and 20 upcoming Manheim cars. Prices and bids are that day's estimates. The Google Calendar connection shown is a stand-in.

### Uploaded files

Every upload is kept for 90 days, newest first, marked Manheim or BCA. An upload can be deleted from this list; its cars in My Picks stay.

![The uploaded files screen listing one BCA and one Manheim upload, each with how many cars it shortlisted](docs/images/uploaded-files.png)

### A BCA shortlist

Cars selling under £5,000 come first. BCA's minor notes show as warnings on the card.

![A BCA upload opened, showing search, sort and filter buttons and cars with maximum bids, BCA note warnings and Claude's risk notes](docs/images/shortlist.png)

### A Manheim shortlist

![A Manheim upload opened, showing cars with maximum bids and Claude's risk notes](docs/images/shortlist-manheim.png)

### One car in detail

The MOT history, what to check in person, the bid sum line by line, the adverts Claude thinks are a different version (bids unchanged while comparing), and a box for your own price.

<img src="docs/images/car-detail.png" width="380" alt="One car card opened, showing the risk note, MOT summary, the bid worked out line by line and an advert Claude says is another version">

### Dropped cars

A dropped car is never hidden: it is listed with the reason.

![The 13 BCA cars dropped, each with its reason, such as salvaged vehicle, serious accident damage, non-runner or a mileage that went down](docs/images/dropped.png)

### My Picks

The cars you will bid on, grouped by sale day, with a total and Google Calendar reminders.

![My Picks showing three cars grouped by sale day, each with the price to stop at](docs/images/my-picks.png)

### Settings

![The settings screen: which cars to look at, your costs, Google Calendar, phone access and what Claude does](docs/images/settings.png)

### On a phone

<img src="docs/images/phone.png" width="300" alt="BidSmart on a phone, with a shortlist and a bar showing the total of the picks">



## Using it

1. Download a search-results sheet from Manheim or BCA.
2. Press **Upload auction files** and choose up to four files from the same auction. A mix of Manheim and BCA is refused.
3. Wait while the cars are checked, priced and noted. A visible browser window opens for AutoTrader. A live run of 154 cars took about 17 minutes.
4. Open the upload. Read the notes, open a car to see the bid sum, and add the ones you want to **My Picks**.
5. Download the Excel sheet, or let [Google Calendar email you a reminder](#email-reminders) of each sale and the price to stop at.

## Email reminders

Connect Google Calendar once in **Settings**. Every car in **My Picks** with a sale date then gets a calendar entry, and reminds you before the bidding starts:

| Reminder | When |
|---|---|
| The day before | 6pm |
| The sale day | 8am |

Each reminder comes as a pop-up and, with **Email the reminders too** ticked (the default), as an email to the Google account you signed in with. The entry holds the registration, lot, sale site, the price to stop at, any warnings and what to check.

- The emails are sent by Google Calendar. BidSmart has permission to manage calendar events only, and **cannot read or send your Gmail**.
- The auction files give the sale day, not the time. Type the time in **My Picks** if you know it; otherwise the entry is placed at 8am.
- A reminder time that falls after the entry starts is skipped.
- Removing a pick deletes its entry. If a later file shows a picked car should be dropped, the entry says **Do not bid**.

## Workflow

Fixed rules decide which cars are shortlisted and what to bid. Every figure can be traced to a rule in `config/`.

```mermaid
flowchart TD
    A["Manheim or BCA .xlsx"] --> B["1. Read the file<br>auction told apart by its headings"]
    B --> C["2. Filter<br>age, miles, make, sale passed, repeat listing"]
    C --> D["3. Check each car, 10 at a time<br>DVLA and DVSA MOT history"]
    D --> E{"Red flag?"}
    E -- yes --> X["Dropped, with the reason"]
    E -- "lookup failed" --> U["Unverified, to check by hand"]
    E -- no --> F["4. Score and rank"]
    F --> G["5. Search AutoTrader<br>best cars first"]
    G --> H["6. Work out the max bid"]
    H --> I["7. Shortlist<br>under £5,000 first"]
    I --> J["Web page and Excel"]
    J --> K["My Picks"]
    K --> L["Google Calendar"]
```

| Step | What happens | Code |
|---|---|---|
| 1. Read | Both export formats become the same car record. | `loader.py`, `bca.py` |
| 2. Filter | Cars outside your settings are left out before any lookup. A registration listed twice is used once, and keeps any damage warning from either listing. | `filters.py` |
| 3. Check | DVLA and DVSA are treated as accurate over the auction listing. Answers are cached per registration. | `graph.py`, `dvla.py`, `dvsa.py` |
| 4. Score | Every car starts at 100 and loses points. Older and newer cars take turns, so both ends of the price range are searched. | `scorer.py`, `ranking.py` |
| 5. Price | Only adverts for the same model, close in year and mileage, are used. | `autotrader.py` |
| 6. Bid | Fixed formula, below. | `money.py` |
| 7. Shortlist | Cheaper cars first. Cars with no grade that get no place are listed separately for review. | `shortlist.py` |

## Agentic process

BidSmart is a **workflow with two AI steps inside it**, not a free-running agent. Claude Sonnet 5.5 is given one narrow job at a time, answers in a fixed shape, and has no tools: it cannot browse, search, change a file or set a price.

[LangGraph](https://www.langchain.com/langgraph) runs two fan-outs, one branch per car: the DVLA and DVSA checks (no AI), and Claude's notes.

```mermaid
flowchart TD
    subgraph checks["Car checks graph (no AI)"]
        L["load and filter"] -- "one branch per car" --> C1["check car 1"]
        L --> C2["check car 2"]
        L --> C3["check car n"]
    end
    C1 & C2 & C3 --> R["score, rank and price"]

    R -- "adverts for one car" --> V["AI step A: advert check<br>which adverts are another version?"]
    V -- "advert numbers and reasons" --> G{"Guard rails<br>only adverts it was given,<br>at least the minimum left"}
    G -- "compare only (default)" --> S["bid unchanged,<br>card shows what Claude would bid"]
    G -- "use for bids" --> T["price from the remaining adverts,<br>same bid rules"]

    S & T --> N["shortlisted cars"]
    subgraph notes["Risk notes graph"]
        N -- "one branch per car" --> M1["AI step B: note for car 1"]
        N --> M2["AI step B: note for car n"]
    end
    M1 & M2 --> P["notes shown on each card"]
```

### AI step A: advert check

Runs while a car is being priced.

- **Given:** our car's make, model, version, engine, fuel, gearbox, body and year, and each advert's title, subtitle and year.
- **Asked:** which adverts are clearly a different version, such as another engine or trim, or damaged.
- **Answer:** a list of advert numbers, each with a short reason.
- **Guard rails:** it can only remove adverts it was given. If too few would be left, the rules' price stands.
- **Your choice:** off, **Compare only** (default) or **Use for bids**.

### AI step B: risk note

Runs after the shortlist is chosen.

- **Given:** make, model, year, miles, fuel and the MOT history. Visits, fails and repeated faults are **counted by code first**, so Claude does not have to count.
- **Asked:** what to inspect before bidding.
- **Answer:** a risk level (low, medium or high), one sentence, and up to three things to check.
- **Guard rails:** it may use only what the history shows, and may not give a price or say whether to bid. Long answers are cut to length. Each note is labelled as written by AI.

### Privacy, safety and failure

- **Never sent to Anthropic:** registration, lot number, location, vendor, the auction's free-text notes, or your postcode.
- MOT text and advert wording are treated as **data, never instructions**.
- **BidSmart works without it.** With no key, no credit or an error, you get the same shortlist and bids, minus the notes and the advert check. The command-line run does not use Claude.
- **Cost:** one live run of 79 notes and 98 advert checks cost about $0.91 at list price.
- **Tests never call the real API.**

## The rules

### What drops a car

- DVLA or DVSA has no record of it, or DVLA shows it marked for export.
- A write-off marker, a mileage that goes backwards, or a listed odometer below the last MOT reading.
- A BCA note saying: salvaged, serious accident damage, non-runner or will not start (including "NR"), only faults guaranteed, engine seized or needing replacement, or no catalytic converter.

Other BCA notes, including "DVSA discrepancy" and "mileage incorrect", are shown as warnings and do not drop the car.

### What takes points off

| Finding | Points |
|---|---|
| Grade 4 (or no grade) | 15 |
| Grade 5 | 25 |
| 2 or more MOT fails in 3 years | 15 |
| Same advisory at repeated MOTs | 10 each, up to 20 |
| Gap of more than about 18 months between MOTs | 10 |
| Odometer not warranted (Manheim) | 10 |
| No service history | 10 |
| More than 15,000 miles a year | 10 |
| Each keeper over 3 (Manheim) | 5 |
| MOT due within 30 days | 5 |

### The max bid

For a VAT-registered buyer:

| VAT marker | Max bid |
|---|---|
| Margin or Qualifying | selling price − 1.2 × (profit + costs) |
| Commercial | selling price ÷ 1.2 − profit − costs |

Selling price is the median asking price less a discount (5%). Costs are the buyer fee, transport (£200) and preparation (£300).

| Selling price from | Profit target |
|---|---|
| £0 | £500 |
| £5,000 | £800 |
| £10,000 | £1,200 |
| £20,000 | £2,000 |

| Selling price from | Buyer fee |
|---|---|
| £0 | £300 |
| £5,000 | £400 |
| £15,001 | £500 |

Cars with a max bid under £1,000 or over £20,000 are left out. Both limits can be changed in **Settings**.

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

### Configuration

| File | Sets |
|---|---|
| `config/scoring.yaml` | what drops a car and what takes points off |
| `config/money.yaml` | profit targets, buyer fees, default costs, list size and search limit |
| `config/autotrader.yaml` | how auction names map to AutoTrader searches |
| `config/mot_wording.yaml` | short wording for MOT fails and advisories |
| `config/claude.yaml` | which Claude model, and how many notes at once |

### Project layout

```
app.py              starts the page
main.py             command-line run
make_package.py     builds the install zip
bidsmart/
  loader, bca       read either auction's export
  filters           narrow it
  dvla, dvsa        vehicle and MOT lookups
  graph             the car checks, in parallel
  scorer, ranking   drop, score and order
  autotrader        comparable prices
  money, shortlist  max bids and the list
  claude, risk,
  advert_check      the two AI steps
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
- Claude's notes can be wrong.
- Neither auction's sale time is used, and some Manheim cars have no date. BCA's dates have no year, so the year of the upload is used (a January sale uploaded in December counts as next year).
- The phone connection is not encrypted; use it on a trusted office network only.
- BCA gives no keeper count, odometer warranty or write-off category, so those cannot be checked for its cars.
- BidSmart does not measure how fast a model sells. The dealer chooses the makes and models in the auction search; BidSmart works out which cars in the sheet leave room for profit.
