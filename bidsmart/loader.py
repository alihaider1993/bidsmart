"""Read a Manheim UK search-results export."""
from datetime import date, datetime
from pathlib import Path
from zipfile import BadZipFile

import openpyxl
from openpyxl.utils.exceptions import InvalidFileException

from bidsmart.models import KM_TO_MILES, Car

REQUIRED = ("Reg No.", "Reg Date", "Manufacturer", "Model", "Odometer",
            "Odometer unit", "Odometer warranted", "Vehicle Grade", "VCar")


class NotAManheimExport(ValueError):
    """The file cannot be read as a Manheim export. The message is shown to the user."""


def load_export(path: Path) -> list[Car]:
    try:
        book = openpyxl.load_workbook(path, data_only=True)
    except (BadZipFile, InvalidFileException, KeyError) as error:
        raise NotAManheimExport("This file is not an Excel (.xlsx) workbook.") from error

    rows = list(book.active.iter_rows(values_only=True))
    # Row 1 is a notice; the headings are split over rows 2 and 3.
    headers = [
        " ".join(str(part).strip() for part in pair if part)
        for pair in zip(*rows[1:3])
    ] if len(rows) >= 3 else []
    missing = [name for name in REQUIRED if name not in headers]
    if missing:
        raise NotAManheimExport(
            "This does not look like a Manheim search export. Missing columns: "
            + ", ".join(missing)
        )

    cars = []
    for number, row in enumerate(rows[3:], start=4):
        cells = {name: _text(value) for name, value in zip(headers, row)}
        if any(cells.values()):
            try:
                cars.append(_car(cells))
            except (TypeError, ValueError) as error:
                raise NotAManheimExport(f"Could not read row {number}: {error}") from error
    return cars


def _car(cells: dict[str, str | None]) -> Car:
    reg, reg_date = cells.get("Reg No."), _date(cells.get("Reg Date"))
    if not reg or not reg_date:
        raise ValueError("no registration number or registration date")
    colour = cells.get("Colour (Trim)")
    return Car(
        reg=reg.replace(" ", "").upper(),
        reg_date=reg_date,
        make=cells.get("Manufacturer") or "",
        model=cells.get("Model") or "",
        odometer_warranted=cells.get("Odometer warranted") == "(Warranted)",
        lot_no=cells.get("Lot No"),
        location=cells.get("Location"),
        event_date=_date(cells.get("Event date")),
        derivative=cells.get("Derivative"),
        engine=cells.get("Engine"),
        body=cells.get("Body"),
        fuel=cells.get("Fuel"),
        trans=cells.get("Trans"),
        colour=colour.split("(")[0].strip().upper() if colour else None,
        odometer_miles=_miles(cells.get("Odometer"), cells.get("Odometer unit")),
        vat=cells.get("VAT"),
        v5=cells.get("V5"),
        vcar=cells.get("VCar"),
        grade=_grade(cells.get("Vehicle Grade")),
        mot_expiry=_date(cells.get("MOT Expiry")),
        keepers=_number(cells.get("Number of Keepers")),
        services=_number(cells.get("Services")),
        last_service=cells.get("Date of last Service (odometer)"),
        vendor=cells.get("Vendor"),
    )


def _text(value: object) -> str | None:
    if isinstance(value, datetime):
        return value.strftime("%d/%m/%Y")
    text = "" if value is None else str(value).strip()
    return None if text in ("", "-") else text


def _date(text: str | None) -> date | None:
    return datetime.strptime(text, "%d/%m/%Y").date() if text else None


def _number(text: str | None) -> int | None:
    return int(float(text.replace(",", ""))) if text else None


def _grade(text: str | None) -> int | None:
    """Manheim also writes words such as "Unclassified": that is no grade."""
    try:
        return _number(text)
    except ValueError:
        return None


def _miles(reading: str | None, unit: str | None) -> int | None:
    number = _number(reading)
    if number is None or unit == "Miles":
        return number
    return round(number * KM_TO_MILES) if unit == "Km" else None
