# New screen, My Picks and Google Calendar

Approved by the owner on 2026-12-10 after the preview (`output/zak-ui-preview.html`).

## Scope
1. A web page with the ZAK Motors logo replaces the Streamlit page. It keeps everything that page did.
2. Up to 40 cars per Manheim export, under £5,000 first, with search, sort and filters.
3. My Picks: saved between runs, grouped by sale day, total, sale time, Excel download.
4. Google Calendar: entries added, updated and deleted with My Picks. Reminders at 18:00 the day before and 08:00 on the day; email too if switched on.
5. Settings screen: costs, postcode, bid limits, filters, phone passcode, calendar.
6. Phone on the office Wi-Fi, behind a passcode.

Not in this batch: BCA, won/lost records, putting BidSmart online.

## Pieces
| File | Does |
|---|---|
| `bidsmart/cards.py` | A priced car as the data one card shows |
| `bidsmart/picks.py` | Saved picks and keeping the calendar in step |
| `bidsmart/gcal.py` | Google sign-in, the calendar entry, add/change/delete (httpx, no new library) |
| `bidsmart/latest.py` | The last run's results, kept between restarts |
| `bidsmart/web.py` | Local web server (Python's own), passcode, background run |
| `bidsmart/web_static/` | Page, style, script, logo |
| `app.py` | Starts the server and opens the browser |

## Rules
- Works with no Google connection: picks are kept, and sync when connected.
- A failed Google call never loses a pick; it is retried at the next change.
- Other devices: refused unless a passcode is set; they cannot upload, change settings or connect Google.
- Everything from the export or DVSA is escaped on the page.
- No new Python packages; Streamlit and pandas are removed.
