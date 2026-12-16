"""Turning the cells of an auction export into values. Shared by both readers."""
from datetime import date, datetime


class NotAnExport(ValueError):
    """The file cannot be read as a Manheim or BCA export. The message is shown to the user."""


def text(value: object) -> str | None:
    if isinstance(value, datetime):
        return value.strftime("%d/%m/%Y")
    cleaned = "" if value is None else str(value).strip()
    return None if cleaned in ("", "-") else cleaned


def day(value: str | None) -> date | None:
    return datetime.strptime(value, "%d/%m/%Y").date() if value else None


def number(value: str | None) -> int | None:
    return int(float(value.replace(",", ""))) if value else None


def grade(value: str | None) -> int | None:
    """Both auctions also write words such as "Unclassified": that is no grade."""
    try:
        return number(value)
    except ValueError:
        return None


def missing_columns(names: list[str]) -> NotAnExport:
    return NotAnExport("This does not look like a Manheim or BCA export. Missing columns: "
                       + ", ".join(names))
