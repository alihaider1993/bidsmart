"""The real run, with keys, cache and browser. Used by the page and the command line."""
import os
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

import httpx
from dotenv import load_dotenv

from bidsmart.autotrader import PriceSession
from bidsmart.dvla import lookup_dvla
from bidsmart.dvsa import DvsaClient
from bidsmart.filters import Filters
from bidsmart.graph import Result, run_pipeline
from bidsmart.models import Car
from bidsmart.money import Settings
from bidsmart.shortlist import Shortlist, add_not_graded, build_shortlist

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / "cache"
KEYS = ("DVLA_API_KEY", "DVSA_CLIENT_ID", "DVSA_CLIENT_SECRET", "DVSA_API_KEY",
        "DVSA_TOKEN_URL", "DVSA_SCOPE")


def missing_keys() -> list[str]:
    """Load .env and name any key that is not there."""
    load_dotenv(ROOT / ".env")
    return [name for name in KEYS if not os.getenv(name)]


def check_export(
    path: Path,
    filters: Filters,
    today: date,
    limit: int | None = None,
    on_progress: Callable[[int, int], None] | None = None,
) -> list[Result]:
    """Filter, check and score every car. Call missing_keys() first."""
    with httpx.Client(timeout=30) as http:
        dvsa = DvsaClient(
            http, os.environ["DVSA_CLIENT_ID"], os.environ["DVSA_CLIENT_SECRET"],
            os.environ["DVSA_API_KEY"], os.environ["DVSA_TOKEN_URL"],
            os.environ["DVSA_SCOPE"], CACHE)
        return run_pipeline(
            path, filters, today,
            lambda reg: lookup_dvla(reg, http, os.environ["DVLA_API_KEY"], CACHE),
            dvsa.lookup, limit=limit, on_progress=on_progress)


def price_cars(
    ranked: list[Result],
    ungraded: list[Result],
    settings: Settings,
    rules: dict,
    on_search: Callable[[int, Car], None] | None = None,
) -> tuple[Shortlist, bool]:
    """The shortlist and not-graded list, and whether AutoTrader blocked us.

    The browser runs on its own thread, away from the page's event loop.
    on_search is called on the caller's thread.
    """
    session = PriceSession(CACHE, settings.postcode)
    searches = 0
    with ThreadPoolExecutor(max_workers=1) as browser_thread:

        def price(car, fresh=False):
            nonlocal searches
            searches += 1
            if on_search:
                on_search(searches, car)
            return browser_thread.submit(session.price, car, fresh).result()

        def again(car):
            return price(car, fresh=True)

        try:
            shortlist = build_shortlist(ranked, price, settings, rules)
            shortlist = add_not_graded(shortlist, ungraded, price, again, settings, rules)
            return shortlist, session.blocked
        finally:
            browser_thread.submit(session.__exit__, None, None, None).result()
