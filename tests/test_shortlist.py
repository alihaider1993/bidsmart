from bidsmart.autotrader import Price
from bidsmart.graph import Result
from bidsmart.money import default_settings
from bidsmart.ranking import load_money_rules
from bidsmart.shortlist import apply_typed_price, build_shortlist, reprice
from tests.factories import make_car

RULES = load_money_rules()
SETTINGS = default_settings(RULES)


def result(reg, **car):
    return Result(make_car(reg=reg, **{"vat": "Margin", **car}), "scored", 100)


def found(median):
    return Price(ok=True, low=median - 100, median=median, high=median + 100, matches=5)


class Prices:
    """Gives each reg its set price and records which were searched."""

    def __init__(self, default=8000, **by_reg):
        self.default, self.by_reg, self.searched = default, by_reg, []

    def __call__(self, car):
        self.searched.append(car.reg)
        price = self.by_reg.get(car.reg, self.default)
        return price if isinstance(price, Price) else found(price)


def build(results, prices, again=None, **limits):
    return build_shortlist(results, prices, again or prices, SETTINGS, RULES, **limits)


def regs(lines):
    return [line.result.car.reg for line in lines]


def test_priced_car_gets_a_max_bid_with_nothing_taken_off_for_its_grade():
    shortlist = build([result("A", grade=4)], Prices())

    (line,) = shortlist.cars
    assert line.bid.selling == 7600
    assert line.bid.max_bid == 7600 - 1.2 * (800 + 400 + 200 + 300)


def test_stops_when_the_shortlist_is_full_of_cheaper_cars():
    prices = Prices(default=4000)

    shortlist = build([result(f"R{n}") for n in range(10)], prices, size=3)

    assert (len(shortlist.cars), len(prices.searched)) == (3, 3)


def test_stops_after_the_search_limit():
    prices = Prices(default=Price(ok=False, error="No similar cars"))

    shortlist = build([result(f"R{n}") for n in range(10)], prices, max_searches=4)

    assert (len(prices.searched), len(shortlist.left_out), shortlist.cars) == (4, 4, [])


def test_car_over_the_price_limit_is_left_out_and_the_next_one_priced():
    shortlist = build([result("DEAR"), result("OK")], Prices(DEAR=30_000), size=1)

    assert regs(shortlist.cars) == ["OK"]
    assert "limit" in shortlist.left_out[0].note


def test_car_with_nothing_left_after_costs_is_not_worth_bidding():
    shortlist = build([result("CHEAP")], Prices(default=1500))

    assert shortlist.cars == []
    assert "not worth bidding" in shortlist.left_out[0].note.lower()


def test_price_missing_is_listed_with_the_reason():
    shortlist = build([result("A")], Prices(default=Price(ok=False, error="AutoTrader blocked the search")))

    assert "blocked" in shortlist.left_out[0].note
    assert shortlist.left_out[0].bid is None


def test_unknown_vat_is_not_searched():
    prices = Prices()

    shortlist = build([result("NOVAT", vat=None)], prices)

    assert prices.searched == []
    assert "VAT" in shortlist.left_out[0].note


def test_under_5000_cars_come_first_keeping_their_order():
    prices = Prices(A=8000, B=4000, C=9000, D=3000)

    shortlist = build([result(reg) for reg in "ABCD"], prices)

    assert regs(shortlist.cars) == ["B", "D", "A", "C"]


def test_typed_price_gives_a_bid_even_above_the_limit():
    shortlist = build([result("A")], Prices(default=Price(ok=False, error="none")))

    line = reprice(shortlist.left_out[0], 30_000, SETTINGS, RULES)

    assert line.bid.selling == 28_500
    assert line.bid.max_bid > SETTINGS.max_bid_limit
    assert line.note == "Price typed in"


def test_typed_price_moves_the_car_onto_the_shortlist_in_its_section():
    prices = Prices(A=8000, B=Price(ok=False, error="none"))
    shortlist = build([result("A"), result("B")], prices)

    updated = apply_typed_price(shortlist, "B", 4000, SETTINGS, RULES)

    assert regs(updated.cars) == ["B", "A"]
    assert updated.left_out == []
    assert (updated.cars[0].price.median, updated.cars[0].price.matches) == (4000, 0)


def test_typed_price_too_low_keeps_the_car_off_the_shortlist():
    shortlist = build([result("A")], Prices())

    updated = apply_typed_price(shortlist, "A", 1500, SETTINGS, RULES)

    assert updated.cars == []
    assert "not worth bidding" in updated.left_out[0].note


def test_keeps_searching_for_cheaper_cars_after_enough_dearer_ones():
    prices = Prices(A=8000, B=9000, C=4000, D=3000)

    shortlist = build([result(reg) for reg in "ABCDE"], prices, size=2)

    assert regs(shortlist.cars) == ["C", "D"]
    assert prices.searched == ["A", "B", "C", "D"]
    assert regs(shortlist.left_out) == ["A", "B"]
    assert shortlist.left_out[0].note == "Qualifies, but 2 others come first"


