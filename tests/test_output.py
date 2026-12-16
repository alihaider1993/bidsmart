from bidsmart.risk import RiskNote
from dataclasses import replace
from datetime import date

import openpyxl
import pytest

from bidsmart.autotrader import Price
from bidsmart.graph import Result
from bidsmart.money import Bid
from bidsmart.dvsa import MotTest
from bidsmart.output import write_excel, write_picks
from bidsmart.shortlist import Line, Shortlist
from tests.factories import make_car


def line(reg, selling=4000, **car):
    return Line(
        Result(make_car(reg=reg, vat="Margin", **car), "scored", 95, ["MOT due (-5)"], ["Check V5"]),
        price=Price(ok=True, low=3900, median=4200, high=4400, matches=3, low_confidence=True),
        bid=Bid(selling, 500, 300, 200, 300, 2320))


def write(tmp_path, cars=(), left_out=(), unverified=(), dropped=()):
    path = tmp_path / "shortlist.xlsx"
    write_excel(Shortlist(list(cars), list(left_out)), list(unverified), list(dropped), path)
    return openpyxl.load_workbook(path)


def rows(sheet):
    return [[cell for cell in row] for row in sheet.iter_rows(values_only=True)]


def test_has_the_expected_sheets(tmp_path):
    book = write(tmp_path)

    assert book.sheetnames == ["Shortlist", "Not graded", "Not shortlisted", "Unverified", "Dropped", "Notes"]


def test_shortlist_has_two_sections_and_the_bid(tmp_path):
    book = write(tmp_path, cars=[line("CHEAP"), line("DEARER", selling=8000)])

    sheet = rows(book["Shortlist"])
    first_column = [row[0] for row in sheet]
    header = sheet[0]
    assert "Max bid" in header and not any("Repair" in name for name in header)
    assert first_column.index("Under £5,000") < first_column.index("CHEAP") \
        < first_column.index("£5,000 and over") < first_column.index("DEARER")
    cheap = dict(zip(header, sheet[first_column.index("CHEAP")]))
    assert (cheap["Max bid"], cheap["Price confidence"]) == (2320, "Low")
    assert cheap["Points off"] == "MOT due (-5)"


def test_left_out_unverified_and_dropped_show_reasons(tmp_path):
    left = Line(Result(make_car(reg="LEFT"), "scored", 100), note="Over the price limit")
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


def test_grade_is_shown_just_before_the_max_bid(tmp_path):
    sheet = rows(write(tmp_path, cars=[line("U", grade=None)])["Shortlist"])

    at = sheet[0].index("Max bid")
    assert (sheet[0][at - 1], sheet[2][at - 1]) == ("Grade", "Not graded")


def test_ungraded_cars_have_their_own_sheet_marked_not_graded(tmp_path):
    path = tmp_path / "shortlist.xlsx"
    write_excel(Shortlist([], [], [line("U", grade=None)]), [], [], path)

    book = openpyxl.load_workbook(path)

    sheet = rows(book["Not graded"])
    row = dict(zip(sheet[0], sheet[1]))
    assert (row["Reg"], row["Grade"], row["Max bid"]) == ("U", "Not graded", 2320)
    assert "U" not in [r[0] for r in rows(book["Shortlist"])]


def test_unpriced_ungraded_car_has_a_blank_selling_price_and_a_note(tmp_path):
    unpriced = Line(Result(make_car(reg="U", grade=None), "ungraded", 100),
                    price=Price(ok=False, error="none"), note="Price missing: none")
    path = tmp_path / "shortlist.xlsx"
    write_excel(Shortlist([], [], [unpriced]), [], [], path)

    sheet = rows(openpyxl.load_workbook(path)["Not graded"])

    row = dict(zip(sheet[0], sheet[1]))
    assert (row["Selling price"], row["Max bid"], row["Price confidence"]) == (None, None, None)
    assert row["Note"] == "Price missing: none"


