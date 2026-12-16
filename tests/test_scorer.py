from dataclasses import replace
from datetime import date, timedelta

import pytest

from bidsmart.scorer import load_rules, score_car, use_mot_mileage
from tests.factories import TODAY, make_car, make_dvla, make_dvsa, make_mot, make_mot as mot, yearly_tests

RULES = load_rules()


def assess(car=None, dvla=None, dvsa=None):
    return score_car(car or make_car(), dvla or make_dvla(), dvsa or make_dvsa(), TODAY, RULES)


def test_clean_car_scores_100():
    result = assess()

    assert (result.status, result.score, result.reasons, result.flags) == ("scored", 100, [], [])


# --- dropped ---

@pytest.mark.parametrize("marker", ["Yes CAT S", "Yes CAT N"])
def test_write_off_is_dropped(marker):
    result = assess(make_car(vcar=marker))

    assert result.status == "dropped"
    assert marker in result.reasons[0]


def test_export_marker_is_dropped():
    assert assess(dvla=make_dvla(marked_for_export=True)).status == "dropped"


def test_mot_mileage_going_down_is_dropped_and_shows_readings():
    tests = [mot(date(2025, 9, 20), 52_000), mot(date(2026, 9, 20), 50_999)]

    result = assess(dvsa=make_dvsa(tests))

    assert result.status == "dropped"
    assert "52,000" in result.reasons[0] and "50,999" in result.reasons[0]


def test_mot_mileage_down_1000_is_allowed():
    tests = [mot(date(2025, 9, 20), 52_000), mot(date(2026, 9, 20), 51_000)]

    assert assess(dvsa=make_dvsa(tests)).status == "scored"


def test_test_without_a_reading_is_not_a_drop():
    tests = [mot(date(2024, 9, 20), 45_000), mot(date(2025, 9, 20), None),
             mot(date(2026, 9, 20), 59_000)]

    assert assess(dvsa=make_dvsa(tests)).status == "scored"


def test_odometer_below_latest_mot_is_dropped():
    result = assess(make_car(odometer_miles=57_999))

    assert result.status == "dropped"
    assert "57,999" in result.reasons[0] and "59,000" in result.reasons[0]


def test_odometer_1000_below_latest_mot_is_allowed():
    assert assess(make_car(odometer_miles=58_000)).status == "scored"


def test_dropped_beats_unverified():
    assert assess(make_car(vcar="Yes CAT S", grade=None)).status == "dropped"


@pytest.mark.parametrize("changes, reason", [
    ({"dvla": make_dvla(ok=False, no_record=True, error="Vehicle not found by DVLA")},
     "Vehicle not found by DVLA"),
    ({"dvsa": make_dvsa([], ok=False, no_record=True, error="Vehicle not found by DVSA")},
     "Vehicle not found by DVSA"),
])
def test_car_with_no_dvla_or_dvsa_record_is_dropped(changes, reason):
    result = assess(**changes)

    assert (result.status, result.score) == ("dropped", None)
    assert reason in result.reasons


# --- unverified ---

@pytest.mark.parametrize("changes", [
    {"car": make_car(odometer_miles=None)},
    {"dvla": make_dvla(ok=False, error="DVLA is busy or unavailable (HTTP 503)")},
    {"dvsa": make_dvsa([], ok=False, error="DVSA could not be reached (ConnectError)")},
])
def test_missing_information_is_unverified(changes):
    result = assess(**changes)

    assert (result.status, result.score) == ("unverified", None)
    assert result.reasons


# --- flags ---

def test_colour_mismatch_and_missing_v5_are_flagged_not_dropped():
    result = assess(make_car(v5="None"), dvla=make_dvla(colour="RED"))

    assert (result.status, result.score) == ("scored", 100)
    assert len(result.flags) == 2


def test_paint_name_matching_dvla_colour_is_not_flagged():
    assert assess(make_car(colour="MAGNETIC GREY")).flags == []


def test_sale_today_is_flagged():
    assert "today" in assess(make_car(event_date=TODAY)).flags[0].lower()


# --- points ---

def test_new_car_with_no_mot_loses_nothing():
    car = make_car(reg_date=date(2024, 7, 31), mot_expiry=None, odometer_miles=20_000)

    assert assess(car, dvsa=make_dvsa([])).score == 100


def test_old_car_with_no_mot_history_loses_for_the_gap():
    assert assess(dvsa=make_dvsa([])).score == 90


@pytest.mark.parametrize("grade, score", [(3, 100), (4, 85), (5, 75)])
def test_grade(grade, score):
    assert assess(make_car(grade=grade)).score == score


def test_two_fails_in_three_years():
    fails = [mot(date(2025, 9, 19), 52_000, passed=False),
             mot(date(2026, 9, 19), 59_000, passed=False)]

    assert assess(dvsa=make_dvsa(yearly_tests() + fails)).score == 85