def test_max_bid_under_the_minimum_loses_the_place_to_the_next_car():
    prices = Prices(LOW=2000, EDGE=2695, U=2000)  # max bids 340, 1,000 (the minimum) and 340

    shortlist = build([result("LOW"), result("EDGE"), ungraded("U")], prices, size=1)

    assert regs(shortlist.cars) == ["EDGE"]
    assert shortlist.cars[0].bid.max_bid == 1000
    assert shortlist.left_out[0].note == "Max bid is under the £1,000 minimum"
    assert shortlist.not_graded[0].note == "Max bid is under the £1,000 minimum"


def test_dearer_cars_fill_the_places_cheaper_ones_do_not():
    shortlist = build([result(reg) for reg in "ABC"], Prices(A=8000, B=4000, C=9000), size=2)

    assert regs(shortlist.cars) == ["B", "A"]
    assert regs(shortlist.left_out) == ["C"]


def ungraded(reg, **car):
    return Result(make_car(reg=reg, **{"grade": None, "vat": "Margin", **car}), "ungraded", 85)


MISSING = Price(ok=False, error="No similar cars")


def test_not_graded_cars_compete_for_the_shortlist():
    prices = Prices(G=8000, U=4000, V=9000)

    shortlist = build([result("G"), ungraded("U"), ungraded("V")], prices, size=2)

    assert regs(shortlist.cars) == ["U", "G"]
    assert (regs(shortlist.not_graded), shortlist.left_out) == (["V"], [])


def test_not_graded_cars_are_all_searched_even_when_the_shortlist_is_full():
    prices = Prices(default=4000)

    shortlist = build([result("G"), result("H"), ungraded("U")], prices, size=1)

    assert prices.searched == ["G", "U"]
    assert (regs(shortlist.cars), regs(shortlist.not_graded)) == (["G"], ["U"])


def test_the_search_limit_counts_graded_cars_only():
    prices = Prices()

    build([ungraded("U"), result("G"), ungraded("V"), result("H")], prices, max_searches=1)

    assert prices.searched == ["U", "G", "V"]


def aside(results, first, second=None):
    """No shortlist places, to see how not-graded cars are listed."""
    return build(results, first, second, size=0)


def test_every_ungraded_car_is_searched_and_listed():
    prices = Prices()

    shortlist = aside([ungraded(f"U{n}") for n in range(60)], prices)

    assert (len(shortlist.not_graded), len(prices.searched)) == (60, 60)


def test_ungraded_car_with_no_price_is_searched_a_second_time():
    first, second = Prices(default=MISSING), Prices()

    shortlist = build([ungraded("U")], first, second)

    assert (first.searched, second.searched) == (["U"], ["U"])
    assert shortlist.cars[0].bid.selling == 7600


def test_a_priced_car_is_not_searched_again():
    second = Prices()

    build([ungraded("U")], Prices(), second)

    assert second.searched == []


def test_still_unpriced_car_stays_in_the_list_with_no_selling_price():
    (line,) = build([ungraded("U")], Prices(default=MISSING)).not_graded

    assert line.bid is None
    assert "No similar cars" in line.note


def test_dear_cheap_and_unknown_vat_cars_stay_listed_with_the_reason():
    cars = [ungraded("DEAR"), ungraded("CHEAP"), ungraded("NOVAT", vat=None), ungraded("OK")]

    shortlist = aside(cars, Prices(DEAR=30_000, CHEAP=1500))

    assert regs(shortlist.not_graded) == ["OK", "DEAR", "CHEAP", "NOVAT"]
    assert shortlist.left_out == []
    notes = {line.result.car.reg: line.note for line in shortlist.not_graded}
    assert "limit" in notes["DEAR"] and "VAT" in notes["NOVAT"] and notes["OK"] is None


def test_typed_price_keeps_an_unshortlisted_ungraded_car_in_its_own_list():
    shortlist = build([ungraded("U")], Prices(default=MISSING))

    for typed in (6000, 1500):
        updated = apply_typed_price(shortlist, "U", typed, SETTINGS, RULES)
        assert (updated.cars, regs(updated.not_graded), updated.left_out) == ([], ["U"], [])


def test_typed_price_on_a_shortlisted_ungraded_car():
    shortlist = build([ungraded("U")], Prices())

    kept = apply_typed_price(shortlist, "U", 6000, SETTINGS, RULES)
    removed = apply_typed_price(shortlist, "U", 1500, SETTINGS, RULES)

    assert (regs(kept.cars), kept.not_graded) == (["U"], [])
    assert (removed.cars, regs(removed.not_graded)) == ([], ["U"])


def test_limit_is_on_the_max_bid_not_the_selling_price():
    shortlist = build([result("KEPT"), result("OVER")], Prices(KEPT=24_000, OVER=26_000))

    (kept,), (over,) = shortlist.cars, shortlist.left_out
    assert kept.bid.selling > 20_000 >= kept.bid.max_bid
    assert over.bid.max_bid > 20_000
    assert over.note == "Max bid is over the £20,000 limit"


def test_by_default_a_hundred_cars_are_offered_from_a_big_export():
    prices = Prices(default=4000)

    shortlist = build([result(f"R{n}") for n in range(400)], prices)

    assert (len(shortlist.cars), len(prices.searched)) == (100, 100)


def test_by_default_the_search_limit_is_a_hundred_and_fifty_graded_cars():
    prices = Prices(default=Price(ok=False, error="No similar cars"))

    build([result(f"R{n}") for n in range(400)], prices)

    assert len(prices.searched) == 150
