"""Read an auction export: Manheim UK search results here, BCA in bca.py."""
from datetime import date
from pathlib import Path
from zipfile import BadZipFile

import openpyxl
from openpyxl.utils.exceptions import InvalidFileException

from bidsmart import bca
from bidsmart.cells import NotAnExport, day, grade, missing_columns, number, text
from bidsmart.models import KM_TO_MILES, Car

REQUIRED = ("Reg No.", "Reg Date", "Manufacturer", "Model", "Odometer",
            "Odometer unit", "Odometer warranted", "Vehicle Grade", "VCar")


def load_export(path: Path, today: date | None = None) -> list[Car]:
    """The headings say which auction the file is from. today dates BCA's sales."""
    try:
        book = openpyxl.load_workbook(path, data_only=True)
    except (BadZipFile, InvalidFileException, KeyError) as error:
        raise NotAnExport("This file is not an Excel (.xlsx) workbook.") from error

    rows = list(book.active.iter_rows(values_only=True))
    if bca.is_bca(rows):
        return bca.read(rows, today or date.today())
    # Manheim: row 1 is a notice; the headings are split over rows 2 and 3.
    headers = [
        " ".join(str(part).strip() for part in pair if part)
        for pair in zip(*rows[1:3])
    ] if len(rows) >= 3 else []
    missing = [name for name in REQUIRED if name not in headers]
    if missing:
        raise missing_columns(missing)

    cars = []
    for row_number, row in enumerate(rows[3:], start=4):
        cells = {name: text(value) for name, value in zip(headers, row)}
        if any(cells.values()):
            try:
                cars.append(_car(cells))
            except (TypeError, ValueError) as error:
                raise NotAnExport(f"Could not read row {row_number}: {error}") from error
    return cars


def _car(cells: dict[str, str | None]) -> Car:
    reg, reg_date = cells.get("Reg No."), day(cells.get("Reg Date"))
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
        event_date=day(cells.get("Event date")),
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
        grade=grade(cells.get("Vehicle Grade")),
        mot_expiry=day(cells.get("MOT Expiry")),
        keepers=number(cells.get("Number of Keepers")),
        services=number(cells.get("Services")),
        last_service=cells.get("Date of last Service (odometer)"),
        vendor=cells.get("Vendor"),
    )


def _miles(reading: str | None, unit: str | None) -> int | None:
    value = number(reading)
    if value is None or unit == "Miles":
        return value
    return round(value * KM_TO_MILES) if unit == "Km" else None