def test_fail_fixed_on_site_does_not_count():
    fails = [mot(date(2025, 9, 19), 52_000, passed=False),
             mot(date(2026, 9, 19), 59_000, passed=False, fixed_on_site=True)]

    assert assess(dvsa=make_dvsa(yearly_tests() + fails)).score == 100


def test_fails_older_than_three_years_do_not_count():
    fails = [mot(date(2021, 9, 19), 22_000, passed=False),
             mot(date(2022, 9, 19), 30_000, passed=False)]

    assert assess(dvsa=make_dvsa(yearly_tests() + fails)).score == 100


@pytest.mark.parametrize("repeated, score", [(1, 90), (2, 80), (3, 80)])
def test_advisory_repeated_across_years(repeated, score):
    texts = ["Brake pipe corroded", "Tyre worn", "Exhaust blowing"][:repeated]
    tests = yearly_tests()
    tests[-2:] = [mot(date(2025, 9, 20), 52_000, advisories=texts),
                  mot(date(2026, 9, 20), 59_000, advisories=texts)]

    assert assess(dvsa=make_dvsa(tests)).score == score


def repeated_advisory(text):
    tests = yearly_tests()
    tests[-2:] = [mot(date(2025, 9, 20), 52_000, advisories=[text]),
                  mot(date(2026, 9, 20), 59_000, advisories=[text])]
    return assess(dvsa=make_dvsa(tests))


@pytest.mark.parametrize("note", [
    "Nearside Rear Child Seat fitted not allowing full inspection of adult belt",
    "baby seat in rear with items no belt check",
    "Front Items removed from driver's view prior to test",
    "undertrays fitted",
    "Under-trays fitted obscuring some underside components",
    "Engine covers fitted obscuring some components in the engine bay",
    "Under body covering fitted, restricting inspection of some components",
    "testable items covered by under trays",
    "COVID-19 6 MONTH EXTENSION",
    "Vehicles internal headlight adjuster altered to recheck lights",
])
def test_repeated_note_that_is_not_a_fault_is_ignored(note):
    assert repeated_advisory(note).score == 100


@pytest.mark.parametrize("fault", [
    "Nearside Rear Nail in tyre",
    "Engine undertray insecure",
    "exhaust corroded",
    "Offside Rear Brake pipe corroded, covered in grease or other material (1.1.11 (c))",
])
def test_repeated_fault_still_counts(fault):
    assert repeated_advisory(fault).score == 90


def test_gap_between_tests():
    tests = [t for t in yearly_tests() if t.date.year != 2024]  # 24 months without one

    assert assess(dvsa=make_dvsa(tests)).score == 90


def test_no_test_for_a_long_time_is_a_gap():
    assert assess(dvsa=make_dvsa(yearly_tests()[:4])).score == 90  # last test Sept 2024


def test_covid_extension_is_not_a_gap():
    car = make_car(reg_date=date(2016, 6, 12))
    tests = [mot(date(2018, 6, 12)), mot(date(2019, 6, 12)), mot(date(2020, 12, 21))]
    tests += [mot(date(year, 12, 10)) for year in range(2021, 2027)]

    assert assess(car, dvsa=make_dvsa(tests)).score == 100


def test_odometer_not_warranted():
    assert assess(make_car(odometer_warranted=False)).score == 90


@pytest.mark.parametrize("services", [None, 0])
def test_no_service_history(services):
    assert assess(make_car(services=services)).score == 90


def test_high_annual_mileage():
    assert assess(make_car(odometer_miles=130_000)).score == 90


@pytest.mark.parametrize("keepers, score", [(3, 100), (4, 95), (6, 85)])
def test_keepers_over_three(keepers, score):
    assert assess(make_car(keepers=keepers)).score == score


@pytest.mark.parametrize("days, score", [(-1, 95), (30, 95), (31, 100)])
def test_mot_due_soon(days, score):
    assert assess(make_car(mot_expiry=TODAY + timedelta(days=days))).score == score


@pytest.mark.parametrize("days, wording", [(-1, "MOT expired"), (0, "MOT due"), (10, "MOT due")])
def test_expired_mot_is_not_described_as_due(days, wording):
    (reason,) = assess(make_car(mot_expiry=TODAY + timedelta(days=days))).reasons

    assert reason.startswith(wording)


def test_points_add_up_with_a_reason_each():
    result = assess(make_car(grade=5, keepers=4, services=None))

    assert result.score == 60
    assert len(result.reasons) == 3


def test_car_with_only_the_grade_missing_is_ungraded_and_still_scored():
    result = assess(make_car(grade=None, keepers=4))

    assert (result.status, result.score) == ("ungraded", 80)
    assert "Not graded: scored as grade 4 (-15)" in result.reasons


