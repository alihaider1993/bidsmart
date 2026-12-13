from datetime import date

from bidsmart.graph import Result
from bidsmart.ranking import load_money_rules, rank
from tests.factories import TODAY, make_car

RULES = load_money_rules()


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
        "size": 100, "max_searches": 150, "min_age": 6, "older_group_age": 10,
        "max_bid_limit": 20000, "min_bid": 1000, "lower_section_below": 5000}


def test_graded_and_not_graded_cars_are_ranked_together():
    results = [Result(make_car(reg="NONE", grade=None), "ungraded", 85),
               Result(make_car(reg="FOUR", grade=4), "scored", 85),
               Result(make_car(reg="BEST", grade=None), "ungraded", 90),
               Result(make_car(reg="DROP"), "dropped")]

    order = [r.car.reg for r in rank(results, TODAY, older_age=10)]

    assert order == ["BEST", "FOUR", "NONE"]  # on a tie, the graded car is first
