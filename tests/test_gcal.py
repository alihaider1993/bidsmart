import json
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest

from bidsmart.gcal import CalendarError, GoogleCalendar, event_body

CARD = {"reg": "AB13CDE", "name": "TOYOTA AURIS", "year": 2013, "miles": 57886, "grade": 3,
        "lot": "12", "place": "Colchester", "sale": "2026-12-14", "max_bid": 2710,
        "mot_expiry": "01/06/2027"}


def reminders(body):
    return sorted((r["method"], r["minutes"]) for r in body["reminders"]["overrides"])


def test_entry_says_what_to_bid_on_and_where_to_stop():
    body = event_body(CARD, "10:30", email=False)

    assert body["summary"] == "Bid on AB13CDE: stop at £2,710"
    assert body["start"] == {"dateTime": "2026-12-14T10:30:00", "timeZone": "Europe/London"}
    assert body["end"]["dateTime"] == "2026-12-14T11:00:00"
    assert "Lot 12, Colchester" in body["description"] and "TOYOTA AURIS" in body["description"]


def test_reminders_are_6pm_the_day_before_and_8am_on_the_day():
    # 10:30 start: 18:00 the day before is 990 minutes earlier, 08:00 is 150.
    assert reminders(event_body(CARD, "10:30", email=False)) == [("popup", 150), ("popup", 990)]
    assert reminders(event_body(CARD, "10:30", email=True)) == [
        ("email", 150), ("email", 990), ("popup", 150), ("popup", 990)]


def test_without_a_time_the_entry_is_at_8am_and_says_so():
    body = event_body(CARD, "", email=False)

    assert body["start"]["dateTime"] == "2026-12-14T08:00:00"
    assert body["summary"].endswith("(time not set)")
    assert reminders(body) == [("popup", 0), ("popup", 840)]


def test_a_sale_before_8am_has_only_the_day_before_reminder():
    assert reminders(event_body(CARD, "07:00", email=False)) == [("popup", 780)]


class FakeGoogle:
    def __init__(self, *replies):
        self.replies, self.requests = list(replies), []

    def __call__(self, request):
        self.requests.append(request)
        if request.url.host == "oauth2.googleapis.com":
            form = parse_qs(request.content.decode())
            if form["grant_type"] == ["refresh_token"] and form["refresh_token"] == ["revoked"]:
                return httpx.Response(400, json={"error": "invalid_grant"})
            return httpx.Response(200, json={"access_token": "access", "refresh_token": "refresh",
                                             "expires_in": 3600})
        status, body = self.replies.pop(0)
        return httpx.Response(status, json=body) if body else httpx.Response(status)


def calendar(tmp_path, fake=None, credentials=True, token=None):
    if credentials:
        (tmp_path / "credentials.json").write_text(json.dumps(
            {"installed": {"client_id": "id", "client_secret": "secret"}}), encoding="utf-8")
    if token:
        (tmp_path / "token.json").write_text(json.dumps({"refresh_token": token}), encoding="utf-8")
    return GoogleCalendar(tmp_path / "credentials.json", tmp_path / "token.json",
                          httpx.Client(transport=httpx.MockTransport(fake or FakeGoogle())))


def test_without_the_credentials_file_it_is_not_available(tmp_path):
    google = calendar(tmp_path, credentials=False)

    assert (google.available(), google.connected()) == (False, False)


def test_sign_in_keeps_the_token_for_next_time(tmp_path):
    fake = FakeGoogle()
    google = calendar(tmp_path, fake)

    url = google.sign_in_url("http://127.0.0.1:8765/oauth")
    query = {key: values[0] for key, values in parse_qs(urlsplit(url).query).items()}
    google.finish_sign_in("the-code", query["state"])

    assert query["scope"] == "https://www.googleapis.com/auth/calendar.events"
    assert (query["access_type"], query["code_challenge_method"]) == ("offline", "S256")
    sent = parse_qs(fake.requests[0].content.decode())
    assert sent["code"] == ["the-code"] and sent["code_verifier"][0]
    assert calendar(tmp_path).connected() is True


def test_a_sign_in_this_run_did_not_start_is_refused(tmp_path):
    google = calendar(tmp_path)
    google.sign_in_url("http://127.0.0.1:8765/oauth")

    with pytest.raises(CalendarError):
        google.finish_sign_in("code", "someone-elses-state")


def test_add_change_and_delete(tmp_path):
    fake = FakeGoogle((200, {"id": "ev1"}), (200, {"id": "ev1"}), (204, None))
    google = calendar(tmp_path, fake, token="refresh")

    assert google.save(None, {"summary": "a"}) == "ev1"
    assert google.save("ev1", {"summary": "b"}) == "ev1"
    google.delete("ev1")

    sent = [(r.method, r.url.path) for r in fake.requests if r.url.host != "oauth2.googleapis.com"]
    assert sent == [("POST", "/calendar/v3/calendars/primary/events"),
                    ("PUT", "/calendar/v3/calendars/primary/events/ev1"),
                    ("DELETE", "/calendar/v3/calendars/primary/events/ev1")]
    assert fake.requests[-1].headers["Authorization"] == "Bearer access"


def test_an_entry_removed_in_google_is_made_again_and_deleting_it_is_fine(tmp_path):
    fake = FakeGoogle((404, None), (200, {"id": "new"}), (410, None))
    google = calendar(tmp_path, fake, token="refresh")

    assert google.save("gone", {"summary": "a"}) == "new"
    google.delete("gone")


def test_a_refused_request_is_an_error(tmp_path):
    google = calendar(tmp_path, FakeGoogle((500, None)), token="refresh")

    with pytest.raises(CalendarError):
        google.save(None, {})


def test_a_withdrawn_permission_asks_for_sign_in_again(tmp_path):
    google = calendar(tmp_path, token="revoked")

    with pytest.raises(CalendarError, match="Sign in"):
        google.save(None, {})

    assert google.connected() is False


def test_entry_lists_what_to_check_when_there_is_a_note():
    note = {"level": "high", "summary": "s", "check": ["Underside", "Brake pipes"]}

    body = event_body({**CARD, "risk": note}, "10:30", email=False)

    assert "Check: Underside; Brake pipes" in body["description"]


def test_entry_carries_the_warnings_shown_on_the_car():
    chips = [["Grade 4", "warn"], ["Few similar adverts", "warn"], ["V5 not held", "warn"],
             ["Not graded", "bad"], ["Grade 2", "good"]]

    body = event_body({**CARD, "chips": chips}, "10:30", email=False)

    assert "Warnings: Grade 4; Few similar adverts; V5 not held" in body["description"]
