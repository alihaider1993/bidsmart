"""Read a BCA auction export. Its CAP, Glass and Buy Now prices are never read."""
from datetime import date, datetime

from bidsmart.cells import NotAnExport, day, grade, missing_columns, number, text
from bidsmart.models import Car

REQUIRED = (
    "Start Date", "Sale Location", "Lot Number", "Registration Number", "Make", "Model",
    "Derivative", "Engine Size", "Body", "Colour", "Transmission", "Fuel", "Grade", "Mileage",
    "Registration Date", "Service History Present", "Number of Services", "Last Service Date",
    "MOT Expiry", "Declarations", "Additional Information", "VAT Type")
GEARBOXES = {
    "Manual Transmission": "Manual", "Automatic": "Automatic", "CVT": "Automatic",
    "CVT/Manual Mode": "Automatic", "Auto Clutch": "Automatic"}
NO_DATE = "01/01/0001"
FIRST_CAR_ROW = 4  # row 1 is the headings, rows 2 and 3 name the price columns


def is_bca(rows: list[tuple]) -> bool:
    headings = set(rows[0]) if rows else set()
    return {"Registration Number", "Declarations"} <= headings


def read(rows: list[tuple], today: date) -> list[Car]:
    headings = [str(name).strip() if name else "" for name in rows[0]]
    missing = [name for name in REQUIRED if name not in headings]
    if missing:
        raise missing_columns(missing)
    cars = []
    for row_number, row in enumerate(rows[FIRST_CAR_ROW - 1:], start=FIRST_CAR_ROW):
        cells = {name: text(value) for name, value in zip(headings, row) if name in REQUIRED}
        if any(cells.values()):
            try:
                cars.append(_car(cells, today))
            except (TypeError, ValueError) as error:
                raise NotAnExport(f"Could not read row {row_number}: {error}") from error
    return cars


def sale_day(value: str | None, today: date) -> date | None:
    """BCA writes the sale as "16/12 00:00", with no year: it is the year of the upload.

    Except a January sale in a file uploaded in December, which is next year's.
    """
    if not value:
        return None
    if value.count("/") == 2:  # Excel turned the cell into a date
        return day(value)
    sale = datetime.strptime(f"{value.split()[0]}/{today.year}", "%d/%m/%Y").date()
    if today.month == 12 and sale.month == 1:
        return sale.replace(year=today.year + 1)
    return sale


def _car(cells: dict[str, str | None], today: date) -> Car:
    reg, reg_date = cells.get("Registration Number"), day(cells.get("Registration Date"))
    if not reg or not reg_date:
        raise ValueError("no registration number or registration date")
    colour, gearbox, lot = cells.get("Colour"), cells.get("Transmission"), cells.get("Lot Number")
    history, vat = cells.get("Service History Present"), cells.get("VAT Type")
    last_service = cells.get("Last Service Date")
    return Car(
        auction="BCA",
        reg=reg.replace(" ", "").upper(),
        reg_date=reg_date,
        make=cells.get("Make") or "",
        model=cells.get("Model") or "",
        odometer_warranted=None,  # BCA does not say
        lot_no=None if lot == "0" else lot,
        location=cells.get("Sale Location"),
        event_date=sale_day(cells.get("Start Date"), today),
        derivative=cells.get("Derivative"),
        engine=cells.get("Engine Size"),
        body=cells.get("Body"),
        fuel=cells.get("Fuel"),
        trans=GEARBOXES.get(gearbox, gearbox),
        colour=colour.upper() if colour else None,
        odometer_miles=number(cells.get("Mileage")) or None,  # 0 means not known
        vat=vat.removeprefix("VAT ") if vat else None,
        grade=grade(cells.get("Grade")),
        mot_expiry=day(cells.get("MOT Expiry")),
        services=number(cells.get("Number of Services")),
        last_service=None if last_service == NO_DATE else last_service,
        service_history=bool(history) and history != "No",
        notes=_notes(cells.get("Declarations"), cells.get("Additional Information")),
    )


def _notes(*columns: str | None) -> tuple[str, ...]:
    return tuple(part.strip() for column in columns if column
                 for part in column.split(",") if part.strip())
