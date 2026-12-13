"""BidSmart's own web page, served from this computer."""
import hashlib
import hmac
import json
import re
import secrets
import socket
import tempfile
import threading
import time
import traceback
from dataclasses import asdict, replace
from datetime import date
from http import HTTPStatus
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from bidsmart import run
from bidsmart import settings as store
from bidsmart.advert_check import check_adverts
from bidsmart.claude import Claude
from bidsmart.dvla import DvlaAuthError
from bidsmart.dvsa import DvsaAuthError
from bidsmart.filters import Filters
from bidsmart.gcal import CalendarError
from bidsmart.history import SessionStore
from bidsmart.latest import Latest
from bidsmart.loader import NotAManheimExport
from bidsmart.money import Settings, default_settings
from bidsmart.output import write_excel, write_picks
from bidsmart.picks import PickStore
from bidsmart.ranking import load_money_rules, rank
from bidsmart.risk import write_notes
from bidsmart.shortlist import apply_typed_price

STATIC = Path(__file__).resolve().parent / "web_static"
PAGES = {"/": ("index.html", "text/html; charset=utf-8"),
         "/app.js": ("app.js", "text/javascript; charset=utf-8"),
         "/app.css": ("app.css", "text/css; charset=utf-8"),
         "/logo.png": ("logo.png", "image/png")}
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
MAX_UPLOAD = 10 * 1024 * 1024
MAX_FILES = 4  # Manheim gives at most 500 cars a download
MAX_FROM_PHONE = 4096
MAX_TRIES, LOCK_SECONDS = 5, 15 * 60
ADVERT_CHECKS = ("off", "compare", "use")
CLAUDE_FAILED = "Claude could not be used, so some notes or advert checks are missing."
# Only the PC running BidSmart may do these.
LOCAL_ONLY = {"/api/upload", "/api/settings", "/api/google/connect", "/api/google/disconnect",
              "/api/session/delete"}


class Refused(Exception):
    def __init__(self, message: str, status: HTTPStatus = HTTPStatus.BAD_REQUEST):
        super().__init__(message)
        self.status = status


