from datetime import date

from bidsmart.advert_check import Removal, Verdict, check_adverts
from bidsmart.autotrader import Advert
from tests.factories import make_car

CAR = make_car(reg="SECRET1", make="TOYOTA", model="AURIS", derivative="1.33 VVT-i TR 5dr",
               engine="1.3L", reg_date=date(2013, 3, 1), location="Colchester")


def advert(title, price=4000, subtitle=""):
    return Advert("Toyota Auris", title, price, 2013, 60_000, False, subtitle)


ADVERTS = [advert("1.33 TR 5dr", subtitle="ONE OWNER"), advert("1.6 TR 5dr", 5000)]


class FakeClaude:
    def __init__(self, *removals):
        self.verdict = Verdict(different=list(removals)) if removals != (None,) else None
        self.asked = []

    def ask(self, system, user, answer):
        self.asked.append(user)
        return self.verdict


def test_named_adverts_are_returned_with_their_reasons():
    claude = FakeClaude(Removal(number=2, reason="1.6 engine, ours is 1.33"))

    assert check_adverts(CAR, ADVERTS, claude) == [(ADVERTS[1], "1.6 engine, ours is 1.33")]

    sent = claude.asked[0]
    assert "1.33 VVT-i TR 5dr" in sent and "ONE OWNER" in sent
    assert "SECRET1" not in sent and "Colchester" not in sent


def test_numbers_that_were_not_offered_are_ignored():
    claude = FakeClaude(Removal(number=0, reason="x"), Removal(number=9, reason="y"),
                        Removal(number=2, reason="z"), Removal(number=2, reason="again"))

    assert check_adverts(CAR, ADVERTS, claude) == [(ADVERTS[1], "z")]


def test_no_answer_removes_nothing_and_says_it_was_not_checked():
    assert check_adverts(CAR, ADVERTS, FakeClaude(None)) is None


def test_no_adverts_means_no_call():
    claude = FakeClaude()

    assert check_adverts(CAR, [], claude) == []
    assert claude.asked == []


def test_bca_note_text_is_never_sent():
    claude = FakeClaude()
    car = make_car(auction="BCA", notes=("NOTE-XYZ",))

    check_adverts(car, ADVERTS, claude)

    assert "NOTE-XYZ" not in claude.asked[0]
