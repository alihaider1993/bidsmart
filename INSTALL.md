# BidSmart for ZAK Motors

## Install (once)

1. Install **Python 3.12** from https://www.python.org/downloads/windows/ ("Windows installer (64-bit)").
2. If you downloaded the BidSmart zip from email or the web: right-click it, choose **Properties**, tick **Unblock** if it is there, then **OK**.
3. Right-click the zip, choose **Extract All**, and extract to your Documents folder.
4. Open the `BidSmart` folder and double-click **setup.bat**. It takes a few minutes and puts a **BidSmart** shortcut on the Desktop.
5. Copy the `.env` file with the keys into the `BidSmart` folder (your supplier provides it).

## Use

1. In Manheim, search and download the results as Excel.
2. Double-click **BidSmart** on the Desktop. A black window opens, then the page opens in your browser. Keep the black window open.
3. Check your filters and costs on the left, choose the Excel file, and press **Build shortlist**.
4. A second browser window opens for AutoTrader. Leave it alone until the run finishes.
5. Press **Download shortlist (Excel)**.

## Read before bidding

- Max bids are **estimates**. The VAT working has **not yet been confirmed by an accountant**.
- Selling prices come from AutoTrader asking prices. "Low" confidence means fewer than 5 similar adverts.
- **No repair cost is taken off** the max bid. Inspect the car and allow for repairs yourself. Cars with no grade can be on the shortlist, marked "Not graded"; the rest of them are listed separately.
- For a car with no odometer in the listing, **Miles is its last MOT reading**. Check the real mileage before bidding.
- "Price missing" means AutoTrader gave no usable result. Type your own price, or build the shortlist again later.

## If something goes wrong

- **AutoTrader stopped the searches:** wait a few hours and try again. Do not keep retrying.
- **A key is rejected:** the keys may have expired. Contact your supplier.

## For the supplier

- `.env` needs only the six entries listed in `.env.example`. Remove any other keys before copying it.
- The DVSA API key is revoked after 90 days without use. The DVSA client secret expires every 2 years.
