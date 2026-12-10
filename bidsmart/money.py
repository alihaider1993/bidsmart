"""Maximum bid for a VAT-registered buyer.

The VAT working is an assumption until the customer's accountant confirms it.
"""
import math
from dataclasses import dataclass

VAT_RATE = 1.2
# Margin and Qualifying: VAT is only on the profit side. Commercial: VAT is added
# to the hammer price and to the sale.
MARGIN_MARKERS = ("Margin", "Qualifying")
VAT_MARKERS = (*MARGIN_MARKERS, "Commercial")


@dataclass(frozen=True)
class Settings:
    transport: int
    preparation: int
    discount: float
    max_bid_limit: int | None
    postcode: str
    min_bid: int


@dataclass(frozen=True)
class Bid:
    selling: int
    profit: int
    buyer_fee: int
    transport: int
    preparation: int
    max_bid: int | None  # None: nothing is left after profit and costs


def default_settings(rules: dict) -> Settings:
    defaults = rules["shortlist_defaults"]
    return Settings(**rules["settings"], max_bid_limit=defaults["max_bid_limit"],
                    min_bid=defaults["min_bid"])


def max_bid(median: int, vat: str, settings: Settings, rules: dict) -> Bid:
    if vat not in VAT_MARKERS:
        raise ValueError(f"Unknown VAT marker: {vat}")
    selling = round(median * (1 - settings.discount))
    profit = _band(rules["profit_bands"], selling)
    fee = _band(rules["buyer_fee_bands"], selling)
    needed = profit + fee + settings.transport + settings.preparation
    if vat in MARGIN_MARKERS:
        value = selling - VAT_RATE * needed
    else:
        value = selling / VAT_RATE - needed
    pounds = math.floor(round(value, 2))  # round first so 7339.9999 is 7340
    return Bid(selling, profit, fee, settings.transport, settings.preparation,
               pounds if pounds > 0 else None)


def _band(bands: list[list[int]], selling: int) -> int:
    return next(amount for start, amount in reversed(bands) if selling >= start)
