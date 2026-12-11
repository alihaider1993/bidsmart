"""My Picks: the cars chosen to bid on, kept between runs and mirrored in the calendar."""
import json
import threading
from collections.abc import Callable
from datetime import date, datetime
from pathlib import Path

from bidsmart.gcal import CalendarError, event_body


class PickStore:
    def __init__(
        self,
        path: Path,
        calendar,  # connected(), save(event_id, body) -> id, delete(event_id)
        today: Callable[[], date] = date.today,
        email: Callable[[], bool] = lambda: False,
    ):
        self._path, self._calendar = path, calendar
        self._today, self._email = today, email
        self._lock = threading.RLock()
        self.error: str | None = None  # the last calendar problem
        self.problem: str | None = None  # the saved picks could not be read
        self._read_only = False
        self._picks, self._unwanted = self._read()

    def _read(self) -> tuple[dict, list]:
        """A file that cannot be understood is set aside, never written over."""
        try:
            data = json.loads(self._path.read_text(encoding="utf-8"))
            return dict(data["picks"]), list(data["unwanted"])
        except FileNotFoundError:
            pass
        except OSError:
            self._read_only = True
            self.problem = ("Your saved picks could not be opened, so changes are not being "
                            "saved. Close BidSmart and start it again.")
        except (ValueError, KeyError, TypeError):
            kept = self._path.with_name(f"picks-unreadable-{datetime.now():%Y%m%d-%H%M%S}.json")
            self._path.replace(kept)
            self.problem = (f"Your saved picks could not be read, so My Picks starts empty. The old "
                            f"file is kept as output\\{kept.name}: send it to your supplier, and "
                            "check your calendar for old entries.")
        return {}, []

    def all(self) -> list[dict]:
        """Soonest sale first; cars with no sale date last."""
        with self._lock:
            return sorted(
                ({"card": p["card"], "time": p["time"], "in_calendar": p["event"] is not None,
                  "warning": p.get("warning")}
                 for p in self._picks.values()),
                key=lambda p: (p["card"]["sale"] or "9999", p["time"] or "99",
                               p["card"]["place"] or "", p["card"]["reg"]))

    def add(self, card: dict) -> None:
        with self._lock:
            if card["reg"] not in self._picks:
                self._picks[card["reg"]] = {"card": card, "time": "", "event": None, "sent": None}
            self.sync()

    def remove(self, reg: str) -> None:
        with self._lock:
            self._drop(reg)
            self.sync()

    def clear(self) -> None:
        with self._lock:
            for reg in list(self._picks):
                self._drop(reg)
            self.sync()

    def set_time(self, reg: str, sale_time: str) -> None:
        with self._lock:
            if reg in self._picks:
                self._picks[reg]["time"] = sale_time
                self.sync()

    def refresh(self, cards: list[dict]) -> None:
        """Take newer details for cars already picked, and say if one has changed for the worse.

        Without a new bid the old one is kept, marked either "do not bid" or "not rechecked".
        """
        with self._lock:
            for card in cards:
                pick = self._picks.get(card["reg"])
                if pick is None:
                    continue
                stop = card.get("verdict") == "stop"
                if card["max_bid"] and not stop:
                    pick["card"], pick["warning"] = card, None
                    continue
                when_and_where = {key: card[key] for key in ("sale", "lot", "place") if card[key]}
                pick["card"] = {**pick["card"], **when_and_where}
                lead = "Do not bid" if stop else "Not rechecked in the latest file"
                pick["warning"] = {"stop": stop, "text": f"{lead}: {card.get('note') or 'no max bid'}"}
            self.sync()

    def sync(self) -> None:
        """Bring the calendar into step. A failure is kept in .error and retried later."""
        with self._lock:
            self.error = None
            try:
                if self._calendar.connected():
                    self._delete_unwanted()
                    for pick in self._picks.values():
                        self._send(pick)
            except CalendarError as error:
                self.error = str(error)
            finally:
                self._write()

    def _drop(self, reg: str) -> None:
        pick = self._picks.pop(reg, None)
        if pick and pick["event"]:
            self._unwanted.append(pick["event"])

    def _delete_unwanted(self) -> None:
        while self._unwanted:
            self._calendar.delete(self._unwanted[0])
            self._unwanted.pop(0)

    def _send(self, pick: dict) -> None:
        sale = pick["card"]["sale"]
        if sale is None:
            if pick["event"]:  # the date was withdrawn
                self._calendar.delete(pick["event"])
                pick["event"] = pick["sent"] = None
            return
        if date.fromisoformat(sale) < self._today():
            return  # history stays as it was
        body = event_body(pick["card"], pick["time"], self._email(), pick.get("warning"))
        if body != pick["sent"]:
            pick["event"] = self._calendar.save(pick["event"], body)
            pick["sent"] = body

    def _write(self) -> None:
        if self._read_only:
            return
        self._path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self._path.with_suffix(".tmp")
        temporary.write_text(
            json.dumps({"picks": self._picks, "unwanted": self._unwanted}), encoding="utf-8")
        temporary.replace(self._path)
