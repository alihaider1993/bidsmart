"""THROWAWAY: can Playwright get AutoTrader asking prices? Not used by bidsmart/.

A plain visible browser, one search at a time. If AutoTrader blocks or shows a
CAPTCHA the script stops. It does not try to get past it.
"""
import re
import statistics
import sys
import time
from pathlib import Path
from urllib.parse import urlencode

from playwright.sync_api import sync_playwright

OUT = Path(__file__).resolve().parent.parent / "output" / "spike"
POSTCODE = "B1 1AA"  # central England; AutoTrader needs one to search
BLOCK_SIGNS = ("captcha", "access denied", "verify you are human", "just a moment",
               "unusual traffic", "you have been blocked")

# make, model, fuel, transmission, year, miles
CARS = {
    "kuga": ("Ford", "Kuga", "Diesel", "Manual", 2018, 60000),
    "corsa": ("Vauxhall", "Corsa", "Petrol", "Manual", 2019, 40000),
    "qashqai": ("Nissan", "Qashqai", "Petrol", "Manual", 2019, 45000),
}


def search_url(make, model, fuel, trans, year, miles):
    return "https://www.autotrader.co.uk/car-search?" + urlencode({
        "postcode": POSTCODE, "make": make, "model": model, "fuel-type": fuel,
        "transmission": trans, "year-from": year - 1, "year-to": year + 1,
        "minimum-mileage": max(miles - 10000, 0), "maximum-mileage": miles + 10000,
        "exclude-writeoff-categories": "on",
    })


def blocked(page, response):
    if response is not None and response.status in (403, 429, 503):
        return f"HTTP {response.status}"
    text = (page.title() + " " + page.inner_text("body")[:3000]).lower()
    return next((sign for sign in BLOCK_SIGNS if sign in text), None)


def listings(page):
    """One text block per advert: the smallest list item around each advert link."""
    return page.evaluate("""() => {
        const seen = new Map();
        for (const a of document.querySelectorAll('a[href*="/car-details/"]')) {
            const id = a.getAttribute('href').split('/car-details/')[1].split('?')[0];
            const card = a.closest('li') || a.closest('article');
            if (card && !seen.has(id)) seen.set(id, card.innerText);
        }
        return [...seen.values()];
    }""")


def main(names):
    OUT.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=False)
        page = browser.new_page()
        for number, name in enumerate(names):
            if number:
                time.sleep(8)
            car = CARS[name]
            print(f"\n== {name}: {car}")
            response = page.goto(search_url(*car), wait_until="domcontentloaded")
            time.sleep(6)
            reason = blocked(page, response)
            page.screenshot(path=str(OUT / f"{name}.png"))
            if reason:
                print(f"BLOCKED ({reason}). Stopping.")
                break
            (OUT / f"{name}.html").write_text(page.content(), encoding="utf-8")
            prices = []
            cards = listings(page)
            for text in cards:
                match = re.search(r"^£([\d,]+)$", text, re.MULTILINE)
                if match:
                    prices.append(int(match.group(1).replace(",", "")))
            print("page title:", page.title())
            print("adverts on first page:", len(cards), "| with a price:", len(prices))
            for text in cards[:3]:
                print("  advert:", " | ".join(text.split("\n"))[:260])
            if prices:
                print("prices:", sorted(prices))
                print("median:", statistics.median(prices))
        browser.close()


if __name__ == "__main__":
    main(sys.argv[1:] or list(CARS))
