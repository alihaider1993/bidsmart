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