def test_ungraded_car_with_no_mileage_stays_unverified_and_says_both():
    result = assess(make_car(grade=None, odometer_miles=None))

    assert result.status == "unverified"
    assert len(result.reasons) == 2


def test_repeated_advisory_is_described_in_a_few_words():
    text = "Nearside Front Brake pad(s) wearing thin (1.1.13 (a) (ii))"
    tests = yearly_tests()
    tests[-2:] = [replace(test, advisories=(text,)) for test in tests[-2:]]

    result = assess(dvsa=make_dvsa(tests))

    assert "Repeated advisory: Brake pads wearing thin (-10)" in result.reasons


def test_mot_renewed_since_the_export_is_not_counted_as_due():
    tests = yearly_tests()
    tests[-1] = replace(tests[-1], expires=date(2027, 9, 19))

    result = assess(car=make_car(mot_expiry=date(2026, 12, 20)), dvsa=make_dvsa(tests))

    assert not any(reason.startswith(("MOT due", "MOT expired")) for reason in result.reasons)


def blank(**changes):
    return make_car(grade=None, odometer_miles=None, **changes)


def test_no_odometer_takes_the_miles_from_the_last_mot():
    car, notes = use_mot_mileage(blank(), make_dvla(), make_dvsa())

    assert car.odometer_miles == 59_000
    assert notes == ["Miles are from the MOT on 20/09/2026, not the listing"]
    assert assess(car=car).status == "ungraded"


def test_a_graded_car_with_no_odometer_is_scored_on_the_mot_miles():
    car, notes = use_mot_mileage(make_car(odometer_miles=None), make_dvla(), make_dvsa())

    assert (car.odometer_miles, len(notes)) == (59_000, 1)
    assert assess(car=car).status == "scored"


def test_a_later_mot_without_a_reading_is_passed_over():
    tests = yearly_tests() + [make_mot(date(2026, 10, 1))]

    car, _ = use_mot_mileage(blank(), make_dvla(), make_dvsa(tests))

    assert car.odometer_miles == 59_000


@pytest.mark.parametrize("car, dvla, dvsa", [
    (make_car(grade=None), make_dvla(), make_dvsa()),                   # listing has miles
    (blank(), make_dvla(ok=False), make_dvsa()),                        # DVLA could not confirm
    (blank(), make_dvla(), make_dvsa(ok=False, tests=[])),              # DVSA could not confirm
    (blank(), make_dvla(), make_dvsa([])),                              # no MOT history
    (blank(), make_dvla(), make_dvsa([make_mot(date(2026, 9, 20))])),   # history has no reading
])
def test_otherwise_the_listing_is_left_as_it_is(car, dvla, dvsa):
    assert use_mot_mileage(car, dvla, dvsa) == (car, [])


# --- BCA ---

def bca_car(*notes, **changes):
    values = dict(auction="BCA", v5=None, vcar=None, keepers=None, odometer_warranted=None, notes=notes)
    return make_car(**{**values, **changes})


@pytest.mark.parametrize("note", [
    "Salvaged Vehicle", "Serious Accident Damage", "NON RUNNER - Dash Lights up",
    "No Guarantee Only Faults", "Non Runner - Engine Seized", "Fault - NO CAT CONVERTER"])
def test_a_serious_bca_note_drops_the_car(note):
    result = assess(bca_car(note))

    assert result.status == "dropped"
    assert result.reasons[0].startswith("BCA says: ")


@pytest.mark.parametrize("note", [
    "DVSA Discrepancy", "Mileage Incorrect - Vosa shows discrepancies", "Miles - Unknown",
    "Interior Odour - Smoke", "NO V5 - buyer to apply"])
def test_a_minor_bca_note_is_flagged_and_loses_nothing(note):
    result = assess(bca_car(note))

    assert (result.status, result.score, result.flags) == ("scored", 100, [f"BCA: {note}"])


def test_what_bca_does_not_say_costs_nothing_and_flags_nothing():
    result = assess(bca_car())

    assert (result.score, result.reasons, result.flags) == (100, [], [])


@pytest.mark.parametrize("history, score", [(True, 100), (False, 90)])
def test_history_without_a_count_is_still_history(history, score):
    assert assess(bca_car(services=0, service_history=history)).score == score


def test_a_manheim_car_not_warranted_still_loses_points():
    assert assess(make_car(odometer_warranted=False)).score == 90


@pytest.mark.parametrize("note", ["Will not start", "Won't Start", "Non Starter", "Does not start"])
def test_a_car_that_will_not_start_is_dropped(note):
    assert assess(bca_car(note)).status == "dropped"