def test_every_car_list_has_mot_advisories_right_after_mot_fails(tmp_path):
    history = (MotTest(date(2025, 3, 4), True, 50_000, (),
                       defects=(("ADVISORY", "Front Brake pad(s) wearing thin (1.1.13)"),)),)
    car = line("A")
    car = replace(car, result=replace(car.result, mot=history))
    left = Line(Result(make_car(reg="L"), "scored", 100, mot=history), note="Over")
    drop = Result(make_car(reg="D"), "dropped", reasons=["Write-off"], mot=history)
    path = tmp_path / "shortlist.xlsx"
    write_excel(Shortlist([car], [left], [car]), [drop], [drop], path)

    book = openpyxl.load_workbook(path)

    for name in ("Shortlist", "Not graded", "Not shortlisted", "Unverified", "Dropped"):
        sheet = rows(book[name])
        at = sheet[0].index("MOT fails")
        assert sheet[0][at + 1] == "MOT advisories", name
        assert sheet[2 if name == "Shortlist" else 1][at + 1] == "2025: Brake pads wearing thin", name


def test_every_car_list_has_a_column_of_mot_fails(tmp_path):
    history = (MotTest(date(2025, 3, 4), False, 50_000, (),
                       defects=(("MAJOR", "Nearside Headlamp aim too high (4.1.2 (a))"),)),)
    car = line("A")
    car = replace(car, result=replace(car.result, mot=history))
    unpriced = Line(Result(make_car(reg="U", grade=None), "ungraded", 100, mot=history),
                    note="Price missing")
    left = Line(Result(make_car(reg="L"), "scored", 100, mot=history), note="Over")
    drop = Result(make_car(reg="D"), "dropped", reasons=["Write-off"], mot=history)
    path = tmp_path / "shortlist.xlsx"
    write_excel(Shortlist([car], [left], [unpriced]), [Result(make_car(reg="X"), "unverified")],
                [drop], path)

    book = openpyxl.load_workbook(path)

    for name, row_number, expected in (
        ("Shortlist", 2, "2025: Headlamp aim wrong"), ("Not graded", 1, "2025: Headlamp aim wrong"),
        ("Not shortlisted", 1, "2025: Headlamp aim wrong"), ("Dropped", 1, "2025: Headlamp aim wrong"),
        ("Unverified", 1, "No MOT history"),
    ):
        sheet = rows(book[name])
        assert dict(zip(sheet[0], sheet[row_number]))["MOT fails"] == expected, name


@pytest.mark.parametrize("trans, shown", [
    ("Manual", "Manual"), ("Automatic", "Automatic"), ("Semi-Automatic", "Automatic"), (None, None)])
def test_every_car_list_shows_the_gearbox_before_year_and_miles(tmp_path, trans, shown):
    drop = Result(make_car(reg="D", trans=trans), "dropped", reasons=["Write-off"])
    book = write(tmp_path, cars=[line("A", trans=trans)], dropped=[drop])

    for name, row_number in (("Shortlist", 2), ("Dropped", 1)):
        sheet = rows(book[name])
        at = sheet[0].index("Gearbox")
        assert sheet[0][at + 1:at + 3] == ["Year", "Miles"]
        assert sheet[row_number][at] == shown


def test_cells_are_compact_with_a_wide_advisories_column(tmp_path):
    book = write(tmp_path, cars=[line("A")])

    for name in ("Shortlist", "Not graded", "Not shortlisted", "Unverified", "Dropped"):
        sheet = book[name]
        widths = {cell.value: sheet.column_dimensions[cell.column_letter].width for cell in sheet[1]}
        assert widths["Year"] <= 7 and widths["Reg"] <= 11, name
        assert widths["MOT advisories"] >= 60, name
        assert all(cell.alignment.wrap_text and cell.alignment.vertical == "top"
                   for row in sheet.iter_rows() for cell in row), name


def test_every_car_list_has_mot_expiry_right_before_mot_fails(tmp_path):
    history = (MotTest(date(2026, 11, 2), True, 50_000, (), expires=date(2027, 11, 1)),)
    car = line("A")
    car = replace(car, result=replace(car.result, car=make_car(reg="A", mot_expiry=date(2026, 12, 1)),
                                      mot=history))
    left = Line(Result(make_car(reg="L", mot_expiry=date(2027, 3, 5)), "scored", 100), note="Over")
    drop = Result(make_car(reg="D", mot_expiry=None), "dropped", reasons=["Write-off"])
    path = tmp_path / "shortlist.xlsx"
    write_excel(Shortlist([car], [left], [car]), [drop], [drop], path)

    book = openpyxl.load_workbook(path)

    expected = {"Shortlist": (2, date(2027, 11, 1)), "Not graded": (1, date(2027, 11, 1)),
                "Not shortlisted": (1, date(2027, 3, 5)), "Unverified": (1, None), "Dropped": (1, None)}
    for name, (row, expiry) in expected.items():
        sheet = book[name]
        column = [cell.value for cell in sheet[1]].index("MOT fails")  # 1-based: the one before
        cell = sheet.cell(row + 1, column)
        assert sheet.cell(1, column).value == "MOT expiry", name
        assert (cell.value.date() if cell.value else None) == expiry, name
        assert expiry is None or cell.number_format == "dd/mm/yyyy", name


