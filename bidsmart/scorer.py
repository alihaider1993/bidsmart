"""Decide whether a car is dropped, unverified, or scored out of 100.

A car whose only gap is the Manheim grade is scored but kept apart as "ungraded".
"""
import re
from collections import defaultdict
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from pathlib import Path
from typing import Literal

import yaml

from bidsmart.dvla import DvlaResult
from bidsmart.dvsa import DvsaResult, MotTest, mot_expiry
from bidsmart.filters import age_in_years
from bidsmart.models import Car
from bidsmart.motfails import short_advisory

RULES_PATH = Path(__file__).resolve().parent.parent / "config" / "scoring.yaml"


@dataclass(frozen=True)
class Assessment:
    status: Literal["scored", "ungraded", "dropped", "unverified"]
    score: int | None = None
    reasons: list[str] = field(default_factory=list)
    flags: list[str] = field(default_factory=list)


def load_rules(path: Path = RULES_PATH) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def use_mot_mileage(car: Car, dvla: DvlaResult, dvsa: DvsaResult) -> tuple[Car, list[str]]:
    """With no odometer listed, DVLA and DVSA are taken as the checked readings.

    Returns the car with the last MOT mileage, and a note saying so. Otherwise unchanged.
    """
    readings = [test for test in dvsa.tests if test.miles is not None]
    if car.odometer_miles is not None:
        return car, []
    if not (dvla.ok and dvsa.ok and readings):
        return car, []
    latest = readings[-1]
    return (replace(car, odometer_miles=latest.miles),
            [f"Miles are from the MOT on {latest.date:%d/%m/%Y}, not the listing"])


def score_car(car: Car, dvla: DvlaResult, dvsa: DvsaResult, today: date, rules: dict) -> Assessment:
    flags = _flags(car, dvla, today, rules) + _note_flags(car, rules)
    drops = _drop_reasons(car, dvla, dvsa, rules)
    if drops:
        return Assessment("dropped", reasons=drops, flags=flags)
    no_grade = ["No vehicle grade in the listing"] if car.grade is None else []
    unknown = _unverified_reasons(car, dvla, dvsa)
    if unknown:
        return Assessment("unverified", reasons=no_grade + unknown, flags=flags)
    penalties = _penalties(car, dvsa.tests, today, rules)
    score = max(100 - sum(points for points, _ in penalties), 0)
    reasons = [f"{why} (-{points})" for points, why in penalties]
    return Assessment("ungraded" if no_grade else "scored", score, reasons, flags)


def _drop_reasons(car: Car, dvla: DvlaResult, dvsa: DvsaResult, rules: dict) -> list[str]:
    reasons = []
    if car.vcar and car.vcar != "No":
        reasons.append(f"Write-off marker: {car.vcar}")
    notes = ", ".join(car.notes)
    reasons += [f"BCA says: {rule['reason']}" for rule in rules["serious_notes"]
                if re.search(rule["pattern"], notes, re.IGNORECASE)]
    if dvla.ok and dvla.marked_for_export:
        reasons.append("DVLA shows it is marked for export")
    # No record is the owner's reason to leave a car out; a busy service is not.
    reasons += [lookup.error for lookup in (dvla, dvsa) if lookup.no_record]

    tolerance = rules["mileage_tolerance"]
    readings = [test for test in dvsa.tests if test.miles is not None]
    highest = None
    for test in readings:
        if highest and test.miles < highest.miles - tolerance:
            reasons.append(
                f"MOT mileage went down: {highest.miles:,} on {highest.date:%d/%m/%Y}, "
                f"then {test.miles:,} on {test.date:%d/%m/%Y}")
            break
        if highest is None or test.miles > highest.miles:
            highest = test

    if readings and car.odometer_miles is not None:
        latest = readings[-1]
        if car.odometer_miles < latest.miles - tolerance:
            reasons.append(
                f"Listed odometer {car.odometer_miles:,} is below the MOT reading of "
                f"{latest.miles:,} on {latest.date:%d/%m/%Y}")
    return reasons


