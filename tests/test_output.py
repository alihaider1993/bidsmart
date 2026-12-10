from dataclasses import replace

import openpyxl

from bidsmart.autotrader import Price
from bidsmart.graph import Result
from bidsmart.money import Bid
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

    assert book.sheetnames == ["Shortlist", "Not graded", "Not shortlisted", "Unverified", "Dropped", "Notes"]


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