def test_notes_explain_miles_taken_from_the_mot(tmp_path):
    book = write(tmp_path)

    assert any("MOT reading" in str(cell.value) for cell in book["Notes"]["A"])


def test_every_car_list_shows_keepers_after_miles(tmp_path):
    car = line("A")
    car = replace(car, result=replace(car.result, car=make_car(reg="A", keepers=3)))
    left = Line(Result(make_car(reg="L", keepers=1), "scored", 100), note="Over")
    drop = Result(make_car(reg="D", keepers=None), "dropped", reasons=["Write-off"])
    path = tmp_path / "shortlist.xlsx"
    write_excel(Shortlist([car], [left], [car]), [drop], [drop], path)

    book = openpyxl.load_workbook(path)

    expected = {"Shortlist": (2, 3), "Not graded": (1, 3), "Not shortlisted": (1, 1),
                "Unverified": (1, None), "Dropped": (1, None)}
    for name, (row, keepers) in expected.items():
        sheet = rows(book[name])
        at = sheet[0].index("Miles") + 1
        assert (sheet[0][at], sheet[row][at]) == ("Keepers", keepers), name


def test_my_picks_file_lists_each_car_with_its_sale_and_stop_price(tmp_path):
    pick = {"card": {"sale": "2026-12-14", "reg": "AB13CDE", "name": "=TOYOTA AURIS", "year": 2013,
                     "miles": 57886, "grade": None, "lot": "12", "place": "Colchester",
                     "max_bid": 2710, "sell": 4270, "mot_expiry": "01/06/2027"},
            "time": "10:30", "in_calendar": True}
    path = tmp_path / "picks.xlsx"

    write_picks([pick], path)

    head, row = openpyxl.load_workbook(path).active.iter_rows(values_only=True)
    car = dict(zip(head, row))
    assert (car["Reg"], car["Sale time"], car["Max bid"], car["Grade"]) == (
        "AB13CDE", "10:30", 2710, "Not graded")
    assert car["Sale date"].date() == date(2026, 12, 14)
    assert openpyxl.load_workbook(path).active.cell(2, 4).data_type == "s"  # never a formula


def test_risk_checks_have_their_own_column(tmp_path):
    line = Line(Result(make_car(reg="AB13CDE"), "scored", 100))
    notes = {"AB13CDE": RiskNote(level="high", summary="Corrosion seen.", check=["Underside"])}
    path = tmp_path / "list.xlsx"

    write_excel(Shortlist([], [], [line]), [], [], path, notes=notes)

    head, row = list(openpyxl.load_workbook(path)["Not graded"].iter_rows(values_only=True))[:2]
    assert dict(zip(head, row))["Check before bidding"] == "High: Corrosion seen. Check: Underside"


def test_every_car_list_says_which_auction(tmp_path):
    drop = Result(make_car(reg="D", auction="BCA"), "dropped", reasons=["BCA says: non-runner"])

    book = write(tmp_path, cars=[line("A")], dropped=[drop])

    for name, reg, auction in (("Shortlist", "A", "Manheim"), ("Dropped", "D", "BCA")):
        sheet = rows(book[name])
        row = next(row for row in sheet if row[0] == reg)
        assert row[sheet[0].index("Auction")] == auction, name


@pytest.mark.parametrize("extra, auction", [({"auction": "BCA"}, "BCA"), ({}, "Manheim")])
def test_my_picks_file_says_which_auction(tmp_path, extra, auction):
    card = {"sale": None, "reg": "AB13CDE", "name": "A", "year": 2013, "miles": 1, "grade": 2,
            "lot": None, "place": None, "max_bid": 1, "sell": 2, "mot_expiry": None, **extra}
    path = tmp_path / "picks.xlsx"

    write_picks([{"card": card, "time": "", "in_calendar": False}], path)

    head, row = openpyxl.load_workbook(path).active.iter_rows(values_only=True)
    assert dict(zip(head, row))["Auction"] == auction
