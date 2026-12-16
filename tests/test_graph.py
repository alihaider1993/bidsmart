import threading
from datetime import timedelta

import openpyxl
import pytest

from bidsmart.dvla import DvlaAuthError
from bidsmart.filters import Filters
from bidsmart.graph import run_pipeline
from bidsmart.loader import NotAnExport
from tests.factories import TODAY, make_dvla, make_dvsa
from tests.test_bca import bca_book
from tests.test_loader import HEADERS, ROW


def export(tmp_path, *changes):
    book = openpyxl.Workbook()
    sheet = book.active
    sheet.append(["Please note: You can only download a maximum of 500 vehicles"])
    sheet.append(HEADERS)
    sheet.append(["Keys" if name == "Number Of" else None for name in HEADERS])
    for change in changes:
        row = {**ROW, "Event date": "", **change}
        sheet.append([row.get(name) for name in HEADERS])
    path = tmp_path / "export.xlsx"
    book.save(path)
    return path


def run(path, dvla=lambda reg: make_dvla(), dvsa=lambda reg: make_dvsa(), **options):
    return run_pipeline(path, options.pop("filters", Filters()), TODAY, dvla, dvsa, **options)


def cars(count, **extra):
    return [{"Reg No.": f"AA{number:02d}AAA", **extra} for number in range(count)]


def test_every_car_has_one_result_in_export_order(tmp_path):
    path = export(tmp_path, *cars(25))

    results = run(path)

    assert [r.car.reg for r in results] == [f"AA{number:02d}AAA" for number in range(25)]


def test_each_status_is_reported(tmp_path):
    past = (TODAY - timedelta(days=1)).strftime("%d/%m/%Y")
    path = export(
        tmp_path, {"Reg No.": "SCORED"}, {"Reg No.": "DROPPED", "VCar": "Yes CAT S"},
        {"Reg No.": "UNKNOWN", "Odometer": ""}, {"Reg No.": "NOGRADE", "Vehicle Grade": ""},
        {"Reg No.": "PAST", "Event date": past})

    results = run(path, dvsa=lambda reg: make_dvsa(ok=False, tests=[]) if reg == "UNKNOWN" else make_dvsa())

    assert [r.status for r in results] == ["scored", "dropped", "unverified", "ungraded", "filtered"]
    assert results[0].score is not None
    assert all(r.reasons for r in results if r.status in ("dropped", "unverified", "filtered"))


def test_filtered_cars_are_not_looked_up(tmp_path):
    asked = []
    path = export(tmp_path, {"Reg No.": "KEEP"}, {"Reg No.": "SKIP", "Manufacturer": "KIA"})

    def dvla(reg):
        asked.append(reg)
        return make_dvla()

    run(path, dvla=dvla, filters=Filters(exclude_makes=("kia",)))

    assert asked == ["KEEP"]


def test_all_cars_filtered_still_returns_them(tmp_path):
    path = export(tmp_path, *cars(3))

    results = run(path, filters=Filters(exclude_makes=("ford",)))

    assert [r.status for r in results] == ["filtered"] * 3


def test_lookup_that_raises_makes_only_that_car_unverified(tmp_path):
    path = export(tmp_path, {"Reg No.": "GOOD"}, {"Reg No.": "BOOM"})

    def dvsa(reg):
        if reg == "BOOM":
            raise ValueError("unexpected response")
        return make_dvsa()

    results = run(path, dvsa=dvsa)

    assert [r.status for r in results] == ["scored", "unverified"]


def test_rejected_key_stops_the_run(tmp_path):
    def dvla(reg):
        raise DvlaAuthError("DVLA rejected the API key.")

    with pytest.raises(DvlaAuthError):
        run(export(tmp_path, *cars(3)), dvla=dvla)


def test_limit_takes_the_first_cars(tmp_path):
    assert len(run(export(tmp_path, *cars(5)), limit=2)) == 2


def test_progress_is_reported_as_each_car_finishes_on_the_callers_thread(tmp_path):
    first_reported = threading.Event()
    seen = []

    def slow_second_car(reg):
        if reg == "AA01AAA":
            assert first_reported.wait(timeout=10), "progress only arrived at the end"
        return make_dvla()

    def progress(done, total):
        seen.append((done, total, threading.current_thread()))
        if done:
            first_reported.set()

    run(export(tmp_path, *cars(2)), dvla=slow_second_car, on_progress=progress)

    assert [(done, total) for done, total, _ in seen] == [(0, 2), (1, 2), (2, 2)]
    assert {thread for *_, thread in seen} == {threading.current_thread()}


def test_each_checked_car_keeps_its_mot_history(tmp_path):
    (result,) = run(export(tmp_path, {"Reg No.": "SCORED"}))

    assert result.mot == make_dvsa().tests


def test_blank_grade_and_odometer_are_checked_using_the_mot_mileage(tmp_path):
    path = export(tmp_path, {"Reg No.": "BLANK", "Vehicle Grade": "", "Odometer": ""})

    (result,) = run(path)

    assert (result.status, result.car.odometer_miles) == ("ungraded", 59_000)
    assert "Miles are from the MOT on 20/09/2026, not the listing" in result.flags


