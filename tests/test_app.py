from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from bidsmart import run, settings as settings_store
from bidsmart.autotrader import Price
from bidsmart.graph import Result
from bidsmart.shortlist import build_shortlist
from tests.factories import make_car

APP = str(Path(__file__).resolve().parent.parent / "app.py")
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


@pytest.fixture(autouse=True)
def no_real_keys_or_files(monkeypatch, tmp_path):
    monkeypatch.setattr(run, "missing_keys", lambda: [])
    for name in run.KEYS:
        monkeypatch.setenv(name, "test-value")
    monkeypatch.setattr(run, "load_dotenv", lambda path: None)
    monkeypatch.setattr(run, "CACHE", tmp_path / "cache")
    monkeypatch.setattr(settings_store, "SETTINGS_PATH", tmp_path / "settings.json")


def page():
    return AppTest.from_file(APP, default_timeout=30).run()


def upload(app, content=b"not a workbook", name="cars.xlsx"):
    app.file_uploader[0].set_value((name, content, XLSX))
    return app


def build(app):
    app.button(key="build").click().run()
    assert not app.exception
    return app


def errors(app):
    return " ".join(error.value for error in app.error)


def test_building_without_a_file_says_so():
    assert "Choose" in errors(build(page()))


def test_empty_postcode_says_so():
    app = upload(page())
    app.text_input(key="postcode").set_value("  ")

    assert "postcode" in errors(build(app))


def test_cleared_money_box_keeps_its_amount_and_never_becomes_zero():
    app = upload(page())
    app.number_input(key="transport").set_value(None).run()

    assert app.number_input(key="transport").value == 200


def test_wrong_file_says_so():
    assert "not an Excel" in errors(build(upload(page())))


def test_missing_keys_are_reported(monkeypatch):
    monkeypatch.setattr(run, "missing_keys", lambda: ["DVLA_API_KEY"])

    assert "DVLA_API_KEY" in errors(build(upload(page())))


def fake_run(monkeypatch):
    results = [Result(make_car(reg=reg, vat="Margin"), "scored", 100) for reg in ("GOOD", "NOPRICE")]
    results.append(Result(make_car(reg="DROPPED"), "dropped", reasons=["Write-off marker"]))
    results.append(Result(make_car(reg="NOGRADE", grade=None, vat="Margin"), "ungraded", 100))
    results.append(Result(make_car(reg="BLANK", grade=None, vat="Margin"), "ungraded", 100))
    found = {"GOOD": Price(ok=True, low=7900, median=8000, high=8100, matches=5),
             "NOPRICE": Price(ok=False, error="No similar cars"),
             "BLANK": Price(ok=False, error="No similar cars")}
    monkeypatch.setattr(run, "check_export", lambda *args, **kwargs: results)
    found["NOGRADE"] = found["GOOD"]

    def price_cars(ranked, settings, rules, on_search=None):
        price = lambda car: found[car.reg]
        return build_shortlist(ranked, price, price, settings, rules), False

    monkeypatch.setattr(run, "price_cars", price_cars)


def regs(app):
    return [list(table.value["Reg"]) for table in app.dataframe]


def test_shortlist_is_shown_with_download_and_dropped_cars(monkeypatch):
    fake_run(monkeypatch)

    app = build(upload(page()))

    assert regs(app) == [["GOOD", "NOGRADE"], ["BLANK"], ["NOPRICE"], ["DROPPED"]]
    assert app.get("download_button")


def test_typed_price_adds_the_car_to_the_shortlist(monkeypatch):
    fake_run(monkeypatch)
    app = build(upload(page()))

    app.selectbox(key="typed_reg").set_value("NOPRICE")
    app.number_input(key="typed_price").set_value(4000)
    app.button(key="use_price").click().run()

    assert not app.exception
    assert regs(app) == [["NOPRICE"], ["GOOD", "NOGRADE"], ["BLANK"], ["DROPPED"]]


def test_lowest_max_bid_starts_at_1000():
    assert page().number_input(key="min_bid").value == 1000


def test_changed_money_values_are_saved(monkeypatch):
    fake_run(monkeypatch)
    app = upload(page())
    app.number_input(key="transport").set_value(260)

    build(app)

    assert settings_store.load_settings(settings_store.SETTINGS_PATH).transport == 260
    assert page().number_input(key="transport").value == 260


def test_every_table_shows_keepers(monkeypatch):
    fake_run(monkeypatch)

    app = build(upload(page()))

    assert all("Keepers" in table.value.columns for table in app.dataframe)
