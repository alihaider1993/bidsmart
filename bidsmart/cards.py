"""A car as the data one card on the page shows."""
from bidsmart.dvsa import mot_expiry
from bidsmart.money import MARGIN_MARKERS, VAT_RATE
from bidsmart.motfails import advisory_summary, fail_summary
from bidsmart.shortlist import Line


def card(line: Line, rules: dict) -> dict:
    """Plain values only, so it can be saved and sent to the page."""
    result, car, bid = line.result, line.result.car, line.bid
    max_bid = bid.max_bid if bid else None
    expiry = mot_expiry(car.mot_expiry, result.mot)
    note = line.note or (None if bid else "; ".join(result.reasons) or None)
    return {
        "reg": car.reg, "name": f"{car.make} {car.model}", "derivative": car.derivative,
        "year": car.reg_date.year, "miles": car.odometer_miles, "gearbox": car.gearbox,
        "keepers": car.keepers, "grade": car.grade, "colour": car.colour, "vat": car.vat,
        "lot": car.lot_no, "place": car.location,
        "sale": car.event_date.isoformat() if car.event_date else None,
        "mot_expiry": f"{expiry:%d/%m/%Y}" if expiry else None,
        "fails": fail_summary(result.mot), "advisories": advisory_summary(result.mot),
        "score": result.score, "chips": _chips(line),
        "sell": bid.selling if bid else None, "max_bid": max_bid,
        "cheaper": bool(bid) and bid.selling < rules["shortlist_defaults"]["lower_section_below"],
        "sum": _sum(line) if max_bid else [],
        "note": note,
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
