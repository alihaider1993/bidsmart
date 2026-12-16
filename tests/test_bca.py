from datetime import date

import openpyxl
import pytest

from bidsmart.bca import sale_day
from bidsmart.loader import NotAnExport, load_export

TODAY = date(2026, 12, 14)

ROW = {
    "Start Date": "16/12 00:00", "Sale Location": "Walsall", "Lot Number": "U123AB",
    "Registration Number": "DE67 XYZ", "Make": "HONDA", "Model": "JAZZ",
    "Derivative": "I-VTEC 102 EX", "Engine Size": "1.3", "Body": "Hatchback", "Colour": "BLUE",
    "Transmission": "CVT", "Fuel": "Petrol", "Grade": "1", "Mileage": "38,354",
    "Registration Date": "19/01/2018", "Service History Present": "Service Book",
    "Number of Services": "0", "Last Service Date": "01/01/0001", "MOT Expiry": "14/09/2027",
    "Declarations": "", "Additional Information": "", "VAT Type": "VAT Margin",
}


def bca_book(*changes, headers=tuple(ROW)):
    """A workbook shaped like BCA's: headings, two price sub-heading rows, then cars."""
    book = openpyxl.Workbook()
    sheet = book.active
    sheet.title = "Report"
    sheet.append(list(headers))
    sheet.append(["" for _ in headers])
    sheet.append(["" for _ in headers])
    for change in changes or [{}]:
        row = {**ROW, **change}
        sheet.append([row.get(name) for name in headers])
    return book


def export(tmp_path, *changes, **kwargs):
    path = tmp_path / "bca.xlsx"
    bca_book(*changes, **kwargs).save(path)
    return path


def test_reads_a_bca_car(tmp_path):
    (car,) = load_export(export(tmp_path), TODAY)

    assert (car.auction, car.reg, car.make, car.model) == ("BCA", "DE67XYZ", "HONDA", "JAZZ")
    assert (car.reg_date, car.event_date) == (date(2018, 1, 19), date(2026, 12, 16))
    assert (car.odometer_miles, car.grade, car.trans, car.vat) == (38354, 1, "Automatic", "Margin")
    assert (car.lot_no, car.location, car.colour, car.engine) == ("U123AB", "Walsall", "BLUE", "1.3")
    assert (car.services, car.service_history, car.last_service) == (0, True, None)
    assert (car.odometer_warranted, car.keepers, car.v5, car.vcar, car.vendor) == (None,) * 5


def test_blank_rows_are_skipped_and_no_history_is_seen(tmp_path):
    blank = dict.fromkeys(ROW, "")

    (car,) = load_export(export(tmp_path, blank, {"Service History Present": "No"}), TODAY)

    assert car.service_history is False


@pytest.mark.parametrize("text, gearbox", [
    ("Manual Transmission", "Manual"), ("CVT/Manual Mode", "Automatic"),
    ("Auto Clutch", "Automatic"), ("Automatic", "Automatic")])
def test_gearbox(tmp_path, text, gearbox):
    (car,) = load_export(export(tmp_path, {"Transmission": text}), TODAY)

    assert car.trans == gearbox


@pytest.mark.parametrize("change, field", [
    ({"Grade": "Unclassified"}, "grade"), ({"Grade": "Unknown"}, "grade"),
    ({"Mileage": "0"}, "odometer_miles"), ({"Mileage": ""}, "odometer_miles"),
    ({"Lot Number": "0"}, "lot_no")])
def test_unknown_values(tmp_path, change, field):
    (car,) = load_export(export(tmp_path, change), TODAY)

    assert getattr(car, field) is None


def test_notes_are_split_from_both_columns(tmp_path):
    (car,) = load_export(export(tmp_path, {
        "Declarations": "Change of Registration, Salvaged Vehicle",
        "Additional Information": "Interior Odour - Smoke"}), TODAY)

    assert car.notes == ("Change of Registration", "Salvaged Vehicle", "Interior Odour - Smoke")


@pytest.mark.parametrize("today, text, expected", [
    (date(2026, 12, 14), "16/12 00:00", date(2026, 12, 16)),
    (date(2026, 12, 14), "10/02 00:00", date(2026, 2, 10)),    # the year of the upload
    (date(2027, 1, 2), "30/12 17:00", date(2027, 12, 30)),
    (date(2026, 12, 30), "04/01 00:00", date(2027, 1, 4))])   # except January, seen in December
def test_the_sale_is_in_the_year_of_the_upload(today, text, expected):
    assert sale_day(text, today) == expected


def test_a_day_the_year_does_not_have_is_refused():
    with pytest.raises(ValueError):
        sale_day("29/02 00:00", date(2026, 12, 14))


def test_neither_format_is_refused(tmp_path):
    path = tmp_path / "other.xlsx"
    book = openpyxl.Workbook()
    book.active.append(["Name", "Amount"])
    book.save(path)

    with pytest.raises(NotAnExport, match="^This does not look like a Manheim or BCA export"):
        load_export(path, TODAY)


def test_a_bca_file_missing_a_column_names_it(tmp_path):
    headers = [name for name in ROW if name != "Mileage"]

    with pytest.raises(NotAnExport, match="Mileage"):
        load_export(export(tmp_path, headers=headers), TODAY)


def test_a_bca_row_without_a_registration_names_the_row(tmp_path):
    with pytest.raises(NotAnExport, match="row 4"):
        load_export(export(tmp_path, {"Registration Number": ""}), TODAY)
