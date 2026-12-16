"""AutoTrader asking prices for cars like one of ours.

One search at a time, a few seconds apart, in a visible browser. If AutoTrader
blocks or shows a CAPTCHA, all searching stops. It is never worked around.
"""
import hashlib
import re
import statistics
import time
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit

import yaml

from bidsmart.cache import read_cache, write_cache
from bidsmart.models import Car
from bidsmart.ratelimit import RateLimiter

CONFIG_PATH = Path(__file__).resolve().parent.parent / "config" / "autotrader.yaml"
CONFIG = yaml.safe_load(CONFIG_PATH.read_text(encoding="utf-8"))
SITE = "https://www.autotrader.co.uk/"
VAT = 1.2


class Blocked(RuntimeError):
    """AutoTrader refused the search or asked us to prove we are human."""


class PageUnreadable(RuntimeError):
    """The page loaded but held no results we recognise."""


@dataclass(frozen=True)
class Advert:
    name: str  # make and model
    title: str  # derivative
    price: int  # including VAT
    year: int
    miles: int | None
    sponsored: bool  # paid placement or "You may also like"
    subtitle: str = ""  # the seller's own few words


@dataclass(frozen=True)
class Price:
    ok: bool
    low: int | None = None
    median: int | None = None
    high: int | None = None
    matches: int = 0
    low_confidence: bool = False
    error: str | None = None
    comparables: tuple[Advert, ...] = ()  # the adverts the price comes from
    # Only when Claude checked the adverts:
    removed: tuple[tuple[Advert, str], ...] = ()  # judged another version, with why
    checked_median: int | None = None  # the median without those
    rules_median: int | None = None  # the median with them
    used_check: bool = False  # whether the price leaves the removed adverts out


def search_url(car: Car, postcode: str) -> str:
    described = f"{car.body or ''} {car.derivative or ''}"
    page = "van-search" if re.search(CONFIG["van_words"], described, re.IGNORECASE) else "car-search"
    params = {"postcode": postcode, "make": _make(car), "model": _model(car)}
    if car.fuel:
        params["fuel-type"] = CONFIG["fuel_names"].get(car.fuel, car.fuel)
    if car.trans:
        params["transmission"] = CONFIG["transmission_names"].get(car.trans, car.trans)
    years, miles = CONFIG["year_range"], CONFIG["mileage_range"]
    params["year-from"] = car.reg_date.year - years
    params["year-to"] = car.reg_date.year + years
    if car.odometer_miles is not None:
        params["minimum-mileage"] = max(car.odometer_miles - miles, 0)
        params["maximum-mileage"] = car.odometer_miles + miles
    params["exclude-writeoff-categories"] = "on"
    return f"{SITE}{page}?{urlencode(params)}"


def search_changed(asked: str, shown: str) -> bool:
    """True if the page AutoTrader showed is no longer for our make and model."""
    def wanted(url: str) -> list[str]:
        query = parse_qs(urlsplit(url).query)
        return [query.get(name, [""])[0].casefold() for name in ("make", "model")]

    return wanted(asked) != wanted(shown)


def parse_adverts(blocks: list[str]) -> list[Advert]:
    """Read the text of each result card. Cards without a price or year are skipped."""
    adverts = []
    for text in blocks:
        lines = [line.strip() for line in text.split("\n") if line.strip()]
        title_at = next((i for i, line in enumerate(lines)
                         if i and re.search(r", £[\d,]+( \+VAT| No VAT)?$", line)), None)
        price = _first(r"^£([\d,]+)( \+VAT)?(?: No VAT)?$", lines)
        year = _first(r"^((?:19|20)\d\d)(?: \(.*\))?$", lines)
        if title_at is None or not price or not year:
            continue
        miles = _first(r"^([\d,]+) miles$", lines)
        amount = _number(price[1])
        adverts.append(Advert(
            name=lines[title_at - 1],
            title=lines[title_at].rsplit(", £", 1)[0],
            price=round(amount * VAT) if price[2] else amount,
            year=int(year[1]),
            miles=_number(miles[1]) if miles else None,
            sponsored=lines[0].lower() in ("ad", "you may also like"),
            subtitle=_subtitle(lines, title_at),
        ))
    return adverts


