from datetime import date

import pytest

from bidsmart.graph import Result
from bidsmart.ranking import load_money_rules, rank, repair_amount
from tests.factories import TODAY, make_car

RULES = load_money_rules()


@pytest.mark.parametrize("grade, amount", [(1, 0), (2, 100), (3, 250), (4, 500), (5, 900)])
def test_repair_amount_by_grade(grade, amount):
    assert repair_amount(grade, RULES) == amount


@pytest.mark.parametrize("grade", [None, 0, 6])
def test_missing_or_unknown_grade_has_no_amount(grade):
    assert repair_amount(grade, RULES) is None


def result(reg, status="scored", score=100, **car):
    return Result(make_car(reg=reg, **car), status, score if status == "scored" else None)


def ranked(*results):
    return [r.car.reg for r in rank(list(results), TODAY, older_age=10)]


def test_only_scored_cars_are_ranked():
    assert ranked(result("DROP", "dropped"), result("OK"), result("UNKNOWN", "unverified"),
                  result("OUT", "filtered")) == ["OK"]


def test_higher_score_first():
    assert ranked(result("LOW", score=80), result("HIGH", score=95)) == ["HIGH", "LOW"]


def test_same_score_lower_grade_first():
    assert ranked(result("THREE", grade=3), result("ONE", grade=1)) == ["ONE", "THREE"]


def test_then_newer_first():
    assert ranked(result("OLD", reg_date=date(2017, 1, 1)),
                  result("NEW", reg_date=date(2022, 1, 1))) == ["NEW", "OLD"]


def test_then_fewer_miles_first():
    assert ranked(result("FAR", odometer_miles=80_000),
                  result("NEAR", odometer_miles=30_000)) == ["NEAR", "FAR"]


def old(reg, **changes):
    return result(reg, reg_date=date(2014, 1, 1), **changes)  # over 10 years


def mid(reg, **changes):
    return result(reg, reg_date=date(2019, 1, 1), **changes)  # 6 to 10 years


def test_age_groups_take_turns_older_first():
    assert ranked(mid("MID1"), mid("MID2", score=90), old("OLD1", score=80),
                  old("OLD2", score=70)) == ["OLD1", "MID1", "OLD2", "MID2"]


def test_remaining_group_follows_when_the_other_runs_out():
    assert ranked(old("OLD1"), mid("MID1"), mid("MID2", score=90),
                  mid("MID3", score=80)) == ["OLD1", "MID1", "MID2", "MID3"]


def test_default_shortlist_settings():
    assert RULES["shortlist_defaults"] == {
        "min_age": 6, "older_group_age": 10,
        "max_selling_price": 10000, "lower_section_below": 5000}


def test_ungraded_cars_are_ranked_separately():
    results = [Result(make_car(reg="GRADED"), "scored", 100),
               Result(make_car(reg="LOW", grade=None), "ungraded", 80),
               Result(make_car(reg="HIGH", grade=None), "ungraded", 100)]

    ranked = rank(results, TODAY, older_age=10, status="ungraded")

    assert [r.car.reg for r in ranked] == ["HIGH", "LOW"]
