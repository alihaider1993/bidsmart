from dataclasses import replace
from datetime import date

import openpyxl

from bidsmart.autotrader import Price
from bidsmart.graph import Result
from bidsmart.money import Bid
from bidsmart.dvsa import MotTest
from bidsmart.output import write_excel
from bidsmart.shortlist import Line, Shortlist
from tests.factories import make_car


def line(reg, selling=4000, **car):
    return Line(
        Result(make_car(reg=reg, vat="Margin", **car), "scored", 95, ["MOT due (-5)"], ["Check V5"]),
        repairs=100,
        price=Price(ok=True, low=3900, median=4200, high=4400, matches=3, low_confidence=True),
        bid=Bid(selling, 500, 300, 100, 200, 300, 2320))


def write(tmp_path, cars=(), left_out=(), unverified=(), dropped=()):
    path = tmp_path / "shortlist.xlsx"
    write_excel(Shortlist(list(cars), list(left_out)), list(unverified), list(dropped), path)
    return openpyxl.load_workbook(path)


def rows(sheet):
    return [[cell for cell in row] for row in sheet.iter_rows(values_only=True)]


def test_has_the_expected_sheets(tmp_path):
    book = write(tmp_path)

    assert book.sheetnames == ["Shortlist", "Not graded", "Not shortlisted", "Unverified", "Dropped", "MOT faults", "Notes"]


def test_shortlist_has_two_sections_and_the_bid(tmp_path):
    book = write(tmp_path, cars=[line("CHEAP"), line("DEARER", selling=8000)])

    sheet = rows(book["Shortlist"])
    first_column = [row[0] for row in sheet]
    header = sheet[0]
    assert "Repairs (by grade)" in header and "Max bid" in header
    assert first_column.index("Under £5,000") < first_column.index("CHEAP") \
        < first_column.index("£5,000 and over") < first_column.index("DEARER")
    cheap = dict(zip(header, sheet[first_column.index("CHEAP")]))
    assert (cheap["Max bid"], cheap["Price confidence"]) == (2320, "Low")
    assert cheap["Points off"] == "MOT due (-5)"


def test_left_out_unverified_and_dropped_show_reasons(tmp_path):
    left = Line(Result(make_car(reg="LEFT"), "scored", 100), repairs=100, note="Over the price limit")
    unknown = Result(make_car(reg="UNKNOWN"), "unverified", reasons=["No vehicle grade"])
    drop = Result(make_car(reg="DROP"), "dropped", reasons=["Write-off marker"])

    book = write(tmp_path, left_out=[left], unverified=[unknown], dropped=[drop])

    for name, reg, reason in (("Not shortlisted", "LEFT", "Over the price limit"),
                              ("Unverified", "UNKNOWN", "No vehicle grade"),
                              ("Dropped", "DROP", "Write-off marker")):
        row = rows(book[name])[1]
        assert row[0] == reg and reason in row


def test_text_from_the_export_is_never_a_formula(tmp_path):
    book = write(tmp_path, cars=[line("A", derivative="=1+1", vendor="=HYPERLINK(1)")])

    cells = [cell for row in book["Shortlist"].iter_rows() for cell in row]
    assert all(cell.data_type != "f" for cell in cells)
    assert "=1+1" in [cell.value for cell in cells]


def test_notes_say_the_vat_working_is_unconfirmed(tmp_path):
    text = " ".join(str(row[0]) for row in rows(write(tmp_path)["Notes"]))

    assert "VAT" in text and "accountant" in text


def test_typed_price_is_marked_as_typed_in(tmp_path):
    typed = replace(line("A"), price=Price(ok=True, median=4200))

    sheet = rows(write(tmp_path, cars=[typed])["Shortlist"])

    assert dict(zip(sheet[0], sheet[2]))["Price confidence"] == "Typed in"


def test_ungraded_cars_have_their_own_sheet_marked_not_graded(tmp_path):
    path = tmp_path / "shortlist.xlsx"
    write_excel(Shortlist([], [], [line("U", grade=None)]), [], [], path)

    book = openpyxl.load_workbook(path)

    sheet = rows(book["Not graded"])
    row = dict(zip(sheet[0], sheet[1]))
    assert (row["Reg"], row["Grade"], row["Max bid"]) == ("U", "Not graded", 2320)
    assert "U" not in [r[0] for r in rows(book["Shortlist"])]


def test_unpriced_ungraded_car_has_a_blank_selling_price_and_a_note(tmp_path):
    unpriced = Line(Result(make_car(reg="U", grade=None), "ungraded", 100), repairs=500,
                    price=Price(ok=False, error="none"), note="Price missing: none")
    path = tmp_path / "shortlist.xlsx"
    write_excel(Shortlist([], [], [unpriced]), [], [], path)

    sheet = rows(openpyxl.load_workbook(path)["Not graded"])

    row = dict(zip(sheet[0], sheet[1]))
    assert (row["Selling price"], row["Max bid"], row["Price confidence"]) == (None, None, None)
    assert row["Note"] == "Price missing: none"


def mot(year, *defects, passed=False):
    return MotTest(date(year, 3, 4), passed, 50_000, (), defects=defects)


def faults(tmp_path, **lists):
    sheet = rows(write(tmp_path, **lists)["MOT faults"])
    return [dict(zip(sheet[0], row)) for row in sheet[1:]]


def test_mot_faults_are_listed_newest_first_with_their_year(tmp_path):
    car = line("A")
    history = (mot(2023, ("ADVISORY", "Tyre worn"), passed=True), mot(2024, passed=True),
               mot(2025, ("DANGEROUS", "Brake pipe leaking"), ("PRS", "Lamp not working")))
    car = replace(car, result=replace(car.result, mot=history))

    found = faults(tmp_path, cars=[car])

    assert [(row["Year"], row["Fault type"], row["Fault"]) for row in found] == [
        (2025, "Dangerous (fail)", "Brake pipe leaking"),
        (2025, "Fixed at the test", "Lamp not working"),
        (2023, "Advisory", "Tyre worn")]
    assert (found[0]["Reg"], found[0]["List"], found[0]["Test date"], found[0]["Result"]) == (
        "A", "Shortlist", "04/03/2025", "Fail")


def test_mot_faults_cover_every_list_and_say_when_there_are_none(tmp_path):
    left = Line(Result(make_car(reg="LEFT"), "scored", 100, mot=(mot(2025, passed=True),)), repairs=100)
    unknown = Result(make_car(reg="UNKNOWN"), "unverified")
    drop = Result(make_car(reg="DROP"), "dropped", mot=(mot(2024, ("MAJOR", "Exhaust leaking")),))

    found = faults(tmp_path, left_out=[left], unverified=[unknown], dropped=[drop])

    assert [(row["Reg"], row["List"], row["Fault"]) for row in found] == [
        ("LEFT", "Not shortlisted", "No faults recorded"),
        ("UNKNOWN", "Unverified", "No MOT history found"),
        ("DROP", "Dropped", "Exhaust leaking")]
