"""The customer's filters, applied before any lookup."""
from dataclasses import dataclass
from datetime import date

from bidsmart.models import Car


@dataclass(frozen=True)
class Filters:
    min_age: float | None = None
    max_age: float | None = None
    max_miles: int | None = None
    include_makes: tuple[str, ...] = ()
    exclude_makes: tuple[str, ...] = ()


def age_in_years(car: Car, today: date) -> float:
    return (today - car.reg_date).days / 365.25


def exclusion_reason(car: Car, filters: Filters, today: date) -> str | None:
    """Why this car is left out, or None to keep it."""
    if car.event_date and car.event_date < today:
        return "Sale date has passed"
    age = age_in_years(car, today)
    if filters.max_age is not None and age > filters.max_age:
        return "Car is older than the age limit"
    if filters.min_age is not None and age < filters.min_age:
        return "Car is newer than the age limit"
    if (filters.max_miles is not None and car.odometer_miles is not None
            and car.odometer_miles > filters.max_miles):
        return "Over the mileage limit"
    make = car.make.casefold()
    included = [name.casefold() for name in filters.include_makes]
    excluded = [name.casefold() for name in filters.exclude_makes]
    if make in excluded or (included and make not in included):
        return "Excluded make"
    return None


def repeat_listings(cars: list[Car], today: date) -> dict[int, str]:
    """Position -> why, for every row that lists a registration already listed.

    The registration is unique, so one row is kept: the soonest sale still to
    come, then one with no sale date, then the most recent sale that has passed.
    """
    def preference(position: int) -> tuple:
        sale = cars[position].event_date
        if sale is None:
            return (1, 0, position)
        if sale >= today:
            return (0, sale.toordinal(), position)
        return (2, -sale.toordinal(), position)

    by_reg: dict[str, list[int]] = {}
    for position, car in enumerate(cars):
        by_reg.setdefault(car.reg, []).append(position)
    skipped = {}
    for positions in by_reg.values():
        kept = min(positions, key=preference)
        lot = cars[kept].lot_no
        for position in positions:
            if position != kept:
                skipped[position] = ("Same registration listed again; the listing"
                                     + (f" in lot {lot}" if lot else "") + " is used")
    return skipped
