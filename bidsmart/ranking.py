"""Repair allowance for a car, and the order in which cars are priced."""
from datetime import date
from itertools import zip_longest
from pathlib import Path

import yaml

from bidsmart.filters import age_in_years
from bidsmart.graph import Result

MONEY_PATH = Path(__file__).resolve().parent.parent / "config" / "money.yaml"


def load_money_rules(path: Path = MONEY_PATH) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def repair_amount(grade: int | None, rules: dict) -> int | None:
    """None means no allowance is known, so no max bid can be worked out."""
    return rules["repairs_by_grade"].get(grade)


def rank(
    results: list[Result], today: date, older_age: int, status: str = "scored"
) -> list[Result]:
    """Cars with this status, in the order to price them.

    Older and newer cars take turns, older first, so the searches cover both ends
    of the customer's price range. Within a group: score, grade, newer, fewer miles.
    """
    scored = sorted(
        (result for result in results if result.status == status),
        key=lambda r: (-r.score, r.car.grade or 0, -r.car.reg_date.toordinal(), r.car.odometer_miles))
    older = [r for r in scored if age_in_years(r.car, today) >= older_age]
    newer = [r for r in scored if age_in_years(r.car, today) < older_age]
    return [r for pair in zip_longest(older, newer) for r in pair if r is not None]
