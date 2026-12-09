"""Fake cars and lookup results. The default car is clean and scores 100."""
from datetime import date

from bidsmart.dvla import DvlaResult
from bidsmart.dvsa import DvsaResult, MotTest
from bidsmart.models import Car

TODAY = date(2026, 12, 9)


def make_car(**changes) -> Car:
    values = dict(
        reg="AB18CDE", reg_date=date(2018, 9, 30), make="FORD", model="KUGA",
        odometer_warranted=True, odometer_miles=60_000, colour="GREY", vcar="No",
        v5="With Manheim", grade=2, keepers=2, services=4, mot_expiry=date(2027, 9, 29),
        event_date=date(2026, 12, 14),
    )
    return Car(**{**values, **changes})


def make_dvla(**changes) -> DvlaResult:
    return DvlaResult(**{"ok": True, "colour": "GREY", **changes})


def make_mot(day: date, miles=None, passed=True, advisories=(), fixed_on_site=False) -> MotTest:
    return MotTest(date=day, passed=passed, miles=miles, advisories=tuple(advisories),
                   fixed_on_site=fixed_on_site)


def yearly_tests() -> list[MotTest]:
    return [make_mot(date(year, 9, 20), miles=miles) for year, miles in
            ((2021, 22_000), (2022, 30_000), (2023, 38_000), (2024, 45_000),
             (2025, 52_000), (2026, 59_000))]


def make_dvsa(tests=None, **changes) -> DvsaResult:
    tests = yearly_tests() if tests is None else tests
    return DvsaResult(**{"ok": True, "tests": tuple(sorted(tests, key=lambda t: t.date)), **changes})
