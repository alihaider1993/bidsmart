# BidSmart for ZAK Motors

## Install (once)

1. Install **Python 3.12** from https://www.python.org/downloads/windows/ ("Windows installer (64-bit)").
2. If you downloaded the BidSmart zip from email or the web: right-click it, choose **Properties**, tick **Unblock** if it is there, then **OK**.
3. Right-click the zip, choose **Extract All**, and extract to `C:\` so the folder is `C:\BidSmart`. Do not use Documents or Desktop: Windows often syncs them to OneDrive, which would upload your keys and Google sign-in.
4. Open the `BidSmart` folder and double-click **setup.bat**. It takes a few minutes and puts a **BidSmart** shortcut on the Desktop.
5. Copy the files your supplier gives you into the `BidSmart` folder: `.env` (the keys) and `credentials.json` (for Google Calendar).

## Each day

1. In Manheim or BCA, search and download the results as Excel.
2. Double-click **BidSmart** on the Desktop. A black window opens, then the page opens in your browser. Keep the black window open.
3. Press **Upload auction files** and choose the Excel file. BidSmart tells Manheim and BCA files apart itself, and every upload and car says which it came from. You can choose up to four files together, all Manheim or all BCA: they are checked as one. The two auctions cannot be mixed in one upload.

   BCA's notes matter: a car marked salvaged, seriously accident damaged, non-runner or will not start, engine seized, no catalytic converter or "only faults" is dropped. Its other notes show on the car. BCA does not say how many keepers a car has or whether the odometer is warranted, so check those yourself.
4. A second browser window opens for AutoTrader. Leave it alone until the cars appear. This takes several minutes.
5. When the cars appear, press **Add to My Picks** on the ones you want to bid on. Every file you upload is kept on the **Uploaded files** screen for 90 days: press **Open** to see its cars again, even weeks later, or **Delete** (twice) to remove it. Cars already in My Picks stay. A car whose sale has passed is greyed out and cannot be picked.
6. In **My Picks**, type the sale time if you know it.

If a later file drops a car you picked, My Picks and the calendar say **Do not bid** and why. **Not rechecked** means the later file could not price it, so the old bid is shown.

Your costs, postcode and limits are under **Settings**. Changes apply to the next file you upload.

## Claude (AI)

If your supplier has set it up, each shortlisted car says **Check before bidding**: a short note written by Claude from the MOT history. It can be wrong, so read the history too.

Claude also checks that the AutoTrader adverts are the same version of the car. At first it only compares: your bid does not change, and a car says **Claude would bid** if it disagrees. Open the car to see which adverts and why. To switch either off, or to bid from the checked adverts, go to **Settings**.

## Google Calendar reminders (once)

1. Open **Settings** and press **Connect Google Calendar**.
2. Sign in with the Google account whose calendar you use.
3. If Google says it has not verified the app, press **Advanced**, then **Go to BidSmart**.
4. Allow BidSmart to see and edit events.

Each pick with a sale date then appears in your calendar with the price to stop at, with reminders at 6pm the day before and 8am on the day. Removing a pick deletes its entry. Cars with no sale date get no entry until a later file gives one.

## Phone

1. On the computer, open **Settings**, type a passcode of at least 6 characters under **Phone**, and save.
2. If Windows asks about network access for Python, allow it on **private networks** only.
3. Connect the phone to the office Wi-Fi and open the address shown in Settings. Type the passcode.

The phone works only on the office Wi-Fi, while BidSmart is running on the computer. Do not use it on shared or public Wi-Fi. At a sale, use the calendar entry: it shows the reg, lot and price to stop at.

## Read before bidding

- Max bids are **estimates**. The VAT working has **not yet been confirmed by an accountant**.
- Selling prices come from AutoTrader asking prices. "Few similar adverts" means fewer than 5.
- **No repair cost is taken off** the max bid. Inspect the car and allow for repairs yourself. Cars with no grade are marked "Not graded".
- "Miles from last MOT" means the listing had no odometer. Check the real mileage before bidding.
- A car AutoTrader could not price is under **Left off the list**. Open it and type your own price.

## If something goes wrong

- **AutoTrader stopped the searches:** wait a few hours and try again. Do not keep retrying.
- **A key is rejected:** the keys may have expired. Contact your supplier.
- **The calendar says it is not up to date:** check the internet connection and press **Try again**. If it asks you to sign in again, connect again in Settings.
- **The phone cannot open the page:** check it is on the office Wi-Fi, then close and reopen BidSmart (the computer's address can change).

## For the supplier

- `.env` needs only the entries listed in `.env.example`: six for DVLA and DVSA, and `ANTHROPIC_API_KEY` if Claude is to be used. Remove any other keys before copying it.
- Give the customer's PC its own Anthropic key with a monthly spend limit.
- `credentials.json` is the Google "Desktop app" OAuth client. It is not in the install zip; copy it by hand.
- The DVSA API key is revoked after 90 days without use. The DVSA client secret expires every 2 years.