def _subtitle(lines: list[str], title_at: int) -> str:
    """The line after the repeated title, unless it is already the next figure."""
    line = lines[title_at + 2] if len(lines) > title_at + 2 else ""
    figure = r"(Lower|Higher|Good|Great|Fair) price$|No rating$|[\d,]+ miles$|(19|20)\d\d\b|£"
    return "" if re.match(figure, line) else line


def summarise(adverts: list[Advert], car: Car, check=None, use: bool = False) -> Price:
    """Selling range from the adverts that really are for a similar car.

    AutoTrader mixes other models into results, so every advert is checked here.
    """
    wanted = _plain(_make(car) + _model(car))
    years, miles = CONFIG["year_range"], CONFIG["mileage_range"]
    similar = [
        advert for advert in adverts
        if not advert.sponsored
        and _plain(advert.name) == wanted
        and abs(advert.year - car.reg_date.year) <= years
        and (car.odometer_miles is None or advert.miles is None
             or abs(advert.miles - car.odometer_miles) <= miles)
    ]
    if not similar:
        return Price(ok=False, error="No similar cars found on AutoTrader")
    rules = _range(similar, car)
    removed = check(car, similar) if check else None
    if removed is None:
        return rules
    kept = [advert for advert in similar if advert not in [out for out, _ in removed]]
    if len(kept) < CONFIG["min_checked_adverts"]:  # too few left to price from
        return replace(rules, removed=tuple(removed), rules_median=rules.median)
    checked = _range(kept, car)
    return replace(checked if use else rules, removed=tuple(removed), used_check=use,
                   checked_median=checked.median, rules_median=rules.median)


def _range(similar: list[Advert], car: Car) -> Price:
    """The price range of the adverts closest to our car."""
    similar = sorted(similar, key=lambda advert: _distance(advert, car))[:CONFIG["closest_adverts"]]
    prices = sorted(advert.price for advert in similar)
    low, median, high = (statistics.quantiles(prices, n=4, method="inclusive")
                         if len(prices) > 1 else prices * 3)
    return Price(
        ok=True, low=round(low), median=round(median), high=round(high), matches=len(prices),
        low_confidence=len(prices) < CONFIG["closest_adverts"], comparables=tuple(similar))


def _distance(advert: Advert, car: Car) -> tuple:
    """How unlike our car an advert is. Compared in order: smaller is closer."""
    size = re.match(r"\d\.\d", car.engine or "")
    other_engine = bool(size) and not _same_engine(float(size[0]), advert.title)
    ours, theirs = _trim_words(car.derivative or ""), _trim_words(advert.title)
    if car.odometer_miles is None or advert.miles is None:
        miles_apart = CONFIG["mileage_range"]
    else:
        miles_apart = abs(advert.miles - car.odometer_miles)
    return (other_engine, len(ours - theirs), len(theirs - ours),
            abs(advert.year - car.reg_date.year), miles_apart)


def _same_engine(litres: float, title: str) -> bool:
    """Adverts give "1.33" or "1.25" where Manheim says 1.3 or 1.2."""
    return any(abs(float(found) - litres) < 0.051
               for found in re.findall(r"\b\d\.\d{1,2}\b", title))


def _trim_words(derivative: str) -> set[str]:
    text = re.sub(r"\([^)]*\)|\[[^\]]*\]|\b\d\.\d\w*|\b\d+(?:dr|ps)?\b", " ", derivative.lower())
    words = (re.sub(r"[^a-z0-9]", "", word) for word in re.split(r"[\s/,]+", text))
    return {word for word in words if word and word not in CONFIG["trim_noise"]}


def _make(car: Car) -> str:
    return CONFIG["make_names"].get(car.make, car.make)


def _model(car: Car) -> str:
    words = car.model.split()
    while len(words) > 1 and re.match(CONFIG["model_extra_words"], words[-1]):
        words.pop()
    name = " ".join(words)
    for pattern, model in CONFIG["model_patterns"].get(car.make, {}).items():
        if re.match(pattern, name, re.IGNORECASE):
            return model
    return CONFIG["model_names"].get(name, name)


def _plain(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text.lower())


def _first(pattern: str, lines: list[str]) -> re.Match | None:
    return next((match for line in lines if (match := re.match(pattern, line))), None)


