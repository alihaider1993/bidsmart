"""Price ranked cars and choose the shortlist, cheaper cars first."""
from collections.abc import Callable
from dataclasses import dataclass, field, replace

from bidsmart.autotrader import Price
from bidsmart.graph import Result
from bidsmart.models import Car
from bidsmart.money import VAT_MARKERS, Bid, Settings, max_bid


@dataclass(frozen=True)
class Line:
    result: Result
    price: Price | None = None
    bid: Bid | None = None
    note: str | None = None


@dataclass(frozen=True)
class Shortlist:
    cars: list[Line]  # cheaper section first
    left_out: list[Line]  # looked at but not shortlisted, each with a note
    not_graded: list[Line] = field(default_factory=list)  # the rest without a grade, to review


def build_shortlist(
    ranked: list[Result],
    price: Callable[[Car], Price],
    again: Callable[[Car], Price],
    settings: Settings,
    rules: dict,
    size: int | None = None,
    max_searches: int | None = None,
) -> Shortlist:
    """Places go first to cars selling below the lower-section price, then to the rest.

    Graded cars are searched in rank order until the places are full of cheaper
    cars, or max_searches is reached. Every not-graded car is searched, a second
    time if there is no price, and listed whether or not it gets a place.
    """
    defaults = rules["shortlist_defaults"]
    size = defaults["size"] if size is None else size
    max_searches = defaults["max_searches"] if max_searches is None else max_searches
    lower = defaults["lower_section_below"]
    qualified, left_out, not_graded = [], [], []
    searches = cheaper = 0
    for result in ranked:
        graded = result.status != "ungraded"
        if graded and (cheaper >= size or searches == max_searches):
            continue
        car = result.car
        if car.vat not in VAT_MARKERS:
            line = Line(result, note="VAT marker unknown: no max bid")
        else:
            found = price(car)
            if graded:
                searches += 1
            elif not found.ok:
                found = again(car)
            line = _priced(Line(result), found, settings, rules)
        if line.note:
            (left_out if graded else not_graded).append(line)
        else:
            qualified.append(line)
            cheaper += line.bid.selling < lower

    ordered = _sectioned(qualified, lower)
    for line in ordered[size:]:
        if line.result.status == "ungraded":
            not_graded.append(line)
        else:
            left_out.append(replace(line, note=f"Qualifies, but {size} others come first"))
    return Shortlist(ordered[:size], left_out, _for_review(not_graded))


def _for_review(lines: list[Line]) -> list[Line]:
    """Cars with a bid first, cheapest first; then the rest in ranking order."""
    def key(line: Line) -> tuple:
        biddable = line.bid is not None and line.bid.max_bid is not None
        return (False, line.bid.selling) if biddable else (True, 0)

    return sorted(lines, key=key)


def _sectioned(cars: list[Line], lower: int) -> list[Line]:
    """Cheaper cars first. The sort is stable, so ranking order is kept."""
    return sorted(cars, key=lambda line: line.bid.selling >= lower)


def _priced(line: Line, price: Price, settings: Settings, rules: dict) -> Line:
    """The line with its bid. A note means it does not belong on the shortlist."""
    if not price.ok:
        return replace(line, price=price, note=f"Price missing: {price.error}")
    bid = max_bid(price.median, line.result.car.vat, settings, rules)
    note = None
    limit = settings.max_bid_limit
    if bid.max_bid is None:
        note = "Not worth bidding: nothing left after profit and costs"
    elif limit is not None and bid.max_bid > limit:
        note = f"Max bid is over the £{limit:,} limit"
    elif bid.max_bid < settings.min_bid:
        note = f"Max bid is under the £{settings.min_bid:,} minimum"
    return replace(line, price=price, bid=bid, note=note)


def reprice(line: Line, typed_price: int, settings: Settings, rules: dict) -> Line:
    """Bid from an asking price the customer typed. The highest and lowest bid rules are not applied."""
    car = line.result.car
    if car.vat not in VAT_MARKERS:
        return line
    bid = max_bid(typed_price, car.vat, settings, rules)
    note = "Price typed in" if bid.max_bid else "Price typed in: not worth bidding"
    price = Price(ok=True, median=typed_price)  # no adverts: marked as typed in
    return replace(line, price=price, bid=bid, note=note)


def apply_typed_price(
    shortlist: Shortlist, reg: str, typed_price: int, settings: Settings, rules: dict
) -> Shortlist:
    """The shortlist with one car re-priced and moved to where it now belongs."""
    lines = shortlist.cars + shortlist.not_graded + shortlist.left_out
    old = next(line for line in lines if line.result.car.reg == reg)
    new = reprice(old, typed_price, settings, rules)
    if new is old:
        return shortlist
    cars, not_graded, left_out = (
        [line for line in group if line is not old]
        for group in (shortlist.cars, shortlist.not_graded, shortlist.left_out))
    ungraded = new.result.status == "ungraded"
    # A not-graded car without a place stays in its own list.
    if new.bid.max_bid and (not ungraded or old in shortlist.cars):
        cars.append(new)
    else:
        (not_graded if ungraded else left_out).append(new)
    lower = rules["shortlist_defaults"]["lower_section_below"]
    return Shortlist(_sectioned(cars, lower), left_out, _for_review(not_graded))
