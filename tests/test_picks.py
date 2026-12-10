from datetime import date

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
