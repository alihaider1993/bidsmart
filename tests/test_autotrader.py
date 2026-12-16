from datetime import date
from urllib.parse import parse_qs, urlparse

import pytest

from bidsmart.autotrader import (
    Blocked, PageUnreadable, PriceSession, parse_adverts, search_changed, search_url, summarise)
from tests.factories import make_car

CORSA = make_car(make="VAUXHALL", model="CORSA", derivative="1.2 SE 5dr", engine="1.2L",
                 reg_date=date(2019, 3, 1), odometer_miles=40_000, fuel="Petrol", trans="Manual")


def block(name="Vauxhall Corsa", title="1.2 SE Euro 6 5dr", price="£7,490", miles="34,060",
          year="2019 (69 reg)", first=()):
    """Advert text laid out as AutoTrader's result cards are."""
    return "\n".join([
        *first, "Reserve online", "Loading...", "Loading...", "1/38", name,
        f"{title}, {price}", "", title, "", "SH + CARPLAY", "", "Lower price",
        f"{miles} miles", year, price, "Sheffield (66 miles)", "", "4.9"])


def summary(*blocks, car=CORSA):
    return summarise(parse_adverts(list(blocks)), car)


def query(car):
    url = urlparse(search_url(car, "SN1 2PE"))
    return url.path, {key: value[0] for key, value in parse_qs(url.query).items()}


# --- search address ---

def test_search_matches_the_car():
    path, params = query(CORSA)

    assert path == "/car-search"
    assert (params["make"], params["model"], params["postcode"]) == ("VAUXHALL", "CORSA", "SN1 2PE")
    assert (params["year-from"], params["year-to"]) == ("2018", "2020")
    assert (params["minimum-mileage"], params["maximum-mileage"]) == ("30000", "50000")
    assert (params["fuel-type"], params["transmission"]) == ("Petrol", "Manual")
    assert params["exclude-writeoff-categories"] == "on"


def test_pickup_is_searched_as_a_van():
    car = make_car(make="TOYOTA", model="HILUX DIESEL", body="4 Door Pick Up Body")

    path, params = query(car)

    assert (path, params["model"]) == ("/van-search", "HILUX")


@pytest.mark.parametrize("body, derivative, page", [
    (None, "Active D/Cab Pick Up 2.4 D-4D", "/van-search"),
    ("2 Door Chassis Cab", "2.0 Tdi", "/van-search"),
    ("5 Door CDV", "1.5 Kombi", "/van-search"),
    (None, "1.5 EcoBlue Limited Van", "/van-search"),
    ("5 Door Hatchback", "1.2 Advantage 5dr", "/car-search"),
    ("5 Door MPV", "2.0 Caravanner 5dr", "/car-search"),
])
def test_vans_are_recognised_from_body_or_derivative(body, derivative, page):
    assert query(make_car(body=body, derivative=derivative))[0] == page


@pytest.mark.parametrize("model, expected", [
    ("TRANSIT CONNECT 240 L2 DIESEL", "TRANSIT CONNECT"), ("208", "208"), ("3 SERIES", "3 SERIES"),
    ("YARIS HATCHBACK", "YARIS"), ("RAV4 ESTATE", "RAV4"), ("PROACE VERSO DIESEL ESTATE", "PROACE VERSO"),
    ("AYGO X-PRESSION VVT-I", "AYGO")])
def test_model_name_loses_only_the_extra_words(model, expected):
    assert query(make_car(model=model))[1]["model"] == expected


def test_manheim_fuel_and_gearbox_names_are_translated():
    params = query(make_car(fuel="Petrol/Hybrid", trans="Semi-Automatic"))[1]

    assert (params["fuel-type"], params["transmission"]) == ("Petrol Hybrid", "Automatic")


# --- reading adverts ---

def test_reads_price_year_and_miles():
    (advert,) = parse_adverts([block()])

    assert (advert.name, advert.price, advert.year, advert.miles) == ("Vauxhall Corsa", 7490, 2019, 34060)
    assert advert.sponsored is False


@pytest.mark.parametrize("marker", ["Ad", "You may also like"])
def test_paid_and_suggested_adverts_are_left_out(marker):
    assert summary(block(), block(price="£99,999", first=(marker,))).matches == 1


def test_monthly_finance_figure_is_not_the_price():
    text = block().replace("Lower price", "£199 per month")

    assert parse_adverts([text])[0].price == 7490


def test_plus_vat_price_has_vat_added():
    (advert,) = parse_adverts([block(price="£10,000 +VAT")])

    assert advert.price == 12000


def test_no_vat_price_is_used_as_shown():
    assert parse_adverts([block(price="£15,590 No VAT")])[0].price == 15590