def _number(text: str) -> int:
    return int(text.replace(",", ""))


class PriceSession:
    """Prices cars one at a time. Use as a context manager so the browser closes."""

    def __init__(
        self,
        cache_dir: Path,
        postcode: str,
        fetch: Callable[[str], list[str]] | None = None,
        wait: Callable[[], None] | None = None,
        check: Callable[[Car, list[Advert]], list | None] | None = None,
        use_check: bool = False,
    ):
        self._cache_dir = cache_dir
        self._postcode = postcode
        self._browser = None if fetch else BrowserFetcher()
        self._fetch = fetch or self._browser
        self._wait = wait or RateLimiter(1 / CONFIG["seconds_between_searches"]).wait
        self.blocked = False
        self._check, self._use_check = check, use_check

    def _summarise(self, blocks: list[str], car: Car) -> Price:
        return summarise(parse_adverts(blocks), car, self._check, self._use_check)

    def __enter__(self) -> "PriceSession":
        return self

    def __exit__(self, *_) -> None:
        if self._browser:
            self._browser.close()

    def price(self, car: Car, fresh: bool = False) -> Price:
        """fresh=True searches again even if there is a saved page."""
        url = search_url(car, self._postcode)
        name = "autotrader_" + hashlib.sha1(url.encode()).hexdigest()[:16]
        cached = None if fresh else read_cache(self._cache_dir, name)
        if cached is not None:
            return self._summarise(cached["blocks"], car)
        if self.blocked:
            return Price(ok=False, error="AutoTrader blocked searches in this run")
        self._wait()
        try:
            blocks = self._fetch(url)
        except Blocked as reason:
            self.blocked = True
            return Price(ok=False, error=f"AutoTrader blocked the search ({reason})")
        except Exception as error:  # one failed page must not end the run
            return Price(ok=False, error=f"AutoTrader search failed ({type(error).__name__})")
        if blocks:  # an empty page may be a fault, so look again next time
            write_cache(self._cache_dir, name, {"blocks": blocks})
        return self._summarise(blocks, car)


BLOCK_SIGNS = ("captcha", "access denied", "verify you are human", "just a moment",
               "unusual traffic", "you have been blocked")
CARDS_SCRIPT = """() => {
    const seen = new Map();
    const links = document.querySelectorAll('a[href*="/car-details/"], a[href*="/van-details/"]');
    for (const link of links) {
        const id = link.getAttribute('href').split('-details/')[1].split('?')[0];
        const card = link.closest('li') || link.closest('article');
        if (card && !seen.has(id)) seen.set(id, card.innerText);
    }
    return [...seen.values()];
}"""


class BrowserFetcher:
    """Loads a search page in a visible browser and returns each result card's text."""

    def __init__(self):
        self._playwright = None
        self._browser = None
        self._page = None
        self._cookies_answered = False

    def __call__(self, url: str) -> list[str]:
        if self._page is None:
            from playwright.sync_api import sync_playwright

            self._playwright = sync_playwright().start()
            self._browser = self._playwright.chromium.launch(headless=False)
            self._page = self._browser.new_page()
        response = self._page.goto(url, wait_until="domcontentloaded")
        time.sleep(5)  # results are filled in after the page loads
        if response is not None and response.status in (403, 429, 503):
            raise Blocked(f"HTTP {response.status}")
        start = (self._page.title() + " " + self._page.inner_text("body")[:3000]).lower()
        sign = next((sign for sign in BLOCK_SIGNS if sign in start), None)
        if sign:
            raise Blocked(sign)
        self._reject_cookies()
        if search_changed(url, self._page.url):
            raise PageUnreadable("AutoTrader changed the search")
        cards = self._page.evaluate(CARDS_SCRIPT)
        if not cards and not re.search(r"\b0 results|no results", self._page.inner_text("body"), re.I):
            raise PageUnreadable("no result cards on the page")
        return cards

    def _reject_cookies(self) -> None:
        if self._cookies_answered:
            return
        for frame in self._page.frames:
            button = frame.get_by_role("button", name=re.compile("reject all|essential cookies only", re.I))
            if button.count():
                button.first.click()
                self._cookies_answered = True
                return

    def close(self) -> None:
        if self._browser:
            self._browser.close()
            self._playwright.stop()
            self._browser = self._page = None
