from datetime import date

import pytest

from bidsmart.dvsa import MotTest
from bidsmart.motfails import (
    ADVISORY_WORDING, WORDING, advisory_summary, fail_summary, short_advisory, short_fault)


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


@pytest.mark.parametrize("text, short", [
    ("Nearside Front Tyre worn close to legal limit/worn on edge  (5.2.3 (e))", "Tyre close to legal limit"),
    ("Front Brake disc worn, pitted or scored, but not seriously weakened (1.1.14 (a) (ii))",
     "Brake disc worn or pitted"),
    ("Front Brake pad(s) wearing thin (1.1.13 (a) (ii))", "Brake pads wearing thin"),
    ("Offside Rear Tyre slightly damaged/cracking or perishing (5.2.3 (d) (ii))", "Tyre cracked or damaged"),
    ("Rear Brake pipe corroded, covered in grease or other material (1.1.11 (c))", "Brake pipe corroding"),
    ("Nearside Front Coil spring corroded (5.3.1 (b) (i))", "Suspension spring corroded"),
    ("Windscreen damaged but not adversely affecting driver's view (3.2 (a) (i))", "Windscreen slightly damaged"),
    ("Oil leak, but not excessive (8.4.1 (a) (i))", "Slight oil leak"),
])
def test_common_advisories_become_a_short_phrase(text, short):
    assert short_advisory(text) == short


def test_every_advisory_phrase_is_five_words_or_fewer():
    assert all(len(short.split()) <= 5 for _, short in ADVISORY_WORDING)


def test_advisories_and_minor_faults_are_listed_by_year_without_non_fault_notes():
    history = (
        mot(2024, ("ADVISORY", "Front Brake pad(s) wearing thin (1.1.13 (a) (ii))")),
        mot(2025, ("MINOR", "Oil leak, but not excessive (8.4.1 (a) (i))"),
            ("ADVISORY", "Child Seat fitted not allowing full inspection of adult belt"),
            ("MAJOR", "Nearside Headlamp aim too high (4.1.2 (a))")),
    )

    assert advisory_summary(history) == "2025: Slight oil leak\n2024: Brake pads wearing thin"
    assert advisory_summary((mot(2025),)) == "None"
    assert advisory_summary(()) == "No MOT history"


ADVICE = ("Front Brake pad(s) wearing thin (1)", "Front Brake disc worn, pitted or scored (1)",
          "Rear Tyre worn close to legal limit (1)", "Oil leak, but not excessive (1)",
          "Windscreen damaged but not adversely affecting (1)")


def test_advisories_are_cut_to_twenty_words_keeping_the_newest():
    history = tuple(mot(year, *(("ADVISORY", text) for text in ADVICE)) for year in (2023, 2024, 2025))

    summary = advisory_summary(history)

    assert summary.startswith("2025: Brake pads wearing thin, Brake disc worn or pitted")
    assert summary.endswith(" …")
    assert len(summary.removesuffix(" …").split()) <= 20
    assert "2023" not in summary


def test_short_advisories_are_not_marked_as_cut():
    assert not advisory_summary((mot(2025, ("ADVISORY", ADVICE[0])),)).endswith("…")
