from datetime import date
from pathlib import Path

from bidsmart.gcal import CalendarError
from bidsmart.picks import PickStore

TODAY = date(2026, 12, 10)


def car(reg="A", sale="2026-12-14", max_bid=2000, **extra):
    return {"reg": reg, "name": "TOYOTA AURIS", "year": 2013, "miles": 50000, "grade": 3,
            "lot": "12", "place": "Colchester", "sale": sale, "max_bid": max_bid,
            "mot_expiry": None, **extra}


class FakeCalendar:
    def __init__(self, connected=True, failing=False):
        self.on, self.failing = connected, failing
        self.events, self.calls, self.count = {}, [], 0

    def connected(self):
        return self.on

    def save(self, event_id, body):
        if self.failing:
            raise CalendarError("Google could not be reached")
        if event_id is None:
            self.count += 1
            event_id = f"ev{self.count}"
        self.calls.append(("save", event_id))
        self.events[event_id] = body
        return event_id

    def delete(self, event_id):
        if self.failing:
            raise CalendarError("Google could not be reached")
        self.calls.append(("delete", event_id))
        self.events.pop(event_id, None)


def store(tmp_path, calendar=None, email=False):
    return PickStore(tmp_path / "picks.json", calendar or FakeCalendar(), lambda: TODAY,
                     lambda: email)


def regs(picks):
    return [pick["card"]["reg"] for pick in picks.all()]


def test_picks_are_kept_between_runs_soonest_sale_first(tmp_path):
    picks = store(tmp_path)
    picks.add(car("LATE", "2026-12-16"))
    picks.add(car("NONE", None))
    picks.add(car("SOON", "2026-12-11"))

    assert regs(store(tmp_path)) == ["SOON", "LATE", "NONE"]


def test_adding_makes_a_calendar_entry_and_removing_deletes_it(tmp_path):
    calendar = FakeCalendar()
    picks = store(tmp_path, calendar)

    picks.add(car("A"))
    picks.add(car("A"))  # twice is still one
    assert [body["summary"] for body in calendar.events.values()] == [
        "Bid on A: stop at £2,000 (time not set)"]

    picks.remove("A")
    assert (calendar.events, regs(picks)) == ({}, [])


def test_changing_the_time_updates_the_same_entry(tmp_path):
    calendar = FakeCalendar()
    picks = store(tmp_path, calendar)
    picks.add(car("A"))

    picks.set_time("A", "10:30")

    assert calendar.calls == [("save", "ev1"), ("save", "ev1")]
    assert calendar.events["ev1"]["start"]["dateTime"] == "2026-12-14T10:30:00"


def test_clear_all_deletes_every_entry(tmp_path):
    calendar = FakeCalendar()
    picks = store(tmp_path, calendar)
    picks.add(car("A"))
    picks.add(car("B"))

    picks.clear()

    assert (calendar.events, regs(picks)) == ({}, [])


def test_no_sale_date_means_no_entry_until_a_later_export_gives_one(tmp_path):
    calendar = FakeCalendar()
    picks = store(tmp_path, calendar)
    picks.add(car("A", None))
    assert calendar.events == {}

    picks.refresh([car("A", "2026-12-15", max_bid=2200)])

    assert [body["start"]["dateTime"][:10] for body in calendar.events.values()] == ["2026-12-15"]
    assert picks.all()[0]["card"]["max_bid"] == 2200


def test_a_passed_sale_leaves_the_calendar_as_it_was(tmp_path):
    calendar = FakeCalendar()
    picks = store(tmp_path, calendar)

    picks.add(car("OLD", "2026-12-09"))

    assert calendar.calls == []


def test_picks_work_without_google_and_sync_once_connected(tmp_path):
    calendar = FakeCalendar(connected=False)
    picks = store(tmp_path, calendar)
    picks.add(car("A"))
    assert (calendar.calls, picks.all()[0]["in_calendar"]) == ([], False)

    calendar.on = True
    picks.sync()

    assert (len(calendar.events), picks.all()[0]["in_calendar"]) == (1, True)