class App:
    """Everything the page can ask for."""

    def __init__(self, root: Path, calendar, make_claude=None):
        self.make_claude = make_claude or (lambda: Claude(root / "cache"))
        self.rules = load_money_rules()
        output = root / "output"
        self.settings_path = output / "settings.json"
        self.history = SessionStore(output / "sessions")
        self.history.import_single_run(output / "latest.pkl")  # kept by an earlier version
        self.calendar = calendar
        self.picks = PickStore(output / "picks.json", calendar,
                               email=lambda: store.load_options(self.settings_path)["email"])
        self.job = {"running": False, "message": "", "error": None, "session": None}
        self._lock = threading.RLock()
        self.sessions: set[str] = set()
        self._tries: dict[str, tuple[int, float]] = {}
        self._signing_in = threading.Lock()  # one guess at a time
        self.on_phone_change = lambda: None

    @staticmethod
    def is_local(address: str) -> bool:
        return address in ("127.0.0.1", "::1")

    # --- what the page shows ---

    def settings(self) -> Settings:
        return store.load_settings(self.settings_path) or default_settings(self.rules)

    def state(self, local: bool, session: str | None = None) -> dict:
        """Everything the page shows. The cars are those of the upload asked for, if one is."""
        with self._lock:
            today = date.today()
            files = self.history.list(today)
            latest = self._open(session)[1] if session else None
            cars, others = latest.cards(self.rules, today) if latest else ([], [])
            data = {
                "local": local, "job": dict(self.job), "cars": cars, "others": others,
                "files": files,
                "session": next((item for item in files if item["id"] == session), None),
                "file": latest.file if latest else None,
                "blocked": bool(latest and latest.blocked),
                "claude_problem": latest.claude_problem if latest else None,
                "lower": self.rules["shortlist_defaults"]["lower_section_below"],
                "picks": self.picks.all(), "picks_problem": self.picks.problem,
                "calendar": {"available": self.calendar.available(),
                             "connected": self.calendar.connected(), "error": self.picks.error},
            }
            if local:
                options = store.load_options(self.settings_path)
                values = asdict(self.settings())
                values["discount"] = round(values["discount"] * 100, 2)
                data["settings"] = {
                    **values, **{k: options[k] for k in
                                 ("min_age", "max_age", "max_miles", "include", "exclude", "email",
                                  "risk_notes", "advert_check")},
                    "phone_on": options["passcode"] is not None,
                    "phone_address": lan_address()}
            return data

    # --- the daily run ---

    def start_run(self, files: list[tuple[str, bytes]]) -> None:
        """Check one or more Manheim files together, as a single upload."""
        with self._lock:
            if self.job["running"]:
                raise Refused("A file is already being checked.", HTTPStatus.CONFLICT)
            self.job = {"running": True, "message": "Reading the file", "error": None, "session": None}
        threading.Thread(target=self._run, args=(files,), daemon=True).start()

    def _run(self, files: list[tuple[str, bytes]]) -> None:
        error = key = None
        try:
            missing = run.missing_keys()
            if missing:
                raise Refused("These keys are missing from the .env file: " + ", ".join(missing))
            key = self._build(files)
        except (Refused, NotAManheimExport, DvlaAuthError, DvsaAuthError) as problem:
            error = str(problem)
        except Exception as problem:  # shown on the page; the details stay in the window
            traceback.print_exc()
            error = (f"Something went wrong ({type(problem).__name__}). Try again, and tell "
                     "your supplier if it repeats.")
        self.job = {"running": False, "message": "", "error": error, "session": key}

    def _build(self, files: list[tuple[str, bytes]]) -> str:
        """Check, price and keep the cars as a new session; returns its id."""
        options = store.load_options(self.settings_path)
        filters = Filters(options["min_age"], options["max_age"], options["max_miles"],
                          _makes(options["include"]), _makes(options["exclude"]))
        defaults = self.rules["shortlist_defaults"]

        def checked(done: int, total: int) -> None:
            self.job["message"] = f"Checking MOT and DVLA: {done} of {total}"

        def searching(number: int, car) -> None:
            self.job["message"] = f"AutoTrader search {number}: {car.make} {car.model} ({car.reg})"

        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            paths = []
            for number, (name, content) in enumerate(files):
                path = Path(folder) / str(number) / _disk_name(name)
                path.parent.mkdir()
                path.write_bytes(content)
                paths.append(path)
            results = run.check_export(
                paths if len(paths) > 1 else paths[0], filters, date.today(), on_progress=checked)
        ranked = rank(results, date.today(), defaults["older_group_age"])
        claude = None
        if options["risk_notes"] or options["advert_check"] != "off":
            claude = self.make_claude()
        check = None
        if options["advert_check"] != "off":
            check = lambda car, adverts: _guarded(claude, None, check_adverts, car, adverts, claude)
        settings = self.settings()
        shortlist, blocked = run.price_cars(
            ranked, settings, self.rules, searching, check, options["advert_check"] == "use")
        notes = {}
        if options["risk_notes"]:
            self.job["message"] = f"Claude is writing notes on {len(shortlist.cars)} cars"
            notes = _guarded(claude, {}, write_notes, shortlist.cars, claude)
        names = tuple(name for name, _ in files)
        return self._keep(Latest(shortlist, results, " + ".join(names), blocked, settings, notes,
                                 claude.problem if claude else None), names=names)

    def _keep(self, latest: Latest, key: str | None = None, names: tuple[str, ...] = (),
              only: str | None = None) -> str:
        """Save a new upload (no key) or changes to one. Picks take the newer details.

        With only, just that car's details are taken, so an old upload cannot overwrite
        what a newer one said about the other cars.
        """
        with self._lock:
            if key:
                self.history.update(key, latest)
            else:
                key = self.history.add(names, latest)
        cars, others = latest.cards(self.rules, date.today())
        every = cars + [car for group in others for car in group["cars"]]
        self.picks.refresh([car for car in every if only in (None, car["reg"])])
        return key

    def _open(self, session: str | None) -> tuple[str, Latest]:
        """An upload by id, or the newest when none is named."""
        key = session or next((item["id"] for item in self.history.list(date.today())), None)
        latest = self.history.get(key) if key else None
        if latest is None:
            raise Refused("That upload is no longer kept." if session else "Upload a file first.",
                          HTTPStatus.NOT_FOUND)
        return key, latest

    # --- actions ---

    def pick(self, reg: str, session: str | None = None) -> None:
        cars, others = self._open(session)[1].cards(self.rules, date.today())
        every = cars + [car for group in others for car in group["cars"]]
        found = next((car for car in every if car["reg"] == reg and car["max_bid"]), None)
        if found is None:
            raise Refused("That car has no max bid, so it cannot be picked.")
        if found["passed"]:
            raise Refused("The sale for that car has passed, so it cannot be picked.")
        self.picks.add(found)

    def set_time(self, reg: str, sale_time: str) -> None:
        if sale_time and not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", sale_time):
            raise Refused("Type the time as hours and minutes.")
        self.picks.set_time(reg, sale_time)

    def type_price(self, reg: str, price: object, session: str | None = None) -> None:
        if not isinstance(price, int) or not 0 < price <= 1_000_000:
            raise Refused("Type the price in whole pounds.")
        key, latest = self._open(session)
        shortlist = latest.shortlist
        try:
            updated = apply_typed_price(shortlist, reg, price, self.settings(), self.rules)
        except StopIteration:
            raise Refused("That car cannot be given a price.") from None
        if updated is shortlist:
            raise Refused("No max bid is possible: this car has no VAT type.")
        self._keep(replace(latest, shortlist=updated, notes=self._with_note(latest, updated, reg)),
                   key, only=reg)

    def _with_note(self, latest: Latest, shortlist, reg: str) -> dict:
        """The notes, with one for a car that a typed price has just put on the list."""
        notes = latest.notes or {}
        new = [line for line in shortlist.cars if line.result.car.reg == reg and reg not in notes]
        if not new or not store.load_options(self.settings_path)["risk_notes"]:
            return notes
        run.missing_keys()  # loads .env, for the Claude key
        claude = self.make_claude()
        return {**notes, **_guarded(claude, {}, write_notes, new, claude)}

    def save_form(self, form: dict) -> None:
        def whole(key: str, blank: bool = False) -> int | None:
            value = form.get(key)
            if blank and value in (None, ""):
                return None
            if isinstance(value, bool) or not isinstance(value, (int, float)) or value < 0:
                raise Refused(f"Check the number for {key.replace('_', ' ')}.")
            return int(value)

        postcode = str(form.get("postcode") or "").strip()
        discount = form.get("discount")
        if not postcode:
            raise Refused("Enter your postcode.")
        if not isinstance(discount, (int, float)) or not 0 <= discount <= 50:
            raise Refused("The amount taken off must be between 0 and 50 per cent.")
        passcode = str(form.get("passcode") or "")
        if passcode and len(passcode) < 6:
            raise Refused("The phone passcode needs at least 6 characters.")
        advert_check = form.get("advert_check")
        if advert_check not in (None, *ADVERT_CHECKS):
            raise Refused("Choose what to do with the advert check.")
        settings = Settings(whole("transport"), whole("preparation"), discount / 100,
                            whole("max_bid_limit"), postcode, whole("min_bid"))
        options = store.load_options(self.settings_path)
        options.update(
            min_age=whole("min_age", blank=True), max_age=whole("max_age", blank=True),
            max_miles=whole("max_miles", blank=True), include=str(form.get("include") or ""),
            exclude=str(form.get("exclude") or ""), email=bool(form.get("email")),
            risk_notes=bool(form.get("risk_notes", options["risk_notes"])),
            advert_check=advert_check or options["advert_check"])
        if passcode:
            options["passcode"] = _hashed(passcode, secrets.token_hex(16))
        if form.get("phone_off"):
            options["passcode"] = None
        if passcode or form.get("phone_off"):
            self.sessions.clear()  # signed-in phones must sign in again
        store.save_settings(self.settings_path, settings, options)
        self.on_phone_change()
        self.picks.sync()  # email reminders may have been switched

    def log_in(self, address: str, passcode: str) -> str:
        with self._signing_in:
            return self._check_passcode(address, passcode)

    def _check_passcode(self, address: str, passcode: str) -> str:
        saved = store.load_options(self.settings_path)["passcode"]
        tries, since = self._tries.get(address, (0, 0.0))
        if time.monotonic() - since > LOCK_SECONDS:
            tries = 0
        if tries >= MAX_TRIES:
            raise Refused("Too many wrong passcodes. Wait 15 minutes.", HTTPStatus.TOO_MANY_REQUESTS)
        if not hmac.compare_digest(_hashed(passcode, saved["salt"])["hash"], saved["hash"]):
            self._tries[address] = (tries + 1, time.monotonic())
            raise Refused("That passcode is wrong.", HTTPStatus.UNAUTHORIZED)
        self._tries.pop(address, None)
        token = secrets.token_urlsafe(32)
        self.sessions.add(token)
        return token

    def delete_session(self, session: str) -> None:
        if not self.history.delete(session):
            raise Refused("That upload is no longer kept.", HTTPStatus.NOT_FOUND)

    def excel(self, session: str | None = None) -> bytes:
        latest = self._open(session)[1]
        results = latest.results
        return _workbook(lambda path: write_excel(
            latest.shortlist, [r for r in results if r.status == "unverified"],
            [r for r in results if r.status == "dropped"], path, notes=latest.notes))

    def picks_excel(self) -> bytes:
        return _workbook(lambda path: write_picks(self.picks.all(), path))


