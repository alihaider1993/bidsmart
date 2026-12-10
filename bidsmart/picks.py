"""My Picks: the cars chosen to bid on, kept between runs and mirrored in the calendar."""
import json
import threading
from collections.abc import Callable
from datetime import date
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
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            self._picks, self._unwanted = dict(data["picks"]), list(data["unwanted"])
        except (OSError, ValueError, KeyError, TypeError):
            self._picks, self._unwanted = {}, []

    def all(self) -> list[dict]:
        """Soonest sale first; cars with no sale date last."""
        with self._lock:
            return sorted(
                ({"card": p["card"], "time": p["time"], "in_calendar": p["event"] is not None}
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
        """Take newer details, such as a sale date or bid, for cars already picked."""
        with self._lock:
            for card in cards:
                if card["reg"] in self._picks and card["max_bid"]:
                    self._picks[card["reg"]]["card"] = card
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
        body = event_body(pick["card"], pick["time"], self._email())
        if body != pick["sent"]:
            pick["event"] = self._calendar.save(pick["event"], body)
            pick["sent"] = body

    def _write(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self._path.with_suffix(".tmp")
        temporary.write_text(
            json.dumps({"picks": self._picks, "unwanted": self._unwanted}), encoding="utf-8")
        temporary.replace(self._path)
