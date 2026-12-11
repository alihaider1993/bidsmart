import io
import threading
import time
from datetime import date, timedelta

import httpx
import openpyxl
import pytest

from bidsmart import run, web
from bidsmart.autotrader import Price
from bidsmart.graph import Result
from bidsmart.loader import NotAManheimExport
from bidsmart.risk import RiskNote
from bidsmart.shortlist import build_shortlist
from bidsmart.web import App, make_server
from tests.factories import make_car, make_mot
from tests.test_picks import FakeCalendar

SALE = date.today() + timedelta(days=4)
HEADERS = {"X-BidSmart": "1"}


asked = []  # how pricing was asked to use Claude


class FakeClaude:
    config = {"at_once": 2}
    problem = None

    def ask(self, system, user, answer):
        return RiskNote(level="medium", summary="Brake pipes noted in 2025.", check=["Brake pipes"])


class Calendar(FakeCalendar):
    def available(self):
        return True

    def sign_in_url(self, redirect_uri):
        return "https://accounts.google.com/x?redirect=" + redirect_uri

    def finish_sign_in(self, code, state):
        self.on = True

    def disconnect(self):
        self.on = False


def fake_run(monkeypatch):
    def result(reg, status="scored", **car):
        mot = (make_mot(date(2025, 3, 4), miles=50_000, advisories=("Brake pipe corroded",)),)
        return Result(make_car(reg=reg, vat="Margin", event_date=SALE, **car), status, 100, mot=mot)

    results = [result("GOOD"), result("NOPRICE"), result("BLANK", "ungraded", grade=None),
               Result(make_car(reg="GONE"), "dropped", reasons=["Write-off marker"])]
    found = Price(ok=True, low=4400, median=4500, high=4600, matches=5)
    missing = Price(ok=False, error="No similar cars")

    def price_cars(ranked, settings, rules, on_search=None, check=None, use_check=False):
        asked.append((check is not None, use_check))
        price = lambda car: found if car.reg == "GOOD" else missing
        return build_shortlist(ranked, price, price, settings, rules), False

    monkeypatch.setattr(run, "missing_keys", lambda: [])
    monkeypatch.setattr(run, "check_export", lambda *args, **kwargs: results)
    monkeypatch.setattr(run, "price_cars", price_cars)