def _guarded(claude, missing, work, *args):
    """Claude's part must never stop a run: on any failure, go on without it."""
    try:
        return work(*args)
    except Exception:  # the details stay in the window
        traceback.print_exc()
        claude.problem = claude.problem or CLAUDE_FAILED
        return missing


def _disk_name(name: str) -> str:
    """A name safe to write in a temporary folder, wherever the browser got it from."""
    safe = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", Path(name).name).strip(" .") or "export.xlsx"
    return "_" + safe if re.fullmatch(r"(?i)(con|prn|aux|nul|com\d|lpt\d)(\..*)?", safe) else safe


def _makes(text: str) -> tuple[str, ...]:
    return tuple(name.strip() for name in text.split(",") if name.strip())


def _hashed(passcode: str, salt: str) -> dict:
    digest = hashlib.pbkdf2_hmac("sha256", passcode.encode(), bytes.fromhex(salt), 200_000)
    return {"salt": salt, "hash": digest.hex()}


def _workbook(write) -> bytes:
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        path = Path(folder) / "download.xlsx"
        write(path)
        return path.read_bytes()


def lan_address() -> str | None:
    """This computer's address on the local network. Sends nothing."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        try:
            probe.connect(("192.0.2.1", 9))
            return probe.getsockname()[0]
        except OSError:
            return None


class Server(ThreadingHTTPServer):
    # On Windows, reuse would let a second copy share the port.
    allow_reuse_address = False
    daemon_threads = True

    def __init__(self, app: App, host: str, port: int):
        self.app = app
        super().__init__((host, port), Handler)
        names = {"localhost", "127.0.0.1", socket.gethostname().lower(), lan_address()}
        self.hosts = {name for name in names if name}


def make_server(app: App, host: str, port: int) -> Server:
    return Server(app, host, port)


class Listeners:
    """The page on this computer, and on the office network while a passcode is set."""

    def __init__(self, app: App, port: int, make=make_server, address=lan_address):
        self._app, self._port, self._make, self._address = app, port, make, address
        self._lock = threading.Lock()
        self.local = make(app, "127.0.0.1", port)
        self._phone = None
        app.on_phone_change = self.update
        self.update()

    def update(self) -> None:
        with self._lock:
            wanted = store.load_options(self._app.settings_path)["passcode"] is not None
            host = self._address() if wanted else None
            if host and self._phone is None:
                try:
                    self._phone = self._make(self._app, host, self._port)
                except OSError as error:
                    print(f"Phone access could not start: {error}")
                    return
                threading.Thread(target=self._phone.serve_forever, daemon=True).start()
            elif not wanted and self._phone is not None:
                self._phone.shutdown()
                self._phone.server_close()
                self._phone = None

    def serve(self) -> None:
        self.local.serve_forever()


class Handler(BaseHTTPRequestHandler):
    server: Server
    timeout = 30  # a device that goes quiet does not hold a thread for ever

    def log_message(self, *args) -> None:
        pass  # the window the customer sees stays quiet

    def do_GET(self) -> None:
        self._answer(self._get)

    def do_POST(self) -> None:
        self._answer(self._post)

    def _answer(self, handle) -> None:
        try:
            # A web page elsewhere cannot reach us under another name.
            host = (self.headers.get("Host") or "").rsplit(":", 1)[0].lower()
            if host not in self.server.hosts:
                raise Refused("Unknown address.", HTTPStatus.FORBIDDEN)
            handle(urlsplit(self.path))
        except Refused as refusal:
            self._json({"error": str(refusal)}, refusal.status)
        except CalendarError as error:
            self._json({"error": str(error)}, HTTPStatus.BAD_GATEWAY)
        except (BrokenPipeError, ConnectionError):
            pass
        except Exception:
            traceback.print_exc()
            self._json({"error": "Something went wrong."}, HTTPStatus.INTERNAL_SERVER_ERROR)

    def _local(self) -> bool:
        return self.server.app.is_local(self.client_address[0])

    def _require_access(self) -> None:
        """This PC is trusted; another device needs a passcode to be set, then given."""
        if self._local():
            return
        if store.load_options(self.server.app.settings_path)["passcode"] is None:
            raise Refused("Phone access is switched off on the BidSmart computer.",
                          HTTPStatus.FORBIDDEN)
        cookie = SimpleCookie(self.headers.get("Cookie", "")).get("bidsmart")
        if cookie is None or cookie.value not in self.server.app.sessions:
            raise Refused("Enter the passcode.", HTTPStatus.UNAUTHORIZED)

    def _get(self, url) -> None:
        app = self.server.app
        if url.path in PAGES:
            name, kind = PAGES[url.path]
            return self._send(HTTPStatus.OK, (STATIC / name).read_bytes(), kind)
        if url.path == "/api/ping":
            return self._json({"bidsmart": True})
        if url.path == "/oauth":
            return self._oauth(parse_qs(url.query))
        self._require_access()
        session = parse_qs(url.query).get("session", [None])[0]
        if url.path == "/api/state":
            return self._json(app.state(self._local(), session))
        if url.path == "/api/excel":
            return self._file(app.excel(session), f"shortlist-{date.today():%Y-%m-%d}.xlsx")
        if url.path == "/api/picks.xlsx":
            return self._file(app.picks_excel(), f"my-picks-{date.today():%Y-%m-%d}.xlsx")
        raise Refused("Not found.", HTTPStatus.NOT_FOUND)

    def _post(self, url) -> None:
        app, path = self.server.app, url.path
        length = int(self.headers.get("Content-Length") or 0)
        if not 0 <= length <= (MAX_UPLOAD if self._local() else MAX_FROM_PHONE):
            self._discard(min(length, MAX_UPLOAD))
            raise Refused("That file is too big.", HTTPStatus.REQUEST_ENTITY_TOO_LARGE)
        # Read before refusing anything: Windows drops a reply to a half-read request.
        body = self.rfile.read(length)
        # Another website cannot add this header without permission we never give.
        if self.headers.get("X-BidSmart") != "1":
            raise Refused("Not allowed.", HTTPStatus.FORBIDDEN)
        if path == "/api/login":
            return self._log_in(body)
        self._require_access()
        if path in LOCAL_ONLY and not self._local():
            raise Refused("Do this on the BidSmart computer.", HTTPStatus.FORBIDDEN)
        if path == "/api/upload":
            app.start_run(_uploaded(parse_qs(url.query), body))
            return self._json({"started": True}, HTTPStatus.ACCEPTED)
        data = _object(body)
        session = None if data.get("session") is None else str(data["session"])
        if path == "/api/pick":
            app.pick(str(data.get("reg")), session)
        elif path == "/api/unpick":
            app.picks.remove(str(data.get("reg")))
        elif path == "/api/clear":
            app.picks.clear()
        elif path == "/api/sync":
            app.picks.sync()
        elif path == "/api/time":
            app.set_time(str(data.get("reg")), str(data.get("time") or ""))
        elif path == "/api/price":
            app.type_price(str(data.get("reg")), data.get("price"), session)
        elif path == "/api/session/delete":
            app.delete_session(str(data.get("session")))
        elif path == "/api/settings":
            app.save_form(data)
        elif path == "/api/google/connect":
            port = self.server.server_address[1]
            return self._json({"url": app.calendar.sign_in_url(f"http://127.0.0.1:{port}/oauth")})
        elif path == "/api/google/disconnect":
            app.calendar.disconnect()
        else:
            raise Refused("Not found.", HTTPStatus.NOT_FOUND)
        self._json({"ok": True})

    def _discard(self, length: int) -> None:
        while length > 0:
            chunk = self.rfile.read(min(length, 65536))
            if not chunk:
                return
            length -= len(chunk)

    def _log_in(self, body: bytes) -> None:
        app = self.server.app
        if store.load_options(app.settings_path)["passcode"] is None:
            raise Refused("Phone access is switched off.", HTTPStatus.FORBIDDEN)
        token = app.log_in(self.client_address[0], str(_object(body).get("passcode") or ""))
        self._json({"ok": True}, cookie=f"bidsmart={token}; HttpOnly; SameSite=Strict; Path=/")

    def _oauth(self, query: dict) -> None:
        """Google sends the browser back here after the owner signs in."""
        if not self._local():
            raise Refused("Do this on the BidSmart computer.", HTTPStatus.FORBIDDEN)
        message = "Google Calendar is connected."
        try:
            if "code" not in query:
                raise CalendarError("Google Calendar was not connected.")
            self.server.app.calendar.finish_sign_in(query["code"][0], query.get("state", [""])[0])
            self.server.app.picks.sync()
        except CalendarError as error:
            message = str(error)
        text = f"<!DOCTYPE html><meta charset=utf-8><title>BidSmart</title><p>{message}</p>"
        text += '<p><a href="/">Back to BidSmart</a></p>'
        self._send(HTTPStatus.OK, text.encode(), "text/html; charset=utf-8")

    def _json(self, data: dict, status: HTTPStatus = HTTPStatus.OK, cookie: str | None = None) -> None:
        self._send(status, json.dumps(data).encode(), "application/json", cookie=cookie)

    def _file(self, data: bytes, name: str) -> None:
        self._send(HTTPStatus.OK, data, XLSX, attachment=name)

    def _send(self, status, data: bytes, kind: str, cookie=None, attachment=None) -> None:
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; frame-ancestors 'none'; base-uri 'none'")
        if cookie:
            self.send_header("Set-Cookie", cookie)
        if attachment:
            self.send_header("Content-Disposition", f'attachment; filename="{attachment}"')
        self.end_headers()
        self.wfile.write(data)


def _uploaded(query: dict, body: bytes) -> list[tuple[str, bytes]]:
    """The files in one upload body: name=..&size=.. pairs, in order, joined end to end."""
    names = [Path(name).name or "export.xlsx" for name in query.get("name", ["export.xlsx"])]
    try:
        sizes = [int(size) for size in query["size"]] if "size" in query else [len(body)]
    except ValueError:
        sizes = []
    if (not 1 <= len(names) <= MAX_FILES or len(sizes) != len(names)
            or min(sizes, default=-1) < 0 or sum(sizes) != len(body)):
        raise Refused("The files were not sent properly. Try again, with no more than "
                      f"{MAX_FILES} files.")
    ends = [sum(sizes[:number + 1]) for number in range(len(sizes))]
    return [(name, body[end - size:end]) for name, size, end in zip(names, sizes, ends)]


def _object(body: bytes) -> dict:
    try:
        data = json.loads(body or b"{}")
    except ValueError:
        data = None
    if not isinstance(data, dict):
        raise Refused("The request was not understood.")
    return data
