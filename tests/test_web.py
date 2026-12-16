import io
import threading
import time
from datetime import date, timedelta

import httpx
import openpyxl
import pytest
from playwright.sync_api import sync_playwright

from bidsmart import run, web
from bidsmart.autotrader import Price
from bidsmart.graph import Result
from bidsmart.loader import NotAnExport, load_export
from bidsmart.risk import RiskNote
from bidsmart.shortlist import build_shortlist
from bidsmart.web import App, make_server
from tests.factories import make_car, make_mot
from tests.test_bca import bca_book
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


def state(site, session=None):
    """The page's data, with the newest upload open unless another is asked for."""
    now = site.get("/api/state").json()
    session = session or (now["files"][0]["id"] if now.get("files") else None)
    return site.get(f"/api/state?session={session}").json() if session else now


def upload(site, content=b"x", name="export.xlsx"):
    return upload_files(site, {name: content})


def upload_files(site, files, sizes=None):
    body = b"".join(files.values())
    sizes = [len(content) for content in files.values()] if sizes is None else sizes
    query = "&".join(f"name={name}&size={size}" for (name, _), size in zip(files.items(), sizes))
    reply = site.post(f"/api/upload?{query}", content=body, headers=HEADERS)
    for _ in range(200):
        if not site.get("/api/state").json()["job"]["running"]:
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
        raise NotAnExport("This is not a Manheim export")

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

    again = App(tmp_path, Calendar(connected=False))
    key = again.state(local=True)["files"][0]["id"]

    assert regs(again.state(local=True, session=key)["cars"]) == ["GOOD"]
    assert len(again.state(local=True)["picks"]) == 1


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


# --- the uploaded files screen ---

def test_the_page_starts_with_the_list_of_files_and_no_cars(site):
    upload(site)

    now = site.get("/api/state").json()

    assert now["cars"] == [] and now["file"] is None and now["session"] is None
    (item,) = now["files"]
    assert (item["files"], item["read"], item["shortlisted"], item["state"]) == (
        ["export.xlsx"], 4, 1, "ahead")


def test_every_upload_is_its_own_session_and_opens_on_its_own(site, monkeypatch):
    upload(site, name="first.xlsx")
    only_blank = [Result(make_car(reg="OTHER", event_date=SALE), "scored", 90)]
    monkeypatch.setattr(run, "check_export", lambda *args, **kwargs: only_blank)
    upload(site, name="second.xlsx")

    files = site.get("/api/state").json()["files"]

    assert [item["files"] for item in files] == [["second.xlsx"], ["first.xlsx"]]
    assert regs(state(site, files[1]["id"])["cars"]) == ["GOOD"]
    assert regs(state(site, files[0]["id"])["cars"]) == []
    assert state(site, files[1]["id"])["file"] == "first.xlsx"


def test_the_finished_job_names_the_new_session(site):
    upload(site)

    job = site.get("/api/state").json()["job"]

    assert job["session"] == site.get("/api/state").json()["files"][0]["id"]


def test_an_upload_that_fails_adds_no_session(site, monkeypatch):
    def refuse(*args, **kwargs):
        raise NotAnExport("This is not a Manheim export")

    monkeypatch.setattr(run, "check_export", refuse)

    upload(site)

    now = site.get("/api/state").json()
    assert now["files"] == [] and now["job"]["session"] is None


def test_a_session_that_is_not_there_is_not_found(site):
    upload(site)

    for key in ("20200101-000000", "../x", "nonsense"):
        assert site.get(f"/api/state?session={key}").status_code == 404, key
    assert post(site, "/api/pick", {"reg": "GOOD", "session": "20200101-000000"}).status_code == 404


def test_picks_and_prices_go_to_the_session_that_is_open(site, monkeypatch):
    upload(site, name="first.xlsx")
    first = site.get("/api/state").json()["files"][0]["id"]
    upload(site, name="second.xlsx")
    second = site.get("/api/state").json()["files"][0]["id"]

    assert post(site, "/api/price", {"reg": "NOPRICE", "price": 4000, "session": first}).status_code == 200

    assert "NOPRICE" in regs(state(site, first)["cars"])
    assert "NOPRICE" not in regs(state(site, second)["cars"])
    assert post(site, "/api/pick", {"reg": "GOOD", "session": second}).status_code == 200
    assert regs(card["card"] for card in state(site)["picks"]) == ["GOOD"]


def test_a_sale_that_has_passed_is_shown_but_cannot_be_picked(site, monkeypatch):
    upload(site)
    key = site.get("/api/state").json()["files"][0]["id"]
    later = date.today() + timedelta(days=10)
    monkeypatch.setattr(web, "date", type("D", (date,), {"today": staticmethod(lambda: later)}))

    now = state(site, key)

    assert [(car["reg"], car["passed"]) for car in now["cars"]] == [("GOOD", True)]
    reply = post(site, "/api/pick", {"reg": "GOOD", "session": key})
    assert reply.status_code == 400 and "passed" in reply.json()["error"]
    assert now["files"][0]["state"] == "past"


