"""The Excel file the customer takes to the sale."""
from datetime import date
from pathlib import Path

from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Alignment, Font
from openpyxl.utils import get_column_letter

from bidsmart.dvsa import mot_expiry
from bidsmart.graph import Result
from bidsmart.motfails import advisory_summary, fail_summary
from bidsmart.ranking import load_money_rules
from bidsmart.risk import RiskNote
from bidsmart.shortlist import Line, Shortlist

CAR_HEADINGS = ["Reg", "Make", "Model", "Derivative", "Gearbox", "Year", "Miles", "Keepers", "Auction"]
SHORTLIST_HEADINGS = CAR_HEADINGS + [
    "Grade", "Max bid", "Selling price", "MOT expiry", "MOT fails", "MOT advisories", "Check before bidding",
    "AutoTrader low", "AutoTrader median", "AutoTrader high",
    "Adverts used", "Price confidence", "Note", "Score", "VAT", "Profit", "Buyer fee",
    "Transport", "Preparation", "Points off", "Check", "Colour",
    "Lot", "Location", "Sale date", "Vendor"]
MONEY_HEADINGS = {
    "Max bid", "Selling price", "AutoTrader low", "AutoTrader median", "AutoTrader high",
    "Profit", "Buyer fee", "Transport", "Preparation"}
# Column widths in characters; anything longer wraps. Unlisted columns get 9.
WIDTHS = {
    "Reg": 10, "Make": 11, "Model": 13, "Derivative": 24, "Gearbox": 10, "Year": 6, "Miles": 8, "Keepers": 8,
    "Max bid": 9, "MOT expiry": 11, "MOT fails": 34, "MOT advisories": 70, "Check before bidding": 50, "Why": 30, "Note": 24,
    "Points off": 30, "Check": 22, "AutoTrader median": 11, "Price confidence": 11,
    "Grade": 11, "VAT": 11, "Score": 6, "Lot": 6, "Colour": 9, "Location": 13,
    "Sale date": 11, "Vendor": 16}
WRAP = Alignment(wrap_text=True, vertical="top")
NOTES = [
    "VAT working is not yet confirmed. An accountant must check it before bids rely on it.",
    "Margin and Qualifying: max bid = selling price - 1.2 x (profit + costs).",
    "Commercial: max bid = selling price / 1.2 - profit - costs.",
    "Selling price = AutoTrader asking price less the discount. It is an estimate.",
    "No repair cost is taken off. Inspect the car and allow for repairs yourself.",
    "Price confidence is Low when fewer than 5 similar adverts were found.",
    "The shortlist gives places to cars selling under the lower price first, then to the rest.",
    "Not graded: the auction gave no grade. Such cars can be on the shortlist; check each before bidding.",
    "The Not graded sheet holds the ones without a place on the shortlist.",
    "Where the listing had no odometer, Miles is the last MOT reading (see Check). The car has likely done more.",
    "Check before bidding is written by Claude, an AI, from the MOT history only. It can be wrong.",
]


def write_excel(
    shortlist: Shortlist, unverified: list[Result], dropped: list[Result], path: Path,
    notes: dict[str, RiskNote] | None = None,
) -> None:
    checks = notes or {}
    book = Workbook()
    _shortlist_sheet(book.active, shortlist.cars, checks)
    _bid_sheet(book.create_sheet("Not graded"), shortlist.not_graded, checks)
    _table(book.create_sheet("Not shortlisted"),
           CAR_HEADINGS + ["Why", "Selling price", "MOT expiry", "MOT fails", "MOT advisories"],
           [_car(line.result) + [line.note, line.bid.selling if line.bid else None,
                                 *_mot(line.result)]
            for line in shortlist.left_out])
    for title, results in (("Unverified", unverified), ("Dropped", dropped)):
        _table(book.create_sheet(title), CAR_HEADINGS + ["Why", "MOT expiry", "MOT fails", "MOT advisories"],
               [_car(result) + ["; ".join(result.reasons), *_mot(result)]
                for result in results])
    about = book.create_sheet("Notes")
    for text in NOTES:
        about.append([text])
    about.column_dimensions["A"].width = 95
    path.parent.mkdir(parents=True, exist_ok=True)
    book.save(path)


