from dataclasses import replace

import pytest

from bidsmart.money import default_settings, max_bid
from bidsmart.ranking import load_money_rules

RULES = load_money_rules()
SETTINGS = default_settings(RULES)


def test_default_settings():
    assert (SETTINGS.transport, SETTINGS.preparation, SETTINGS.discount) == (200, 300, 0.05)
    assert (SETTINGS.max_selling_price, SETTINGS.postcode) == (10000, "SN1 2PE")


@pytest.mark.parametrize("vat, expected", [("Margin", 7340), ("Qualifying", 7340), ("Commercial", 6116)])
def test_max_bid_by_vat_marker(vat, expected):
    bid = max_bid(10_000, 100, vat, SETTINGS, RULES)

    assert (bid.selling, bid.profit, bid.buyer_fee) == (9500, 800, 400)
    assert (bid.repairs, bid.transport, bid.preparation) == (100, 200, 300)
    assert bid.max_bid == expected


@pytest.mark.parametrize("selling, profit, fee", [
    (4999, 500, 300), (5000, 800, 400), (9999, 800, 400), (10_000, 1200, 400),
    (15_000, 1200, 400), (15_001, 1200, 500), (19_999, 1200, 500), (20_000, 2000, 500)])
def test_profit_and_fee_bands(selling, profit, fee):
    no_discount = replace(SETTINGS, discount=0)

    bid = max_bid(selling, 0, "Margin", no_discount, RULES)

    assert (bid.profit, bid.buyer_fee) == (profit, fee)


def test_nothing_left_after_costs_is_no_bid():
    assert max_bid(1800, 250, "Margin", SETTINGS, RULES).max_bid is None


@pytest.mark.parametrize("vat", [None, "Unknown"])
def test_unknown_vat_marker_is_an_error(vat):
    with pytest.raises(ValueError, match="VAT"):
        max_bid(10_000, 100, vat, SETTINGS, RULES)
