from datetime import date

import pytest

from bidsmart.dvsa import MotTest
from bidsmart.motfails import WORDING, fail_summary, short_fault


def mot(year, *defects, month=3):
    return MotTest(date(year, month, 4), False, 50_000, (), defects=defects)


@pytest.mark.parametrize("text, short", [
    ("Nearside Front Tyre tread depth below requirements of 1.6mm (5.2.3 (e))", "Tyre tread below limit"),
    ("Nearside Front Outer Tyre has a cut in excess of the requirements deep enough to reach "
     "the ply or cords wall (5.2.3 (d) (i))", "Tyre cut to cords"),
    ("Offside Rear Tyre has ply or cords exposed (5.2.3 (d) (ii))", "Tyre cords exposed"),
    ("Tyre pressure monitoring system malfunctioning or obviously inoperative (5.2.3 (h))",
     "Tyre pressure warning fault"),
    ("Rear Brake pad(s) less than 1.5 mm thick inner (3.5.1g)", "Brake pads worn out"),
    ("Offside Rear Brake pipe excessively corroded main (3.6.B.2c)", "Brake pipe badly corroded"),
    ("Parking brake efficiency below requirements (1.4.2 (a) (i))", "Parking brake too weak"),
    ("Nearside Headlamp aim too high and too far to the right. (4.1.2 (a))", "Headlamp aim wrong"),
    ("Offside Front Position lamp not working (4.2.1 (a) (ii))", "Position lamp not working"),
    ("Windscreen wiper does not clear the windscreen effectively  (3.4 (b) (ii))",
     "Wiper not clearing screen"),
    ("Engine MIL inoperative or indicates a malfunction (8.2.2.2 (g))", "Engine warning light on"),
    ("Nearside Rear Coil spring fractured or broken (5.3.1 (b) (i))", "Suspension spring broken"),
    ("Nearside Front Anti-roll bar linkage ball joint excessively worn (5.3.4 (a) (i))",
     "Anti-roll bar linkage worn"),
])
def test_common_faults_become_a_short_phrase(text, short):
    assert short_fault(text) == short


def test_unknown_fault_keeps_its_first_five_words_without_position_or_reference():
    text = "Offside Rear Mudwing support bracket loose and likely to fall (9.9 (a))"

    assert short_fault(text) == "Mudwing support bracket loose and"


def test_every_phrase_is_five_words_or_fewer():
    assert all(len(short.split()) <= 5 for _, short in WORDING)


def test_only_fails_are_listed_one_line_per_year_newest_first_without_repeats():
    pads = "Front Brake pad(s) less than 1.5 mm thick (1.1.13 (a) (ii))"
    history = (
        mot(2023, ("MAJOR", "Nearside Headlamp aim too high (4.1.2 (a))"), ("ADVISORY", "Tyre worn")),
        mot(2025, ("DANGEROUS", "Nearside " + pads), ("MINOR", "Oil leak"), month=2),
        mot(2025, ("MAJOR", "Offside " + pads), ("PRS", "Horn not working"), month=6),
        mot(2026, ("ADVISORY", "Brake disc worn")),
    )

    assert fail_summary(history) == "2025: Brake pads worn out\n2023: Headlamp aim wrong"


def test_says_when_there_are_no_fails_or_no_history():
    assert fail_summary((mot(2025, ("ADVISORY", "Tyre worn")),)) == "None"
    assert fail_summary(()) == "No MOT history"