@pytest.mark.parametrize("other", [
    block(name="Hyundai i10"), block(year="2016 (16 reg)"), block(miles="60,000")])
def test_adverts_for_a_different_car_are_left_out(other):
    assert summary(block(), other).matches == 1


def test_name_matches_despite_case_and_punctuation():
    car = make_car(make="MERCEDES-BENZ", model="C CLASS", derivative=None, engine=None,
                   reg_date=date(2019, 1, 1), odometer_miles=40_000)

    assert summary(block(name="Mercedes-Benz C Class"), car=car).matches == 1


# --- narrowing and summarising ---

def priced(*prices, **changes):
    return [block(price=f"£{price:,}", **changes) for price in prices]


def test_range_is_quartiles_and_median():
    result = summary(*priced(5000, 6000, 7000, 8000, 9000))

    assert (result.ok, result.low, result.median, result.high) == (True, 6000, 7000, 8000)
    assert (result.matches, result.low_confidence) == (5, False)


def test_under_five_matches_is_low_confidence():
    assert summary(*priced(5000, 6000, 7000, 8000)).low_confidence is True


def used(*blocks):
    return [advert.price for advert in summary(*blocks).comparables]


def test_only_the_five_closest_adverts_set_the_price():
    close = priced(7000, 7100, 7200, 7300, 7400)
    further = priced(20_000, 20_000, miles="49,000")

    result = summary(*further, *close)

    assert (result.matches, result.median) == (5, 7200)


def test_same_engine_comes_before_other_engines():
    other = priced(9500, title="1.4 SE 5dr", miles="40,000")
    same = priced(7000, 7000, 7000, 7000, 7000, miles="49,000")

    assert used(*other, *same) == [7000] * 5


@pytest.mark.parametrize("engine,title", [
    ("1.3L", "1.33 SE Euro 6 5dr"), ("1.2L", "1.25 SE Euro 6 5dr"), ("2.0L", "2 SE 2.0 5dr")])
def test_engine_sizes_written_to_two_places_still_match(engine, title):
    car = make_car(make="VAUXHALL", model="CORSA", derivative="SE 5dr", engine=engine,
                   reg_date=date(2019, 3, 1), odometer_miles=40_000)
    others = [block(title=f"{size} SE Euro 6 5dr", price="£9,000") for size in ("1.0", "1.6")]

    found = summary(*others, *[block(title=title, price="£7,000")] * 5, car=car)

    assert {advert.title for advert in found.comparables} == {title}


def test_then_closest_trim():
    other = priced(9000, title="1.2 Elite Nav 5dr", miles="40,000")
    same = priced(7000, 7000, 7000, 7000, 7000, miles="49,000")

    assert used(*other, *same) == [7000] * 5


def test_then_closest_year_then_mileage():
    wrong_year = priced(9000, year="2020 (20 reg)", miles="40,000")
    far = priced(8000, miles="48,000")
    near = priced(7000, 7001, 7002, 7003, 7004, miles="41,000")

    assert used(*wrong_year, *far, *near) == [7000, 7001, 7002, 7003, 7004]


def test_other_engines_and_trims_fill_the_five_when_needed():
    exact = priced(7000, 7100)
    others = priced(8000, 8100, 8200, title="1.4 Elite 5dr")

    assert summary(*exact, *others).matches == 5


def test_nothing_comparable_is_not_ok():
    result = summary(block(name="Hyundai i10"))

    assert (result.ok, result.median) == (False, None)


# --- searching ---

class Fake:
    def __init__(self, *answers):
        self.answers = list(answers)
        self.urls = []

    def __call__(self, url):
        self.urls.append(url)
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


def session(tmp_path, fetch):
    return PriceSession(tmp_path, "SN1 2PE", fetch=fetch, wait=lambda: None)


def test_second_search_for_same_car_uses_the_cache(tmp_path):
    fetch = Fake(priced(7000))

    session(tmp_path, fetch).price(CORSA)

    assert session(tmp_path, fetch).price(CORSA).median == 7000
    assert len(fetch.urls) == 1


def test_block_stops_all_later_searches(tmp_path):
    fetch = Fake(Blocked("CAPTCHA"))
    search = session(tmp_path, fetch)

    first = search.price(CORSA)
    second = search.price(make_car())

    assert (first.ok, second.ok, search.blocked) == (False, False, True)
    assert len(fetch.urls) == 1


def test_unreadable_page_is_reported_and_not_cached(tmp_path):
    fetch = Fake(PageUnreadable("layout"), priced(7000))
    search = session(tmp_path, fetch)

    assert search.price(CORSA).ok is False
    assert search.price(CORSA).ok is True


