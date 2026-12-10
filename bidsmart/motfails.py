"""MOT fails and advisories in a few words, by year, for the customer's spreadsheet."""
import re
from collections.abc import Callable
from pathlib import Path

import yaml

from bidsmart.dvsa import ADVISORY_TYPES, MotTest

WORDING_PATH = Path(__file__).resolve().parent.parent / "config" / "mot_wording.yaml"
_FILE = yaml.safe_load(WORDING_PATH.read_text(encoding="utf-8"))
WORDING = _FILE["phrases"]
ADVISORY_WORDING = _FILE["advisory_phrases"]
# Notes that are not faults, such as a child seat in the way; scoring skips them too.
NOT_FAULTS = yaml.safe_load(
    (WORDING_PATH.parent / "scoring.yaml").read_text(encoding="utf-8"))["ignore_advisories"]
MAX_ADVISORY_WORDS = _FILE["advisory_max_words"]
# Faults that failed the test. Those fixed at the station (PRS) are not counted,
# and neither are advisories or minor faults.
FAIL_TYPES = ("DANGEROUS", "MAJOR", "FAIL")
POSITIONS = r"\b(nearside|offside|front|rear|inner|outer|central|lower|upper)\b"


def short_fault(text: str) -> str:
    return _short(text, WORDING)


def short_advisory(text: str) -> str:
    return _short(text, ADVISORY_WORDING)


def _short(text: str, wording: list) -> str:
    for pattern, phrase in wording:
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            return match.expand(phrase).capitalize()
    plain = re.sub(POSITIONS, "", text.split(" (")[0], flags=re.IGNORECASE)
    return " ".join(plain.split()[:5]).capitalize()


def fail_summary(tests: tuple[MotTest, ...]) -> str:
    return _by_year(tests, FAIL_TYPES, short_fault)


def advisory_summary(tests: tuple[MotTest, ...]) -> str:
    return _by_year(tests, ADVISORY_TYPES, short_advisory, MAX_ADVISORY_WORDS)


def _by_year(
    tests: tuple[MotTest, ...], types: tuple[str, ...], short: Callable, max_words: int | None = None
) -> str:
    """One line per year that has any, newest first."""
    if not tests:
        return "No MOT history"
    by_year: dict[int, dict[str, None]] = {}  # a dict keeps order and drops repeats
    for test in sorted(tests, key=lambda test: test.date, reverse=True):
        for kind, text in test.defects:
            if kind in types and not any(re.search(note, text, re.IGNORECASE) for note in NOT_FAULTS):
                by_year.setdefault(test.date.year, {})[short(text)] = None
    return _lines(by_year, max_words) or "None"


def _lines(by_year: dict[int, dict[str, None]], max_words: int | None) -> str:
    """Whole phrases only, up to max_words including the years."""
    lines, used = [], 0
    for year, found in by_year.items():
        kept = []
        for phrase in found:
            used += len(phrase.split()) + (0 if kept else 1)
            if max_words and used > max_words:
                if kept:
                    lines.append(f"{year}: {', '.join(kept)}")
                return "\n".join(lines) + " …"
            kept.append(phrase)
        lines.append(f"{year}: {', '.join(kept)}")
    return "\n".join(lines)
