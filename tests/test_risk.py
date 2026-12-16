from datetime import date

from bidsmart.graph import Result
from bidsmart.risk import RiskNote, write_notes
from bidsmart.shortlist import Line
from tests.factories import make_car, make_mot


class FakeClaude:
    config = {"at_once": 3}

    def __init__(self, answer=None, fail_for=()):
        self.answer = answer or RiskNote(level="medium", summary="Corrosion noted.", check=["Underside"])
        self.fail_for, self.asked = fail_for, []

    def ask(self, system, user, answer):
        self.asked.append((system, user))
        return None if any(word in user for word in self.fail_for) else self.answer


def line(reg="AB18CDE", history=True, **car):
    tests = (make_mot(date(2025, 3, 4), miles=52_000, advisories=("Brake pipe corroded",)),)
    return Line(Result(make_car(reg=reg, **car), "scored", 100, mot=tests if history else ()))


def test_the_history_is_sent_and_the_registration_is_not():
    claude = FakeClaude()

    notes = write_notes([line(reg="SECRET1", location="Colchester", lot_no="12")], claude)

    sent = claude.asked[0][1]
    assert "Brake pipe corroded" in sent and "2025-03-04" in sent and "KUGA" in sent
    for private in ("SECRET1", "Colchester", "VAT"):
        assert private not in sent
    assert notes["SECRET1"].check == ["Underside"]


def test_a_car_with_no_history_gets_no_note_and_no_call():
    claude = FakeClaude()

    assert write_notes([line(history=False)], claude) == {}
    assert claude.asked == []


def test_one_missing_answer_does_not_stop_the_others():
    claude = FakeClaude(fail_for=("TRANSIT",))

    notes = write_notes([line("A", model="TRANSIT"), line("B"), line("C")], claude)

    assert sorted(notes) == ["B", "C"]


def test_a_long_answer_is_cut_to_what_fits_a_card():
    long = RiskNote(level="high", summary="word " * 60, check=["a", "b", "c", "d", "e"])

    note = write_notes([line()], FakeClaude(long))["AB18CDE"]

    assert len(note.summary.split()) == 30 and note.summary.endswith("…")
    assert note.check == ["a", "b", "c"]


def test_nothing_to_do_makes_no_calls():
    assert write_notes([], FakeClaude()) == {}


# --- counting is done for Claude, not by it ---

def described(*tests):
    claude = FakeClaude()
    write_notes([Line(Result(make_car(), "scored", 100, mot=tests))], claude)
    return claude.asked[0][1]


SPRING = "Nearside Rear Coil spring corroded  (5.3.1 (b) (i))"


def test_a_retest_belongs_to_the_same_visit():
    sent = described(
        make_mot(date(2023, 9, 21), miles=20_000),
        make_mot(date(2024, 9, 24), miles=23_000, passed=False, advisories=(SPRING,)),
        make_mot(date(2024, 10, 2), miles=23_100, advisories=(SPRING,)))

    assert "MOT visits: 2 (2023 to 2024)" in sent
    assert "Visits with a fail: 1 (2024)" in sent
    assert "Visits with nothing recorded: 1 (2023)" in sent
    assert "Recorded at more than one visit: nothing" in sent
    assert sent.count("Coil spring corroded") == 1
    assert "2024-09-24 failed, then passed on retest, 23,100 miles" in sent


def test_a_fault_seen_at_two_visits_is_listed_with_its_years():
    sent = described(
        make_mot(date(2024, 3, 1), advisories=(SPRING,)),
        make_mot(date(2025, 3, 1), advisories=("Offside Rear Coil spring corroded both sides (5.3.1 (b) (i))",)),
        make_mot(date(2026, 3, 1), advisories=("Rear Coil spring fractured or broken (5.3.1 (b) (i))",)))

    assert "Recorded at more than one visit:\n  Nearside Rear Coil spring corroded: 2024, 2025\n" in sent
    assert "Visits with nothing recorded: 0" in sent


def test_the_same_fault_at_front_and_rear_is_not_one_repeat():
    sent = described(
        make_mot(date(2024, 3, 1), advisories=("Front Brake disc worn (1.1.14 (a) (i))",)),
        make_mot(date(2025, 3, 1), advisories=("Rear Brake disc worn (1.1.14 (a) (i))",)))

    assert "Recorded at more than one visit: nothing" in sent


def test_bca_note_text_is_never_sent():
    claude = FakeClaude()

    write_notes([line(auction="BCA", notes=("NOTE-XYZ",))], claude)

    assert "NOTE-XYZ" not in str(vars(claude))