def write_picks(picks: list[dict], path: Path) -> None:
    """My Picks, in the order they sell."""
    book = Workbook()
    sheet = book.active
    sheet.title = "My Picks"
    headings = ["Sale date", "Sale time", "Reg", "Car", "Year", "Miles", "Grade", "Lot",
                "Location", "Max bid", "Selling price", "MOT expiry", "Warning", "Auction"]
    _table(sheet, headings, [])
    for pick in picks:
        car, warning = pick["card"], pick.get("warning")
        stop = bool(warning and warning["stop"])
        _append(sheet, [
            date.fromisoformat(car["sale"]) if car["sale"] else None, pick["time"] or None,
            car["reg"], car["name"], car["year"], car["miles"], car["grade"] or "Not graded",
            car["lot"], car["place"], None if stop else car["max_bid"], car["sell"],
            car["mot_expiry"], warning["text"] if warning else None,
            car.get("auction", "Manheim")])
        for heading in ("Max bid", "Selling price"):
            sheet.cell(sheet.max_row, headings.index(heading) + 1).number_format = "£#,##0"
    sheet.column_dimensions["D"].width = 30
    sheet.column_dimensions[get_column_letter(headings.index("Warning") + 1)].width = 50
    book.save(path)


def _shortlist_sheet(sheet, lines: list[Line], checks: dict) -> None:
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
            _bid_row(sheet, line, checks)


def _bid_sheet(sheet, lines: list[Line], checks: dict) -> None:
    _table(sheet, SHORTLIST_HEADINGS, [])
    for line in lines:
        _bid_row(sheet, line, checks)


def _bid_row(sheet, line: Line, checks: dict) -> None:
    _append(sheet, _shortlist_row(line, checks.get(line.result.car.reg)))
    for column, heading in enumerate(SHORTLIST_HEADINGS, start=1):
        if heading in MONEY_HEADINGS:
            sheet.cell(sheet.max_row, column).number_format = "£#,##0"
    sheet.cell(sheet.max_row, SHORTLIST_HEADINGS.index("Max bid") + 1).font = Font(bold=True)


def _shortlist_row(line: Line, risk: RiskNote | None) -> list:
    """Price and bid cells are blank for a car that could not be priced."""
    result, car, price, bid = line.result, line.result.car, line.price, line.bid
    priced = price is not None and price.ok
    confidence = None
    if priced:
        confidence = "Typed in" if not price.matches else "Low" if price.low_confidence else "OK"
    return _car(result) + [
        car.grade or "Not graded", bid.max_bid if bid else None, bid.selling if bid else None, *_mot(result), _check_text(risk),
        price.low if priced else None, price.median if priced else None,
        price.high if priced else None, price.matches if priced else None,
        confidence, line.note, result.score, car.vat,
        bid.profit if bid else None, bid.buyer_fee if bid else None,
        bid.transport if bid else None, bid.preparation if bid else None,
        "; ".join(result.reasons), "; ".join(result.flags), car.colour, car.lot_no,
        car.location, f"{car.event_date:%d/%m/%Y}" if car.event_date else None, car.vendor]


def _check_text(risk: RiskNote | None) -> str | None:
    if risk is None:
        return None
    text = f"{risk.level.capitalize()}: {risk.summary}"
    return f"{text} Check: {'; '.join(risk.check)}" if risk.check else text


def _mot(result: Result) -> list:
    """The "MOT expiry", "MOT fails" and "MOT advisories" cells."""
    return [mot_expiry(result.car.mot_expiry, result.mot),
            fail_summary(result.mot), advisory_summary(result.mot)]


def _car(result: Result) -> list:
    car = result.car
    return [car.reg, car.make, car.model, car.derivative, car.gearbox, car.reg_date.year,
            car.odometer_miles, car.keepers, car.auction]


def _table(sheet, headings: list[str], rows: list[list]) -> None:
    _append(sheet, headings)
    for cell in sheet[1]:
        cell.font = Font(bold=True)
    sheet.freeze_panes = "B2"
    for number, heading in enumerate(headings, start=1):
        sheet.column_dimensions[get_column_letter(number)].width = WIDTHS.get(heading, 9)
    for row in rows:
        _append(sheet, row)


def _append(sheet, values: list) -> None:
    """Add a row, keeping text from the export or DVSA as text, never a formula."""
    sheet.append([ILLEGAL_CHARACTERS_RE.sub("", v) if isinstance(v, str) else v for v in values])
    for cell in sheet[sheet.max_row]:
        cell.alignment = WRAP
        if isinstance(cell.value, date):
            cell.number_format = "dd/mm/yyyy"
        if isinstance(cell.value, str):
            cell.data_type = "s"
