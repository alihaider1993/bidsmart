from datetime import date

import pytest

from bidsmart.autotrader import Price
from bidsmart.cards import card
from bidsmart.dvsa import MotTest
from bidsmart.graph import Result
from bidsmart.money import default_settings, max_bid
from bidsmart.ranking import load_money_rules
from bidsmart.shortlist import Line
from tests.factories import make_car

RULES = load_money_rules()
SETTINGS = default_settings(RULES)


def priced(vat="Margin", median=4500, price=None, flags=(), reasons=(), **car):
    result = Result(make_car(vat=vat, **car), "scored", 100, list(reasons), list(flags))
    price = price or Price(ok=True, low=median - 100, median=median, high=median + 100, matches=5)
    return Line(result, price, max_bid(median, vat, SETTINGS, RULES))


def chips(data):
    return [text for text, _ in data["chips"]]


def test_card_holds_what_the_customer_needs_to_bid():
    line = priced(reg="AB13CDE", keepers=2, lot_no="12", location="Colchester",
                  event_date=date(2026, 12, 14), mot_expiry=date(2027, 6, 1))

    data = card(line, RULES)

    assert (data["reg"], data["name"], data["sale"], data["lot"], data["place"]) == (
        "AB13CDE", "FORD KUGA", "2026-12-14", "12", "Colchester")
    assert (data["sell"], data["max_bid"], data["keepers"]) == (4275, line.bid.max_bid, 2)
    assert (data["mot_expiry"], data["fails"], data["cheaper"]) == ("01/06/2027", "No MOT history", True)


@pytest.mark.parametrize("vat", ["Margin", "Qualifying", "Commercial"])
def test_the_sum_adds_up_to_the_max_bid(vat):
    line = priced(vat=vat, median=9650)

    data = card(line, RULES)

    assert data["sum"][0] == ["Sells for", line.bid.selling]
    assert abs(sum(amount for _, amount in data["sum"]) - data["max_bid"]) < 1.5


def test_chips_point_out_what_to_check():
    history = (MotTest(date(2025, 3, 4), True, 50_000, ()),)
    line = priced(grade=None, price=Price(ok=True, median=4500, matches=2, low_confidence=True),
                  flags=["Miles are from the MOT on 20/09/2026, not the listing", "V5 is not held by Manheim"],
                  reasons=["MOT due 29/12/2026 (-5)"])

    assert chips(card(line, RULES)) == [
        "Not graded", "Miles from last MOT", "Few similar adverts", "MOT due 29/12/2026",
        "V5 is not held by Manheim"]
    assert chips(card(priced(grade=2), RULES)) == ["Grade 2"]
    assert history  # history is only needed for the MOT columns


def test_car_without_a_bid_has_its_reason_and_no_sum():
    result = Result(make_car(event_date=None, lot_no=None), "dropped", reasons=["Write-off marker: Yes CAT S"])

    data = card(Line(result, note=None), RULES)

    assert (data["max_bid"], data["sell"], data["sum"]) == (None, None, [])
    assert (data["note"], data["sale"], data["lot"]) == ("Write-off marker: Yes CAT S", None, None)
