"""The last run's results, kept so a restart does not lose them."""
import pickle
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from bidsmart.cards import card
from bidsmart.graph import Result
from bidsmart.money import Settings
from bidsmart.shortlist import Line, Shortlist


@dataclass(frozen=True)
class Latest:
    shortlist: Shortlist
    results: list[Result]
    file: str
    blocked: bool
    # Plain None defaults, so runs saved by an earlier version still load.
    settings: Settings | None = None  # the ones the bids were worked out with
    notes: dict | None = None  # Claude's RiskNote by registration
    claude_problem: str | None = None

    def cards(self, rules: dict, today: date) -> tuple[list[dict], list[dict]]:
        """The cards to bid on, and the other cars in titled groups.

        A car whose sale has passed since the run is still shown, marked "passed".
        """
        notes = self.notes or {}

        def show(line: Line) -> dict:
            sale = line.result.car.event_date
            return {**card(line, rules, notes.get(line.result.car.reg), self.settings),
                    "passed": bool(sale and sale < today)}

        ahead = self.shortlist.cars
        groups = [
            ("No grade, not on the list", self.shortlist.not_graded),
            ("Left off the list", self.shortlist.left_out),
            ("Could not be checked", [Line(r) for r in self.results if r.status == "unverified"]),
            ("Dropped", [Line(r) for r in self.results if r.status == "dropped"]),
        ]
        return ([show(line) for line in ahead],
                [{"title": title, "cars": [show(line) for line in lines]}
                 for title, lines in groups if lines])


def save_latest(path: Path, latest: Latest) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(pickle.dumps(latest))


def load_latest(path: Path) -> Latest | None:
    """None if there is no run yet, or it was saved by a version this one cannot read.

    The file is only ever written by save_latest, into BidSmart's own folder.
    """
    try:
        latest = pickle.loads(path.read_bytes())
        return latest if isinstance(latest, Latest) else None
    except Exception:  # any unreadable file means starting afresh
        return None
