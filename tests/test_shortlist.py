from bidsmart.autotrader import Price
from bidsmart.graph import Result
from bidsmart.money import default_settings
from bidsmart.ranking import load_money_rules
from bidsmart.shortlist import add_not_graded, apply_typed_price, build_shortlist, reprice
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


def build(results, prices, **limits):
    return build_shortlist(results, prices, SETTINGS, RULES, **limits)


def regs(lines):
    return [line.result.car.reg for line in lines]


def test_priced_car_gets_a_max_bid_with_repairs_from_its_grade():
    shortlist = build([result("A", grade=4)], Prices())

    (line,) = shortlist.cars
    assert line.repairs == 500
    assert line.bid.selling == 7600
    assert line.bid.max_bid == 7600 - 1.2 * (800 + 500 + 400 + 200 + 300)


def test_stops_when_the_shortlist_is_full():
    prices = Prices()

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
    shortlist = build([result("CHEAP")], Prices(default=1700))

    assert shortlist.cars == []
    assert "not worth bidding" in shortlist.left_out[0].note.lower()


def test_price_missing_is_listed_with_the_reason():
    shortlist = build([result("A")], Prices(default=Price(ok=False, error="AutoTrader blocked the search")))

    assert "blocked" in shortlist.left_out[0].note
    assert shortlist.left_out[0].bid is None


def test_unknown_grade_or_vat_is_not_searched():
    prices = Prices()

    shortlist = build([result("NOGRADE", grade=7), result("NOVAT", vat=None)], prices)

    assert prices.searched == []
    assert ["grade" in shortlist.left_out[0].note, "VAT" in shortlist.left_out[1].note] == [True, True]


def test_under_5000_cars_come_first_keeping_their_order():
    prices = Prices(A=8000, B=4000, C=9000, D=3000)

    shortlist = build([result(reg) for reg in "ABCD"], prices)

    assert regs(shortlist.cars) == ["B", "D", "A", "C"]


def test_typed_price_gives_a_bid_even_above_the_limit():
    shortlist = build([result("A")], Prices(default=Price(ok=False, error="none")))

    line = reprice(shortlist.left_out[0], 12_000, SETTINGS, RULES)

    assert line.bid.selling == 11_400
    assert line.bid.max_bid > 0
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


def ungraded(reg):
    return Result(make_car(reg=reg, grade=None, vat="Margin"), "ungraded", 100)


def test_ungraded_cars_are_priced_as_grade_4_in_their_own_list():
    graded = build([result("A")], Prices())

    shortlist = add_not_graded(graded, [ungraded("U")], Prices(), SETTINGS, RULES)

    assert (regs(shortlist.cars), regs(shortlist.not_graded)) == (["A"], ["U"])
    assert shortlist.not_graded[0].repairs == RULES["repairs_by_grade"][4]


def test_ungraded_cars_have_their_own_limit_and_left_outs_are_listed():
    prices = Prices(DEAR=30_000)
    cars = [ungraded("DEAR")] + [ungraded(f"U{n}") for n in range(20)]

    shortlist = add_not_graded(build([], prices), cars, prices, SETTINGS, RULES)

    assert len(shortlist.not_graded) == RULES["ungraded"]["size"]
    assert regs(shortlist.left_out) == ["DEAR"]


def test_typed_price_keeps_an_ungraded_car_in_its_own_list():
    prices = Prices(default=Price(ok=False, error="none"))
    shortlist = add_not_graded(build([], prices), [ungraded("U")], prices, SETTINGS, RULES)

    updated = apply_typed_price(shortlist, "U", 6000, SETTINGS, RULES)

    assert (updated.cars, regs(updated.not_graded), updated.left_out) == ([], ["U"], [])
    again = apply_typed_price(updated, "U", 1500, SETTINGS, RULES)
    assert (again.not_graded, regs(again.left_out)) == ([], ["U"])