def test_empty_result_is_not_cached(tmp_path):
    fetch = Fake([], priced(7000))
    search = session(tmp_path, fetch)

    assert search.price(CORSA).ok is False
    assert search.price(CORSA).ok is True


@pytest.mark.parametrize("final, changed", [
    ("make=VAUXHALL&model=CORSA&searchId=abc", False),
    ("make=Vauxhall&model=Corsa", False),
    ("make=VAUXHALL&searchId=abc", True),
    ("searchId=abc", True),
])
def test_notices_when_autotrader_drops_the_model_from_the_search(final, changed):
    asked = search_url(CORSA, "SN1 2PE")

    assert search_changed(asked, "https://www.autotrader.co.uk/car-search?" + final) is changed


def test_model_is_searched_by_the_name_autotrader_uses():
    assert query(make_car(make="TOYOTA", model="RAV 4"))[1]["model"] == "RAV4"


def test_fresh_search_ignores_what_was_saved(tmp_path):
    fetch = Fake([block(name="Hyundai i10")], priced(7000))
    search = session(tmp_path, fetch)

    assert search.price(CORSA).ok is False
    assert search.price(CORSA, fresh=True).median == 7000


def test_fresh_search_still_stops_after_a_block(tmp_path):
    fetch = Fake(Blocked("CAPTCHA"))
    search = session(tmp_path, fetch)
    search.price(CORSA)

    assert search.price(CORSA, fresh=True).ok is False
    assert len(fetch.urls) == 1


# --- Claude's check of the adverts ---

def drops(*titles):
    """A check that says adverts with these titles are for another version."""
    return lambda car, adverts: [(a, "other version") for a in adverts if a.title in titles]


MIXED = [block(title="1.2 SE Euro 6 5dr", price="£7,000")] * 3 + [
    block(title="1.2 SRi Euro 6 5dr", price="£9,000")] * 3


def test_subtitle_is_read_from_the_advert():
    assert parse_adverts([block()])[0].subtitle == "SH + CARPLAY"


def test_comparing_keeps_the_price_and_records_what_the_check_would_give():
    price = summarise(parse_adverts(MIXED), CORSA, check=drops("1.2 SRi Euro 6 5dr"))

    assert (price.median, price.rules_median, price.checked_median) == (7000, 7000, 7000)
    price = summarise(parse_adverts(MIXED), CORSA, check=drops("1.2 SE Euro 6 5dr"))
    assert (price.median, price.checked_median) == (7000, 9000)
    assert {(a.title, why) for a, why in price.removed} == {("1.2 SE Euro 6 5dr", "other version")}


def test_using_the_check_prices_from_the_adverts_that_remain():
    price = summarise(parse_adverts(MIXED), CORSA, check=drops("1.2 SE Euro 6 5dr"), use=True)

    assert (price.median, price.rules_median, price.matches, price.low_confidence) == (
        9000, 7000, 3, True)


@pytest.mark.parametrize("titles,left", [
    (("1.2 SE Euro 6 5dr", "1.2 SRi Euro 6 5dr"), 0), (("1.2 SRi Euro 6 5dr",), 2)])
def test_fewer_than_three_adverts_left_cannot_set_a_price(titles, left):
    adverts = [*MIXED[:left], *MIXED[3:]] if left else MIXED

    price = summarise(parse_adverts(adverts), CORSA, check=drops(*titles), use=True)

    assert price.median == summarise(parse_adverts(adverts), CORSA).median
    assert (price.checked_median, price.used_check) == (None, False)
    assert len(price.removed) == len(adverts) - left


def test_a_check_with_no_answer_leaves_the_price_alone():
    price = summarise(parse_adverts(MIXED), CORSA, check=lambda car, adverts: None, use=True)

    assert (price.median, price.checked_median, price.rules_median) == (7000, None, None)


def test_the_session_passes_the_check_on(tmp_path):
    seen = PriceSession(tmp_path, "SN1 2PE", fetch=lambda url: MIXED, wait=lambda: None,
                        check=drops("1.2 SE Euro 6 5dr"), use_check=True)

    assert seen.price(CORSA).median == 9000


@pytest.mark.parametrize("model", ["A150", "A180 D", "A200"])
def test_bca_mercedes_names_are_searched_as_autotrader_has_them(model):
    params = query(make_car(make="MERCEDES-BENZ", model=model))[1]

    assert (params["make"], params["model"]) == ("Mercedes-Benz", "A Class")


def test_bca_hybrid_fuel_and_other_makes_with_a_numbered_models():
    params = query(make_car(make="AUDI", model="A3", fuel="Petrol/Electric"))[1]

    assert (params["model"], params["fuel-type"]) == ("A3", "Petrol Hybrid")