@pytest.fixture
def site(tmp_path, monkeypatch):
    fake_run(monkeypatch)
    app = App(tmp_path, Calendar(connected=False), make_claude=FakeClaude)
    server = make_server(app, "127.0.0.1", 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    with httpx.Client(base_url=f"http://127.0.0.1:{server.server_address[1]}") as client:
        client.app = app
        yield client
    server.shutdown()
    server.server_close()


def post(site, path, data=None, **kwargs):
    return site.post(path, json=data or {}, headers=HEADERS, **kwargs)


def state(site):
    return site.get("/api/state").json()


def upload(site, content=b"x"):
    reply = site.post("/api/upload?name=export.xlsx", content=content, headers=HEADERS)
    for _ in range(200):
        if not state(site)["job"]["running"]:
            break
        time.sleep(0.02)
    return reply


def regs(cars):
    return [car["reg"] for car in cars]


def test_page_logo_and_scripts_are_served_with_safety_headers(site):
    for path, kind in (("/", "text/html"), ("/app.js", "text/javascript"),
                       ("/app.css", "text/css"), ("/logo.png", "image/png")):
        reply = site.get(path)
        assert reply.status_code == 200 and reply.headers["content-type"].startswith(kind), path
    assert "default-src 'self'" in site.get("/").headers["content-security-policy"]
    assert site.get("/../app.py").status_code == 404


def test_upload_builds_the_cards_and_the_other_cars(site):
    assert upload(site).status_code == 202

    now = state(site)

    assert regs(now["cars"]) == ["GOOD"]
    assert now["file"] == "export.xlsx" and now["job"]["error"] is None
    others = {group["title"]: regs(group["cars"]) for group in now["others"]}
    assert others == {"No grade, not on the list": ["BLANK"], "Left off the list": ["NOPRICE"],
                      "Dropped": ["GONE"]}


def test_a_wrong_file_is_explained(site, monkeypatch):
    def refuse(*args, **kwargs):
        raise NotAManheimExport("This is not a Manheim export")

    monkeypatch.setattr(run, "check_export", refuse)

    upload(site)

    assert state(site)["job"]["error"] == "This is not a Manheim export"


def test_missing_keys_are_reported(site, monkeypatch):
    monkeypatch.setattr(run, "missing_keys", lambda: ["DVLA_API_KEY"])

    upload(site)

    assert "DVLA_API_KEY" in state(site)["job"]["error"]


def test_pick_time_remove_and_clear(site):
    upload(site)

    assert post(site, "/api/pick", {"reg": "GOOD"}).status_code == 200
    assert regs(p["card"] for p in state(site)["picks"]) == ["GOOD"]
    post(site, "/api/time", {"reg": "GOOD", "time": "10:30"})
    assert state(site)["picks"][0]["time"] == "10:30"
    assert post(site, "/api/time", {"reg": "GOOD", "time": "soon"}).status_code == 400
    post(site, "/api/unpick", {"reg": "GOOD"})
    assert state(site)["picks"] == []
    post(site, "/api/pick", {"reg": "GOOD"})
    post(site, "/api/clear")
    assert state(site)["picks"] == []


def test_a_car_without_a_bid_cannot_be_picked_until_a_price_is_typed(site):
    upload(site)
    assert post(site, "/api/pick", {"reg": "NOPRICE"}).status_code == 400

    assert post(site, "/api/price", {"reg": "NOPRICE", "price": 4000}).status_code == 200

    assert "NOPRICE" in regs(state(site)["cars"])
    assert post(site, "/api/pick", {"reg": "NOPRICE"}).status_code == 200


def test_results_and_picks_are_still_there_after_a_restart(site, tmp_path):
    upload(site)
    post(site, "/api/pick", {"reg": "GOOD"})

    again = App(tmp_path, Calendar(connected=False)).state(local=True)

    assert regs(again["cars"]) == ["GOOD"] and len(again["picks"]) == 1


def test_excel_downloads(site):
    upload(site)
    post(site, "/api/pick", {"reg": "GOOD"})

    whole = openpyxl.load_workbook(io.BytesIO(site.get("/api/excel").content))
    mine = openpyxl.load_workbook(io.BytesIO(site.get("/api/picks.xlsx").content))

    assert "Shortlist" in whole.sheetnames
    rows = list(mine.active.iter_rows(values_only=True))
    assert rows[0][:3] == ("Sale date", "Sale time", "Reg") and rows[1][2] == "GOOD"


def test_settings_are_saved_and_checked(site):
    values = state(site)["settings"]
    assert (values["postcode"], values["min_bid"], values["email"]) == ("SL4 4QF", 1000, True)

    assert post(site, "/api/settings", {**values, "transport": 260, "max_miles": 90000}).status_code == 200
    now = state(site)["settings"]
    assert (now["transport"], now["max_miles"]) == (260, 90000)

    for wrong in ({"postcode": " "}, {"transport": -1}, {"transport": "lots"}, {"passcode": "123"}):
        assert post(site, "/api/settings", {**values, **wrong}).status_code == 400, wrong


def test_google_connect_and_return(site):
    link = post(site, "/api/google/connect").json()["url"]
    assert link.endswith("/oauth")

    assert site.get("/oauth?code=c&state=s").status_code == 200
    assert state(site)["calendar"]["connected"] is True

    post(site, "/api/google/disconnect")
    assert state(site)["calendar"]["connected"] is False


def test_other_websites_cannot_drive_the_page(site):
    assert site.post("/api/clear", json={}).status_code == 403  # no X-BidSmart header
    assert site.get("/api/state", headers={"Host": "evil.example"}).status_code == 403


def phone(site, passcode=None):
    """Make requests look as if they come from another device."""
    if passcode:
        values = state(site)["settings"]
        post(site, "/api/settings", {**values, "passcode": passcode})
    site.app.is_local = lambda address: False


def test_other_devices_are_refused_until_a_passcode_is_set(site):
    phone(site)

    assert site.get("/api/state").status_code == 403
    assert post(site, "/api/login", {"passcode": "123456"}).status_code == 403


def test_phone_signs_in_with_the_passcode_and_can_pick_but_not_upload_or_set(site):
    upload(site)
    phone(site, passcode="482913")

    assert site.get("/api/state").status_code == 401
    assert post(site, "/api/login", {"passcode": "000000"}).status_code == 401
    assert post(site, "/api/login", {"passcode": "482913"}).status_code == 200

    now = state(site)
    assert now["local"] is False and "settings" not in now
    assert post(site, "/api/pick", {"reg": "GOOD"}).status_code == 200
    for path in ("/api/settings", "/api/google/connect", "/api/upload?name=a.xlsx"):
        assert post(site, path).status_code == 403, path


def test_too_many_wrong_passcodes_lock_the_phone_out(site):
    phone(site, passcode="482913")

    for _ in range(5):
        post(site, "/api/login", {"passcode": "000000"})

    assert post(site, "/api/login", {"passcode": "482913"}).status_code == 429


def test_passcode_is_not_stored_as_typed(site, tmp_path):
    phone(site, passcode="482913")

    assert "482913" not in (tmp_path / "output" / "settings.json").read_text(encoding="utf-8")


def test_guesses_sent_all_at_once_still_stop_at_five(site, monkeypatch):
    phone(site, passcode="482913")
    checked, real = [], web._hashed

    def slow(passcode, salt):
        checked.append(passcode)
        time.sleep(0.05)
        return real(passcode, salt)

    monkeypatch.setattr(web, "_hashed", slow)
    guesses = [threading.Thread(target=post, args=(site, "/api/login", {"passcode": "000000"}))
               for _ in range(12)]
    for guess in guesses:
        guess.start()
    for guess in guesses:
        guess.join()

    assert len(checked) == 5


def test_another_device_cannot_send_a_large_request(site):
    phone(site, passcode="482913")

    reply = post(site, "/api/login", {"passcode": "x" * 20_000})

    assert reply.status_code == 413


def test_a_refusal_still_arrives_when_much_was_sent(site):
    unread = b"x" * 2_000_000

    assert site.post("/api/clear", content=unread).status_code == 403
    phone(site, passcode="482913")
    assert site.post("/api/login", content=unread, headers=HEADERS).status_code == 413


def test_upload_adds_risk_notes_and_compares_adverts_by_default(site):
    asked.clear()

    upload(site)

    car = state(site)["cars"][0]
    assert car["risk"]["check"] == ["Brake pipes"]
    assert asked == [(True, False)]
    assert (state(site)["settings"]["risk_notes"], state(site)["settings"]["advert_check"]) == (True, "compare")


def test_claude_can_be_switched_off(site):
    values = state(site)["settings"]
    assert post(site, "/api/settings", {**values, "risk_notes": False, "advert_check": "off"}).status_code == 200
    asked.clear()

    upload(site)

    assert state(site)["cars"][0]["risk"] is None
    assert asked == [(False, False)]
    assert post(site, "/api/settings", {**values, "advert_check": "always"}).status_code == 400


def test_the_note_is_kept_when_a_price_is_typed(site):
    upload(site)

    post(site, "/api/price", {"reg": "NOPRICE", "price": 4000})

    assert all(car["risk"] for car in state(site)["cars"])


def test_a_claude_problem_is_shown_and_the_cars_still_come(site):
    class Broken(FakeClaude):
        problem = "Claude refused the API key or model (HTTP 401), so it was not used."

        def ask(self, system, user, answer):
            raise RuntimeError("unexpected")

    site.app.make_claude = Broken

    upload(site)

    now = state(site)
    assert regs(now["cars"]) == ["GOOD"] and now["job"]["error"] is None
    assert "401" in now["claude_problem"]


def test_a_newer_file_that_drops_a_pick_warns_on_the_page_and_in_excel(site, monkeypatch):
    upload(site)
    post(site, "/api/pick", {"reg": "GOOD"})
    dropped = [Result(make_car(reg="GOOD", event_date=SALE), "dropped", reasons=["Write-off marker"])]
    monkeypatch.setattr(run, "check_export", lambda *args, **kwargs: dropped)

    upload(site)

    assert state(site)["picks"][0]["warning"] == {"stop": True, "text": "Do not bid: Write-off marker"}
    sheet = openpyxl.load_workbook(io.BytesIO(site.get("/api/picks.xlsx").content)).active
    row = dict(zip(*[[cell.value for cell in cells] for cells in sheet.iter_rows()]))
    assert (row["Max bid"], row["Warning"]) == (None, "Do not bid: Write-off marker")
    assert state(site)["picks_problem"] is None
