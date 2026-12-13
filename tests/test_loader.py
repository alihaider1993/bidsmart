from datetime import date

import openpyxl
import pytest

from bidsmart.loader import NotAManheimExport, load_export

HEADERS = [
    "Lot No", "Location", "Event date", "Manufacturer", "Model", "Derivative", "Engine",
    "Reg Date", "Reg No.", "Body", "Colour (Trim)", "Odometer", "Odometer unit",
    "Odometer warranted", "Fuel", "Trans", "VAT", "V5", "VCar", "Vehicle Grade",
    "MOT Expiry", "Number of Keepers", "Services",
    "Date of last Service (odometer)", "Vendor", "Number Of",
]

ROW = {
    "Lot No": "63", "Location": "Leeds", "Event date": "10/12/2026",
    "Manufacturer": "FORD", "Model": "KUGA", "Derivative": "2.0 TDCi Titanium 5dr", "Engine": "2.0L",
    "Reg Date": "30/09/2018", "Reg No.": "AB18CDE", "Body": "5 Door Estate",
    "Colour (Trim)": "GREY(BLACK)", "Odometer": "60,123", "Odometer unit": "Miles",
    "Odometer warranted": "(Warranted)", "Fuel": "Diesel", "Trans": "Manual",
    "VAT": "Margin", "V5": "With Manheim", "VCar": "No", "Vehicle Grade": "3",
    "MOT Expiry": "29/09/2027", "Number of Keepers": "2", "Services": "4",
    "Date of last Service (odometer)": "10/06/2025 (52,000)", "Vendor": "Arval",
    "Number Of": "2",
}


def export(tmp_path, *changes, headers=HEADERS):
    """A workbook shaped like Manheim's: notice row, two header rows, then cars."""
    book = openpyxl.Workbook()
    sheet = book.active
    sheet.append(["Please note: You can only download a maximum of 500 vehicles"])
    sheet.append(headers)
    sheet.append(["Keys" if name == "Number Of" else None for name in headers])
    for change in changes or [{}]:
        row = {**ROW, **change}
        sheet.append([row.get(name) for name in headers])
    path = tmp_path / "export.xlsx"
    book.save(path)
    return path


def test_reads_a_car_with_typed_values(tmp_path):
    (car,) = load_export(export(tmp_path))

    assert (car.reg, car.make, car.model) == ("AB18CDE", "FORD", "KUGA")
    assert car.reg_date == date(2018, 9, 30)
    assert car.event_date == date(2026, 12, 10)
    assert car.mot_expiry == date(2027, 9, 29)
    assert (car.odometer_miles, car.grade, car.keepers, car.services) == (60123, 3, 2, 4)
    assert car.odometer_warranted is True
    assert car.engine == "2.0L"
    assert (car.vat, car.v5, car.vcar) == ("Margin", "With Manheim", "No")


def test_every_row_becomes_one_car(tmp_path):
    cars = load_export(export(tmp_path, {}, {"Reg No.": "XY19ZZZ"}))

    assert [car.reg for car in cars] == ["AB18CDE", "XY19ZZZ"]


def test_blanks_and_dash_are_none(tmp_path):
    blank = {"Lot No": "", "Event date": "-", "Odometer": "", "Vehicle Grade": None,
             "MOT Expiry": "-", "Services": ""}

    (car,) = load_export(export(tmp_path, blank))

    assert car.lot_no is None
    assert car.event_date is None
    assert car.odometer_miles is None
    assert car.grade is None
    assert car.mot_expiry is None
    assert car.services is None


def test_km_is_converted_to_miles(tmp_path):
    (car,) = load_export(export(tmp_path, {"Odometer": "100,000", "Odometer unit": "Km"}))

    assert car.odometer_miles == 62137


def test_hours_reading_is_no_odometer(tmp_path):
    (car,) = load_export(export(tmp_path, {"Odometer": "4,200", "Odometer unit": "Hours"}))

    assert car.odometer_miles is None


def test_not_warranted_is_false(tmp_path):
    (car,) = load_export(export(tmp_path, {"Odometer warranted": "(Not Warranted)"}))

    assert car.odometer_warranted is False


def test_colour_drops_trim_and_is_upper_case(tmp_path):
    (car,) = load_export(export(tmp_path, {"Colour (Trim)": "Magnetic Grey(BLACK)"}))

    assert car.colour == "MAGNETIC GREY"


def test_missing_reg_column_is_not_an_export(tmp_path):
    headers = [name for name in HEADERS if name != "Reg No."]

    with pytest.raises(NotAManheimExport, match="Reg No."):
        load_export(export(tmp_path, headers=headers))


def test_file_that_is_not_a_workbook_is_not_an_export(tmp_path):
    path = tmp_path / "notes.xlsx"
    path.write_text("not a spreadsheet")

    with pytest.raises(NotAManheimExport):
        load_export(path)


def test_row_without_a_reg_is_reported_not_skipped(tmp_path):
    with pytest.raises(NotAManheimExport, match="row 5"):
        load_export(export(tmp_path, {}, {"Reg No.": ""}))


@pytest.mark.parametrize("grade", ["Unclassified", "U"])
def test_a_car_without_a_numbered_grade_loads_with_no_grade(tmp_path, grade):
    (car,) = load_export(export(tmp_path, {"Vehicle Grade": grade}))

    assert car.grade is None


def test_a_thousand_rows_load(tmp_path):
    rows = [{"Reg No.": f"AB{n:04d}", "Lot No": str(n)} for n in range(1000)]

    cars = load_export(export(tmp_path, *rows))

    assert (len(cars), cars[-1].lot_no) == (1000, "999")
