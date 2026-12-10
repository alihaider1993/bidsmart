"""Price ranked cars until the shortlist is full."""
from collections.abc import Callable
from dataclasses import dataclass, field, replace

from bidsmart.autotrader import Price
from bidsmart.graph import Result
from bidsmart.models import Car
from bidsmart.money import VAT_MARKERS, Bid, Settings, max_bid
from bidsmart.ranking import repair_amount


@dataclass(frozen=True)
class Line:
    result: Result
    repairs: int | None
    price: Price | None = None
    bid: Bid | None = None
    note: str | None = None


@dataclass(frozen=True)
class Shortlist:
    cars: list[Line]  # cheaper section first
    left_out: list[Line]  # looked at but not shortlisted, each with a note
    not_graded: list[Line] = field(default_factory=list)  # for the customer to review


def build_shortlist(
    ranked: list[Result],
    price: Callable[[Car], Price],
    settings: Settings,
    rules: dict,
    size: int = 20,
    max_searches: int = 40,
) -> Shortlist:
    cars, left_out, searches = [], [], 0
    for result in ranked:
        if len(cars) == size or searches == max_searches:
            break
        car = result.car
        grade = rules["ungraded"]["as_grade"] if car.grade is None else car.grade
        repairs = repair_amount(grade, rules)
        if repairs is None:
            left_out.append(Line(result, None, note=f"No repair amount for grade {car.grade}"))
            continue
        if car.vat not in VAT_MARKERS:
            left_out.append(Line(result, repairs, note="VAT marker unknown: no max bid"))
            continue
        searches += 1
        line = _priced(Line(result, repairs), price(car), settings, rules)
        (left_out if line.note else cars).append(line)
    lower = rules["shortlist_defaults"]["lower_section_below"]
    return Shortlist(_sectioned(cars, lower), left_out)


def add_not_graded(
    shortlist: Shortlist,
    ranked: list[Result],
    price: Callable[[Car], Price],
    settings: Settings,
    rules: dict,
) -> Shortlist:
    """Price ungraded cars into their own list, with their own search allowance."""
    limits = rules["ungraded"]
    extra = build_shortlist(
        ranked, price, settings, rules, limits["size"], limits["max_searches"])
    return replace(shortlist, not_graded=extra.cars,
                   left_out=shortlist.left_out + extra.left_out)


def _sectioned(cars: list[Line], lower: int) -> list[Line]:
    """Cheaper cars first. The sort is stable, so ranking order is kept."""
    return sorted(cars, key=lambda line: line.bid.selling >= lower)


def _priced(line: Line, price: Price, settings: Settings, rules: dict) -> Line:
    """The line with its bid. A note means it does not belong on the shortlist."""
    if not price.ok:
        return replace(line, price=price, note=f"Price missing: {price.error}")
    bid = max_bid(price.median, line.repairs, line.result.car.vat, settings, rules)
    note = None
    limit = settings.max_selling_price
    if limit is not None and bid.selling > limit:
        note = f"Selling price is over the £{limit:,} limit"
    elif bid.max_bid is None:
        note = "Not worth bidding: nothing left after profit and costs"
    return replace(line, price=price, bid=bid, note=note)


def reprice(line: Line, typed_price: int, settings: Settings, rules: dict) -> Line:
    """Bid from an asking price the customer typed. The price limit is not applied."""
    car = line.result.car
    if line.repairs is None or car.vat not in VAT_MARKERS:
        return line
    bid = max_bid(typed_price, line.repairs, car.vat, settings, rules)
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
    if not new.bid.max_bid:
        left_out.append(new)
    elif new.result.status == "ungraded":
        not_graded.append(new)
    else:
        cars.append(new)
    lower = rules["shortlist_defaults"]["lower_section_below"]
    return Shortlist(_sectioned(cars, lower), left_out, _sectioned(not_graded, lower))