def _unverified_reasons(car: Car, dvla: DvlaResult, dvsa: DvsaResult) -> list[str]:
    reasons = []
    if car.odometer_miles is None:
        reasons.append("No odometer reading in the listing")
    if not dvla.ok:
        reasons.append(dvla.error or "DVLA check failed")
    if not dvsa.ok:
        reasons.append(dvsa.error or "MOT history check failed")
    return reasons


def _flags(car: Car, dvla: DvlaResult, today: date, rules: dict) -> list[str]:
    flags = []
    if dvla.colour and car.colour and dvla.colour not in car.colour:
        flags.append(f"Colour differs: listed {car.colour}, DVLA says {dvla.colour}")
    # BCA does not say who holds the V5; its notes say when there is a problem.
    if car.auction == "Manheim" and car.v5 not in rules["v5_held"]:
        flags.append("V5 is not held by Manheim")
    if car.event_date == today:
        flags.append("Sale is today: check the time")
    return flags


def _note_flags(car: Car, rules: dict) -> list[str]:
    """BCA's other notes, in its own words. Serious ones are already the reason for a drop."""
    return [f"BCA: {note}" for note in car.notes
            if not any(re.search(rule["pattern"], note, re.IGNORECASE)
                       for rule in rules["serious_notes"])]


def _penalties(car: Car, tests: tuple[MotTest, ...], today: date, rules: dict) -> list[tuple[int, str]]:
    found = []
    age = age_in_years(car, today)

    grade = car.grade or rules["ungraded_as_grade"]
    if grade in rules["grade_points"]:
        why = f"Grade {grade}" if car.grade else f"Not graded: scored as grade {grade}"
        found.append((rules["grade_points"][grade], why))

    fail_rule = rules["mot_fails"]
    since = today - timedelta(days=round(fail_rule["years"] * 365.25))
    fails = [t for t in tests if not t.passed and not t.fixed_on_site and t.date >= since]
    if len(fails) >= fail_rule["count"]:
        found.append((fail_rule["points"], f"{len(fails)} MOT fails in {fail_rule['years']} years"))

    advisory_rule = rules["repeat_advisory"]
    years_seen = defaultdict(set)
    for test in tests:
        for text in test.advisories:
            if not any(re.search(note, text, re.IGNORECASE) for note in rules["ignore_advisories"]):
                years_seen[text].add(test.date.year)
    repeated = [text for text, years in years_seen.items() if len(years) >= advisory_rule["years"]]
    left = advisory_rule["max_points"]
    for text in repeated:
        points = min(advisory_rule["points_each"], left)
        if points:
            found.append((points, f"Repeated advisory: {short_advisory(text)}"))
            left -= points

    if age >= rules["mot_exempt_years"] and _has_gap(tests, today, rules["mot_gap"]):
        found.append((rules["mot_gap"]["points"], "Gap in MOT history"))
    if car.odometer_warranted is False:
        found.append((rules["not_warranted_points"], "Odometer not warranted"))
    if not car.services and not car.service_history:
        found.append((rules["no_service_points"], "No service history"))

    mileage_rule = rules["high_mileage"]
    if car.odometer_miles / max(age, 1) > mileage_rule["miles_per_year"]:
        found.append((mileage_rule["points"],
                      f"Over {mileage_rule['miles_per_year']:,} miles a year"))

    keeper_rule = rules["keepers"]
    extra = (car.keepers or 0) - keeper_rule["allowed"]
    if extra > 0:
        found.append((extra * keeper_rule["points_each"], f"{car.keepers} keepers"))

    due_rule = rules["mot_due"]
    expiry = mot_expiry(car.mot_expiry, tests)
    if expiry and (expiry - today).days <= due_rule["days"]:
        state = "expired" if expiry < today else "due"
        found.append((due_rule["points"], f"MOT {state} {expiry:%d/%m/%Y}"))
    return found


def _has_gap(tests: tuple[MotTest, ...], today: date, rule: dict) -> bool:
    """Too long between one MOT and the next, or since the last one."""
    if not tests:
        return True
    dates = [test.date for test in tests] + [today]
    for earlier, later in zip(dates, dates[1:]):
        allowed = rule["days"]
        due = earlier + timedelta(days=365)
        if rule["extension_due_from"] <= due <= rule["extension_due_to"]:
            allowed += rule["extension_days"]
        if (later - earlier).days > allowed:
            return True
    return False
