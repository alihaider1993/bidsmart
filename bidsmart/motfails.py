"""MOT fails in a few words, by year, for the customer's spreadsheet."""
import re
from pathlib import Path

import yaml

from bidsmart.dvsa import MotTest

WORDING_PATH = Path(__file__).resolve().parent.parent / "config" / "mot_wording.yaml"
WORDING = yaml.safe_load(WORDING_PATH.read_text(encoding="utf-8"))["phrases"]
# Faults that failed the test. Those fixed at the station (PRS) are not counted,
# and neither are advisories or minor faults.
FAIL_TYPES = ("DANGEROUS", "MAJOR", "FAIL")
POSITIONS = r"\b(nearside|offside|front|rear|inner|outer|central|lower|upper)\b"


def short_fault(text: str) -> str:
    for pattern, phrase in WORDING:
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            return match.expand(phrase).capitalize()
    plain = re.sub(POSITIONS, "", text.split(" (")[0], flags=re.IGNORECASE)
    return " ".join(plain.split()[:5]).capitalize()


def fail_summary(tests: tuple[MotTest, ...]) -> str:
    """One line per year with a fail, newest first."""
    if not tests:
        return "No MOT history"
    by_year: dict[int, dict[str, None]] = {}  # a dict keeps order and drops repeats
    for test in sorted(tests, key=lambda test: test.date, reverse=True):
        for kind, text in test.defects:
            if kind in FAIL_TYPES:
                by_year.setdefault(test.date.year, {})[short_fault(text)] = None
    return "\n".join(f"{year}: {', '.join(faults)}" for year, faults in by_year.items()) or "None"