def test_only_the_computer_can_delete_a_session(site):
    upload(site)
    key = site.get("/api/state").json()["files"][0]["id"]
    phone(site, passcode="482913")
    site.app.is_local = lambda address: False

    assert post(site, "/api/session/delete", {"session": key}).status_code in (401, 403)
    assert len(site.app.history.list(date.today())) == 1


def test_a_session_can_be_deleted(site):
    upload(site)
    key = site.get("/api/state").json()["files"][0]["id"]

    assert post(site, "/api/session/delete", {"session": key}).status_code == 200

    assert site.get("/api/state").json()["files"] == []
    assert post(site, "/api/session/delete", {"session": key}).status_code == 404


def test_excel_downloads_the_session_asked_for(site, monkeypatch):
    upload(site)
    key = site.get("/api/state").json()["files"][0]["id"]

    book = openpyxl.load_workbook(io.BytesIO(site.get(f"/api/excel?session={key}").content))

    assert "Shortlist" in book.sheetnames
    assert site.get("/api/excel?session=20200101-000000").status_code == 404


def test_the_history_is_still_there_after_a_restart_and_the_old_single_run_is_kept(site, tmp_path):
    upload(site)
    latest = tmp_path / "output" / "sessions"
    old = site.app.history.get(site.get("/api/state").json()["files"][0]["id"])
    from bidsmart.latest import save_latest
    save_latest(tmp_path / "output" / "latest.pkl", old)

    again = App(tmp_path, Calendar(connected=False))

    assert len(again.state(local=True)["files"]) == 2 and latest.exists()
    assert len(App(tmp_path, Calendar(connected=False)).state(local=True)["files"]) == 2


def test_two_files_make_one_session_named_after_both(site, monkeypatch):
    seen = []
    monkeypatch.setattr(run, "check_export", lambda path, *a, **k: seen.append(path) or [
        Result(make_car(reg="GOOD", event_date=SALE), "scored", 100)])

    reply = upload_files(site, {"one.xlsx": b"1", "two.xlsx": b"22"})

    assert reply.status_code == 202
    (item,) = site.get("/api/state").json()["files"]
    assert item["files"] == ["one.xlsx", "two.xlsx"]
    assert [p.read_bytes() if p.exists() else None for p in seen[0]] == [None, None]  # temporary
    assert [p.name for p in seen[0]] == ["one.xlsx", "two.xlsx"]
    assert state(site)["file"] == "one.xlsx + two.xlsx"


def test_a_file_name_cannot_reach_outside_the_temporary_folder(site, monkeypatch):
    seen = []
    monkeypatch.setattr(run, "check_export", lambda path, *a, **k: seen.append(path) or [])

    upload_files(site, {"..%5C..%5Cevil.xlsx": b"1", "CON.xlsx": b"2"})

    assert [p.name for p in seen[0]] == ["evil.xlsx", "_CON.xlsx"]


@pytest.mark.parametrize("sizes, many", [([1], False), ([1, 5], False), ([9, 9], False), (None, True)])
def test_a_badly_described_upload_is_refused(site, sizes, many):
    files = {f"{n}.xlsx": b"ab" for n in range(5 if many else 2)}

    reply = upload_files(site, files, sizes)

    assert reply.status_code == 400
    assert site.get("/api/state").json()["files"] == []


def test_a_bca_upload_is_read_and_labelled(site, monkeypatch, tmp_path):
    """The real reader, not the stand-in results: only the lookups are faked."""
    path = tmp_path / "bca.xlsx"
    bca_book({"Start Date": f"{SALE:%d/%m} 00:00"}).save(path)
    monkeypatch.setattr(run, "check_export", lambda paths, filters, today, **kwargs: [
        Result(car, "scored", 100) for car in load_export(paths, today)])

    upload(site, path.read_bytes(), "bca.xlsx")

    now = state(site)
    assert now["job"]["error"] is None
    assert now["session"]["auctions"] == ["BCA"]
    every = now["cars"] + [car for group in now["others"] for car in group["cars"]]
    assert [(car["reg"], car["auction"]) for car in every] == [("DE67XYZ", "BCA")]


def test_an_upload_can_be_deleted_from_the_list(site):
    upload(site)
    reg = state(site, site.get("/api/state").json()["files"][0]["id"])["cars"][0]["reg"]
    post(site, "/api/pick", {"reg": reg})

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page()
        page.set_default_timeout(5000)
        page.goto(str(site.base_url))
        page.get_by_role("button", name="Delete export.xlsx").click()
        assert len(site.app.history.list(date.today())) == 1  # asked twice
        page.get_by_role("button", name="Yes, delete export.xlsx").click()
        page.locator(".file").wait_for(state="detached")
        browser.close()

    after = site.get("/api/state").json()
    assert after["files"] == [] and [pick["card"]["reg"] for pick in after["picks"]] == [reg]