def test_a_google_failure_keeps_the_pick_and_retries_the_deletion(tmp_path):
    calendar = FakeCalendar()
    picks = store(tmp_path, calendar)
    picks.add(car("A"))
    calendar.failing = True

    picks.add(car("B"))
    picks.remove("A")

    assert regs(picks) == ["B"]
    assert "could not be reached" in picks.error

    calendar.failing = False
    picks.sync()

    assert [body["summary"][:9] for body in calendar.events.values()] == ["Bid on B:"]
    assert picks.error is None


def test_damaged_file_starts_empty(tmp_path):
    (tmp_path / "picks.json").write_text("not json", encoding="utf-8")

    assert store(tmp_path).all() == []


# --- a newer file changes a picked car ---

def test_a_dropped_car_is_marked_do_not_bid_and_the_reminder_says_so(tmp_path):
    calendar = FakeCalendar()
    picks = store(tmp_path, calendar)
    picks.add(car("A"))

    picks.refresh([car("A", "2026-12-16", max_bid=None, verdict="stop", note="Mileage went down")])

    pick = picks.all()[0]
    assert pick["warning"] == {"stop": True, "text": "Do not bid: Mileage went down"}
    assert (pick["card"]["sale"], pick["card"]["max_bid"]) == ("2026-12-16", 2000)
    event = calendar.events["ev1"]
    assert event["summary"] == "Do not bid on A (time not set)"
    assert event["description"].startswith("Do not bid: Mileage went down")


def test_a_car_that_could_not_be_priced_again_keeps_its_bid_but_says_so(tmp_path):
    calendar = FakeCalendar()
    picks = store(tmp_path, calendar)
    picks.add(car("A"))

    picks.refresh([car("A", None, max_bid=None, note="Price missing: AutoTrader blocked")])

    pick = picks.all()[0]
    assert pick["warning"] == {
        "stop": False, "text": "Not rechecked in the latest file: Price missing: AutoTrader blocked"}
    assert (pick["card"]["sale"], pick["card"]["max_bid"]) == ("2026-12-14", 2000)
    assert calendar.events["ev1"]["summary"] == "Bid on A: stop at £2,000 (not rechecked) (time not set)"


def test_the_warning_goes_once_the_car_has_a_bid_again(tmp_path):
    picks = store(tmp_path)
    picks.add(car("A"))
    picks.refresh([car("A", max_bid=None, verdict="stop", note="Write-off marker")])

    store(tmp_path).refresh([car("A", max_bid=1800)])

    pick = store(tmp_path).all()[0]
    assert (pick["warning"], pick["card"]["max_bid"]) == (None, 1800)


# --- a file that cannot be read ---

def test_an_unreadable_file_is_set_aside_not_overwritten(tmp_path):
    (tmp_path / "picks.json").write_text('{"picks": {"A"', encoding="utf-8")

    picks = store(tmp_path)
    picks.sync()

    kept = list(tmp_path.glob("picks-unreadable-*.json"))
    assert [path.read_text(encoding="utf-8") for path in kept] == ['{"picks": {"A"']
    assert kept[0].name in picks.problem


def test_a_file_that_cannot_be_opened_is_never_written_over(tmp_path, monkeypatch):
    path = tmp_path / "picks.json"
    path.write_text('{"picks": {}, "unwanted": ["ev9"]}', encoding="utf-8")
    read = Path.read_text

    def locked(self, *args, **kwargs):
        if self == path:
            raise PermissionError("in use")
        return read(self, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", locked)
    picks = store(tmp_path)
    picks.add(car("B"))
    monkeypatch.undo()

    assert path.read_text(encoding="utf-8") == '{"picks": {}, "unwanted": ["ev9"]}'
    assert "could not be opened" in picks.problem


def test_no_file_yet_is_not_a_problem(tmp_path):
    assert store(tmp_path).problem is None
