"""A car as the data one card on the page shows."""
from bidsmart.dvsa import mot_expiry
from bidsmart.money import MARGIN_MARKERS, VAT_MARKERS, VAT_RATE, Settings, max_bid as work_out
from bidsmart.motfails import advisory_summary, fail_summary
from bidsmart.risk import RiskNote
from bidsmart.shortlist import Line


def card(line: Line, rules: dict, risk: RiskNote | None = None,
         settings: Settings | None = None) -> dict:
    """Plain values only, so it can be saved and sent to the page."""
    result, car, bid = line.result, line.result.car, line.bid
    max_bid = bid.max_bid if bid else None
    expiry = mot_expiry(car.mot_expiry, result.mot)
    note = line.note or (None if bid else "; ".join(result.reasons) or None)
    return {
        "reg": car.reg, "name": f"{car.make} {car.model}", "derivative": car.derivative,
        "year": car.reg_date.year, "miles": car.odometer_miles, "gearbox": car.gearbox,
        "keepers": car.keepers, "grade": car.grade, "colour": car.colour, "vat": car.vat,
        "lot": car.lot_no, "place": car.location, "auction": car.auction,
        "sale": car.event_date.isoformat() if car.event_date else None,
        "mot_expiry": f"{expiry:%d/%m/%Y}" if expiry else None,
        "fails": fail_summary(result.mot), "advisories": advisory_summary(result.mot),
        "score": result.score, "chips": _chips(line) + _claude_chip(line, rules, settings),
        "risk": risk.model_dump() if risk else None,
        "removed": [[advert.title, advert.price, why] for advert, why in
                    (line.price.removed if line.price else ())],
        "removed_state": _removed_state(line),
        "sell": bid.selling if bid else None, "max_bid": max_bid,
        "cheaper": bool(bid) and bid.selling < rules["shortlist_defaults"]["lower_section_below"],
        "sum": _sum(line) if max_bid else [],
        "note": note,
        # "stop": dropped, or nothing left to bid. A missing price is not a reason to stop.
        "verdict": "stop" if result.status == "dropped" or (bid and not max_bid) else None,
    }


def _chips(line: Line) -> list[list[str]]:
    """[text, tone] for each thing to check, tone being good, warn or bad."""
    result, car, price = line.result, line.result.car, line.price
    if car.grade is None:
        chips = [["Not graded", "bad"]]
    else:
        chips = [[f"Grade {car.grade}", "warn" if car.grade > 3 else "good"]]
    flags = list(result.flags)
    if any(flag.startswith("Miles are from") for flag in flags):
        chips.append(["Miles from last MOT", "warn"])
        flags = [flag for flag in flags if not flag.startswith("Miles are from")]
    if price is not None and price.ok:
        if not price.matches:
            chips.append(["Price typed in", "warn"])
        elif price.low_confidence:
            chips.append(["Few similar adverts", "warn"])
    chips += [[reason.rsplit(" (", 1)[0], "warn"] for reason in result.reasons
              if reason.startswith(("MOT due", "MOT expired"))]
    return chips + [[flag, "warn"] for flag in flags]


def _removed_state(line: Line) -> str:
    """What the removed adverts did to the price: used, compared or too few left."""
    price = line.price
    if price is None or price.checked_median is None:
        return "too few"
    return "used" if price.used_check else "compared"


def _claude_chip(line: Line, rules: dict, settings: Settings | None) -> list[list[str]]:
    """When the advert check changes the price, the bid the other way round."""
    price, vat = line.price, line.result.car.vat
    if (settings is None or vat not in VAT_MARKERS or price is None
            or price.checked_median in (None, price.rules_median)):
        return []
    other = price.rules_median if price.used_check else price.checked_median
    bid = work_out(other, vat, settings, rules).max_bid
    amount = f"£{bid:,}" if bid else "nothing"
    label = "Checked by Claude, rules alone: " if price.used_check else "Claude would bid "
    return [[label + amount, "warn"]]


def _sum(line: Line) -> list[list]:
    """How the max bid is reached: [label, pounds], adding up to the bid."""
    bid = line.bid
    costs = [("Buyer fee", bid.buyer_fee), ("Transport", bid.transport),
             ("Preparation", bid.preparation)]
    if line.result.car.vat in MARGIN_MARKERS:
        steps = [("Profit and VAT on it", bid.profit * VAT_RATE)]
        steps += [(f"{label} and VAT", amount * VAT_RATE) for label, amount in costs]
    else:
        steps = [("VAT on the sale", bid.selling - bid.selling / VAT_RATE), ("Profit", bid.profit)]
        steps += costs
    return [["Sells for", bid.selling], *([label, -round(amount)] for label, amount in steps)]
