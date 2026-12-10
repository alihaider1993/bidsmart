"""Data passed between the steps."""
from dataclasses import dataclass
from datetime import date

KM_TO_MILES = 0.621371

@dataclass(frozen=True, kw_only=True)
class Car:
    """One row of a Manheim export. None means the export left it blank."""

    reg: str
    reg_date: date
    make: str
    model: str
    odometer_warranted: bool
    lot_no: str | None = None
    location: str | None = None
    event_date: date | None = None
    derivative: str | None = None
    engine: str | None = None
    body: str | None = None
    fuel: str | None = None
    trans: str | None = None
    colour: str | None = None
    odometer_miles: int | None = None
    vat: str | None = None
    v5: str | None = None
    vcar: str | None = None
    grade: int | None = None
    mot_expiry: date | None = None
    keepers: int | None = None
    services: int | None = None
    last_service: str | None = None
    vendor: str | None = None

    @property
    def gearbox(self) -> str | None:
        """Manual or Automatic; Manheim's "Semi-Automatic" counts as automatic."""
        return "Automatic" if self.trans == "Semi-Automatic" else self.trans
