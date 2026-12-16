"""Data passed between the steps."""
from dataclasses import dataclass
from datetime import date

KM_TO_MILES = 0.621371

@dataclass(frozen=True, kw_only=True)
class Car:
    """One row of an auction export. None means the export does not say."""

    reg: str
    reg_date: date
    make: str
    model: str
    odometer_warranted: bool | None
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
    # Defaults, so cars saved by an earlier version still load: they were all Manheim.
    auction: str = "Manheim"
    notes: tuple[str, ...] = ()  # BCA's declarations and additional information
    service_history: bool = False  # the listing says there is some, whatever the count

    @property
    def gearbox(self) -> str | None:
        """Manual or Automatic; Manheim's "Semi-Automatic" counts as automatic."""
        return "Automatic" if self.trans == "Semi-Automatic" else self.trans
