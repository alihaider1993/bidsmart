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
