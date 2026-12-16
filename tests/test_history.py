import json
import pickle
from datetime import date, datetime, timedelta

import pytest

from bidsmart.graph import Result
from bidsmart.history import SessionStore
from bidsmart.latest import Latest, save_latest
from bidsmart.shortlist import Line, Shortlist
from tests.factories import make_car

TODAY = date(2026, 12, 13)
MORNING = datetime(2026, 12, 11, 9, 5)


def latest(*sales, read=None, name="a.xlsx"):
    lines = [Line(Result(make_car(reg=f"R{n}", event_date=sale), "scored", 100))
             for n, sale in enumerate(sales)]
    results = [line.result for line in lines] + [Result(make_car(reg="X"), "dropped")] * ((read or len(lines)) - len(lines))
    return Latest(Shortlist(lines, []), results, name, False)


@pytest.fixture
def store(tmp_path):
    return SessionStore(tmp_path / "sessions")


def test_an_upload_is_kept_and_listed_with_what_it_made(store):
    key = store.add(("a.xlsx",), latest(TODAY + timedelta(days=2), read=5), MORNING)

    (item,) = store.list(TODAY)

    assert item["id"] == key
    assert (item["files"], item["uploaded"], item["read"], item["shortlisted"]) == (
        ["a.xlsx"], "2026-12-11T09:05:00", 5, 1)


def test_the_newest_upload_is_listed_first_even_on_the_same_day(store):
    first = store.add(("a.xlsx",), latest(), MORNING)
    second = store.add(("b.xlsx",), latest(), MORNING + timedelta(hours=6))
    third = store.add(("c.xlsx",), latest(), MORNING)

    assert [item["id"] for item in store.list(TODAY)] == [second, third, first]
    assert len({first, second, third}) == 3


def test_a_session_opens_as_it_was_saved(store):
    key = store.add(("a.xlsx",), latest(TODAY, name="a.xlsx"), MORNING)

    assert store.get(key).file == "a.xlsx"
    assert store.get("20200101-000000") is None


def test_an_update_is_kept(store):
    key = store.add(("a.xlsx",), latest(TODAY), MORNING)

    store.update(key, latest(TODAY, TODAY + timedelta(days=1)))

    assert len(store.get(key).shortlist.cars) == 2
    assert store.list(TODAY)[0]["shortlisted"] == 2


@pytest.mark.parametrize("sales, state", [
    ((TODAY, TODAY + timedelta(days=3)), "ahead"),
    ((TODAY - timedelta(days=1), TODAY + timedelta(days=1)), "some"),
    ((TODAY - timedelta(days=9), TODAY - timedelta(days=1)), "past"),
    ((None, None), "undated"),
    ((), "undated"),
])
def test_the_sales_state_is_worked_out_on_the_day_it_is_looked_at(store, sales, state):
    store.add(("a.xlsx",), latest(*sales), MORNING)

    (item,) = store.list(TODAY)

    assert item["state"] == state


def test_the_sale_range_is_the_first_and_last_dated_sale(store):
    store.add(("a.xlsx",), latest(date(2026, 12, 16), None, date(2026, 12, 14)), MORNING)

    (item,) = store.list(TODAY)

    assert (item["first_sale"], item["last_sale"]) == ("2026-12-14", "2026-12-16")


def test_a_session_can_be_deleted(store):
    keep = store.add(("a.xlsx",), latest(), MORNING)
    gone = store.add(("b.xlsx",), latest(), MORNING + timedelta(hours=1))

    assert store.delete(gone) is True

    assert [item["id"] for item in store.list(TODAY)] == [keep]
    assert store.get(gone) is None
    assert store.delete(gone) is False


@pytest.mark.parametrize("key", ["../output/settings", "..\\x", "a/b", "", "20261211-090500.pkl", "x" * 40])
def test_an_id_that_is_not_one_of_ours_never_touches_a_file(store, tmp_path, key):
    (tmp_path / "sessions").mkdir(exist_ok=True)
    (tmp_path / "settings.pkl").write_bytes(b"keep")

    assert store.get(key) is None
    assert store.delete(key) is False
    assert (tmp_path / "settings.pkl").read_bytes() == b"keep"


def test_uploads_older_than_ninety_days_are_removed_when_a_new_one_is_added(store):
    old = store.add(("old.xlsx",), latest(), datetime(2026, 9, 1, 9, 0))
    recent = store.add(("recent.xlsx",), latest(), datetime(2026, 9, 20, 9, 0))

    new = store.add(("new.xlsx",), latest(), MORNING)

    assert [item["id"] for item in store.list(TODAY)] == [new, recent]
    assert store.get(old) is None


def test_a_damaged_session_is_skipped_not_fatal(store, tmp_path):
    key = store.add(("a.xlsx",), latest(), MORNING)
    store.add(("b.xlsx",), latest(), MORNING + timedelta(hours=1))
    (tmp_path / "sessions" / f"{key}.pkl").write_bytes(b"not a pickle")
    (tmp_path / "sessions" / "20261201-000000.json").write_text("{broken", encoding="utf-8")

    assert len(store.list(TODAY)) == 2
    assert store.get(key) is None


def test_the_single_run_saved_by_the_earlier_version_becomes_a_session(tmp_path):
    old = tmp_path / "latest.pkl"
    save_latest(old, latest(TODAY, read=4, name="old.xlsx"))
    store = SessionStore(tmp_path / "sessions")

    store.import_single_run(old)
    store.import_single_run(old)

    (item,) = store.list(TODAY)
    assert (item["files"], item["read"]) == (["old.xlsx"], 4)
    assert store.import_single_run(tmp_path / "missing.pkl") is None


def test_an_upload_lists_the_auction_of_every_car_read(store):
    mixed = latest(TODAY)
    mixed.results.append(Result(make_car(reg="B", auction="BCA"), "dropped"))

    store.add(("a.xlsx", "b.xlsx"), mixed, MORNING)

    assert store.list(TODAY)[0]["auctions"] == ["BCA", "Manheim"]


def test_a_session_saved_before_auctions_were_recorded_is_manheim(store, tmp_path):
    key = store.add(("a.xlsx",), latest(TODAY), MORNING)
    path = tmp_path / "sessions" / f"{key}.json"
    meta = json.loads(path.read_text(encoding="utf-8"))
    del meta["auctions"]
    path.write_text(json.dumps(meta), encoding="utf-8")

    assert store.list(TODAY)[0]["auctions"] == ["Manheim"]


def test_a_car_saved_before_auctions_were_recorded_is_manheim():
    car = make_car()
    for name in ("auction", "notes", "service_history"):
        car.__dict__.pop(name)

    old = pickle.loads(pickle.dumps(car))

    assert (old.auction, old.notes, old.service_history) == ("Manheim", (), False)
