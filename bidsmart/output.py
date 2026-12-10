"""The Excel file the customer takes to the sale."""
from pathlib import Path

from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Font
from openpyxl.utils import get_column_letter

from bidsmart.graph import Result
from bidsmart.ranking import load_money_rules
from bidsmart.shortlist import Line, Shortlist

CAR_HEADINGS = ["Reg", "Make", "Model", "Derivative", "Year", "Miles"]
SHORTLIST_HEADINGS = CAR_HEADINGS + [
    "Max bid", "Selling price", "AutoTrader low", "AutoTrader median", "AutoTrader high",
    "Adverts used", "Price confidence", "Note", "Score", "Grade", "VAT", "Profit", "Buyer fee",
    "Repairs (by grade)", "Transport", "Preparation", "Points off", "Check", "Colour",
    "Lot", "Location", "Sale date", "Vendor"]
MOT_HEADINGS = ["Reg", "Make", "Model", "List", "Year", "Test date", "Result", "Mileage",
                "Fault type", "Fault"]
FAULT_TYPES = {
    "DANGEROUS": "Dangerous (fail)", "MAJOR": "Major (fail)", "FAIL": "Fail",
    "PRS": "Fixed at the test", "MINOR": "Minor", "ADVISORY": "Advisory",
    "USER ENTERED": "Tester's note"}
MONEY_HEADINGS = {
    "Max bid", "Selling price", "AutoTrader low", "AutoTrader median", "AutoTrader high",
    "Profit", "Buyer fee", "Repairs (by grade)", "Transport", "Preparation"}
NOTES = [
    "VAT working is not yet confirmed. An accountant must check it before bids rely on it.",
    "Margin and Qualifying: max bid = selling price - 1.2 x (profit + costs).",
    "Commercial: max bid = selling price / 1.2 - profit - costs.",
    "Selling price = AutoTrader asking price less the discount. It is an estimate.",
    "Repairs are a fixed amount by Manheim grade, not an inspection.",
    "Price confidence is Low when fewer than 5 similar adverts were found.",
    "Not graded: Manheim gave no grade, so repairs are assumed. Check each car before bidding.",
]


def write_excel(
    shortlist: Shortlist, unverified: list[Result], dropped: list[Result], path: Path
) -> None:
    book = Workbook()
    _shortlist_sheet(book.active, shortlist.cars)
    _bid_sheet(book.create_sheet("Not graded"), shortlist.not_graded)
    _table(book.create_sheet("Not shortlisted"),
           CAR_HEADINGS + ["Why", "Selling price"],
           [_car(line.result) + [line.note, line.bid.selling if line.bid else None]
            for line in shortlist.left_out])
    for title, results in (("Unverified", unverified), ("Dropped", dropped)):
        _table(book.create_sheet(title), CAR_HEADINGS + ["Why"],
               [_car(result) + ["; ".join(result.reasons)] for result in results])
    _mot_sheet(book.create_sheet("MOT faults"), [
        ("Shortlist", [line.result for line in shortlist.cars]),
        ("Not graded", [line.result for line in shortlist.not_graded]),
        ("Not shortlisted", [line.result for line in shortlist.left_out]),
        ("Unverified", unverified),
        ("Dropped", dropped)])
    notes = book.create_sheet("Notes")
    for text in NOTES:
        notes.append([text])
    notes.column_dimensions["A"].width = 95
    path.parent.mkdir(parents=True, exist_ok=True)
    book.save(path)


def _mot_sheet(sheet, lists: list[tuple[str, list[Result]]]) -> None:
    """Every MOT fault of every car in the file: one row each, newest test first."""
    _table(sheet, MOT_HEADINGS, [])
    for name, results in lists:
        for result in results:
            car = result.car
            for row in _fault_rows(result):
                _append(sheet, [car.reg, car.make, car.model, name, *row])
    sheet.column_dimensions[get_column_letter(len(MOT_HEADINGS))].width = 90
    sheet.auto_filter.ref = sheet.dimensions


def _fault_rows(result: Result) -> list[list]:
    """Year, date, result, mileage, type and text for each fault."""
    rows = [
        [test.date.year, f"{test.date:%d/%m/%Y}", "Pass" if test.passed else "Fail", test.miles,
         FAULT_TYPES.get(kind, kind.title()), text]
        for test in reversed(result.mot) for kind, text in test.defects]
    nothing = "No faults recorded" if result.mot else "No MOT history found"
    return rows or [[None, None, None, None, None, nothing]]


def _shortlist_sheet(sheet, lines: list[Line]) -> None:
    sheet.title = "Shortlist"
    lower = load_money_rules()["shortlist_defaults"]["lower_section_below"]
    _table(sheet, SHORTLIST_HEADINGS, [])
    for title, section in (
        (f"Under £{lower:,}", [line for line in lines if line.bid.selling < lower]),
        (f"£{lower:,} and over", [line for line in lines if line.bid.selling >= lower]),
    ):
        _append(sheet, [title])
        sheet.cell(sheet.max_row, 1).font = Font(bold=True)
        for line in section:
            _bid_row(sheet, line)


def _bid_sheet(sheet, lines: list[Line]) -> None:
    _table(sheet, SHORTLIST_HEADINGS, [])
    for line in lines:
        _bid_row(sheet, line)


def _bid_row(sheet, line: Line) -> None:
    _append(sheet, _shortlist_row(line))
    for column, heading in enumerate(SHORTLIST_HEADINGS, start=1):
        if heading in MONEY_HEADINGS:
            sheet.cell(sheet.max_row, column).number_format = "£#,##0"
    sheet.cell(sheet.max_row, SHORTLIST_HEADINGS.index("Max bid") + 1).font = Font(bold=True)


def _shortlist_row(line: Line) -> list:
    """Price and bid cells are blank for a car that could not be priced."""
    result, car, price, bid = line.result, line.result.car, line.price, line.bid
    priced = price is not None and price.ok
    confidence = None
    if priced:
        confidence = "Typed in" if not price.matches else "Low" if price.low_confidence else "OK"
    return _car(result) + [
        bid.max_bid if bid else None, bid.selling if bid else None,
        price.low if priced else None, price.median if priced else None,
        price.high if priced else None, price.matches if priced else None,
        confidence, line.note, result.score, car.grade or "Not graded", car.vat,
        bid.profit if bid else None, bid.buyer_fee if bid else None, line.repairs,
        bid.transport if bid else None, bid.preparation if bid else None,
        "; ".join(result.reasons), "; ".join(result.flags), car.colour, car.lot_no,
        car.location, f"{car.event_date:%d/%m/%Y}" if car.event_date else None, car.vendor]


def _car(result: Result) -> list:
    car = result.car
    return [car.reg, car.make, car.model, car.derivative, car.reg_date.year, car.odometer_miles]


def _table(sheet, headings: list[str], rows: list[list]) -> None:
    _append(sheet, headings)
    for cell in sheet[1]:
        cell.font = Font(bold=True)
    sheet.freeze_panes = "B2"
    for number, heading in enumerate(headings, start=1):
        wide = heading in ("Derivative", "Why", "Note", "Points off", "Check", "Fault")
        sheet.column_dimensions[get_column_letter(number)].width = 40 if wide else 14
    for row in rows:
        _append(sheet, row)


def _append(sheet, values: list) -> None:
    """Add a row, keeping text from the export or DVSA as text, never a formula."""
    sheet.append([ILLEGAL_CHARACTERS_RE.sub("", v) if isinstance(v, str) else v for v in values])
    for cell in sheet[sheet.max_row]:
        if isinstance(cell.value, str):
            cell.data_type = "s"
