from datetime import date, timedelta

import pytest


from bidsmart.filters import Filters, exclusion_reason, repeat_listings
from tests.factories import TODAY, make_car


def reason(car, **filters):
    return exclusion_reason(car, Filters(**filters), TODAY)


def test_no_filters_keeps_a_car():
    assert reason(make_car()) is None


def test_past_sale_is_excluded_but_today_and_undated_are_kept():
    assert "passed" in reason(make_car(event_date=TODAY - timedelta(days=1)))
    assert reason(make_car(event_date=TODAY)) is None
    assert reason(make_car(event_date=None)) is None


def test_age_limits():
    car = make_car(reg_date=date(2018, 9, 30))  # a little over 8 years old

    assert "older" in reason(car, max_age=8)
    assert "newer" in reason(car, min_age=9)
    assert reason(car, min_age=8, max_age=9) is None


def test_mileage_limit_keeps_unknown_odometer():
    assert "mileage" in reason(make_car(odometer_miles=100_001), max_miles=100_000)
    assert reason(make_car(odometer_miles=100_000), max_miles=100_000) is None
    assert reason(make_car(odometer_miles=None), max_miles=100_000) is None


def test_makes_match_in_any_case():
    car = make_car(make="FORD")

    assert reason(car, include_makes=("ford",)) is None
    assert "make" in reason(car, include_makes=("Kia",))
    assert "make" in reason(car, exclude_makes=("Ford",))


@pytest.mark.parametrize("lot, where", [("12", "the BCA listing in lot 12"), (None, "the BCA listing")])
def test_a_repeat_says_which_auction_listing_is_used(lot, where):
    cars = [make_car(auction="BCA", lot_no=lot, event_date=TODAY),
            make_car(auction="BCA", event_date=TODAY + timedelta(days=3))]

    assert repeat_listings(cars, TODAY) == {1: f"Same registration listed again; {where} is used"}