# --- the same registration listed twice ---

def test_a_registration_listed_twice_is_checked_and_shown_once(tmp_path):
    asked = []
    path = export(tmp_path, {"Reg No.": "AB12CDE", "Lot No": "1"}, {"Reg No.": "OTHER"},
                  {"Reg No.": "ab12 cde", "Lot No": "2"})

    results = run(path, dvla=lambda reg: asked.append(reg) or make_dvla())

    assert [(r.car.reg, r.car.lot_no, r.status) for r in results if r.car.reg == "AB12CDE"] == [
        ("AB12CDE", "1", "scored"), ("AB12CDE", "2", "filtered")]
    assert "listed again" in results[2].reasons[0]
    assert sorted(asked) == ["AB12CDE", "OTHER"]


def test_the_listing_with_the_soonest_sale_still_to_come_is_kept(tmp_path):
    later, sooner, past = (
        (TODAY + timedelta(days=days)).strftime("%d/%m/%Y") for days in (12, 5, -2))
    path = export(
        tmp_path, {"Lot No": "LATER", "Event date": later}, {"Lot No": "PAST", "Event date": past},
        {"Lot No": "SOONER", "Event date": sooner}, {"Lot No": "NODATE"})

    results = run(path)

    assert [(r.car.lot_no, r.status) for r in results] == [
        ("LATER", "filtered"), ("PAST", "filtered"), ("SOONER", "scored"), ("NODATE", "filtered")]


def test_when_every_listing_has_passed_the_latest_is_the_one_reported(tmp_path):
    early, late = ((TODAY - timedelta(days=days)).strftime("%d/%m/%Y") for days in (5, 2))
    path = export(tmp_path, {"Lot No": "EARLY", "Event date": early}, {"Lot No": "LATE", "Event date": late})

    results = run(path)

    reasons = {r.car.lot_no: r.reasons[0] for r in results}
    assert "listed again" in reasons["EARLY"] and "Sale" in reasons["LATE"]


# --- several files in one run ---

def test_two_files_are_read_as_one_run_in_file_order(tmp_path):
    (tmp_path / "one").mkdir()
    (tmp_path / "two").mkdir()
    first = export(tmp_path / "one", *cars(2))
    second = export(tmp_path / "two", {"Reg No.": "ZZ99ZZZ"}, {"Reg No.": "AA00AAA", "Lot No": "again"})

    results = run([first, second])

    assert [r.car.reg for r in results] == ["AA00AAA", "AA01AAA", "ZZ99ZZZ", "AA00AAA"]
    assert [r.status for r in results] == ["scored", "scored", "scored", "filtered"]
    assert "listed again" in results[3].reasons[0]


@pytest.mark.parametrize("listed, shown, flags", [
    ("BLUE", "GREY", ["Colour differs: listed BLUE, DVLA says GREY"]),
    ("Magnetic Grey", "MAGNETIC GREY", [])])
def test_dvla_colour_wins_when_the_listing_disagrees(tmp_path, listed, shown, flags):
    (result,) = run(export(tmp_path, {"Colour (Trim)": listed}))

    assert (result.car.colour, result.flags) == (shown, flags)


def bca_file(tmp_path, name, *changes):
    path = tmp_path / name
    bca_book(*changes).save(path)
    return path


def test_manheim_and_bca_files_cannot_be_uploaded_together(tmp_path):
    asked = []
    files = [export(tmp_path, {}), bca_file(tmp_path, "bca.xlsx", {})]

    with pytest.raises(NotAnExport, match="not both"):
        run(files, dvla=asked.append)

    assert asked == []  # refused before any car is looked up


def test_two_bca_files_are_read_as_one_run(tmp_path):
    files = [bca_file(tmp_path, "a.xlsx", {}),
             bca_file(tmp_path, "b.xlsx", {"Registration Number": "AB12 CDE"})]

    assert [r.car.reg for r in run(files)] == ["DE67XYZ", "AB12CDE"]


@pytest.mark.parametrize("sales", [("16/12 00:00", "18/12 00:00"), ("18/12 00:00", "16/12 00:00")])
def test_a_repeat_listing_does_not_lose_the_other_ones_damage(tmp_path, sales):
    files = [bca_file(tmp_path, "a.xlsx", {"Start Date": sales[0], "Declarations": "Salvaged Vehicle"}),
             bca_file(tmp_path, "b.xlsx", {"Start Date": sales[1]})]

    (kept,) = [r for r in run(files) if r.status != "filtered"]

    assert kept.status == "dropped" and "BCA says: salvaged vehicle" in kept.reasons


def test_a_repeat_manheim_listing_keeps_the_write_off_marker(tmp_path):
    path = export(tmp_path, {"Event date": "18/12/2026", "VCar": "Yes CAT N"},
                  {"Event date": "11/12/2026"})

    (kept,) = [r for r in run(path) if r.status != "filtered"]

    assert "Write-off marker: Yes CAT N" in kept.reasons
