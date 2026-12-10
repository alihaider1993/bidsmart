"""DVLA Vehicle Enquiry Service: colour and export marker for a registration."""
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import httpx

from bidsmart.cache import read_cache, write_cache
from bidsmart.ratelimit import RateLimiter

URL = "https://driver-vehicle-licensing.api.gov.uk/vehicle-enquiry/v1/vehicles"
ATTEMPTS = 4
# DVLA's default limit for a new key.
_limiter = RateLimiter(per_second=2)


class DvlaAuthError(RuntimeError):
    """DVLA rejected the API key, so every lookup would fail."""


@dataclass(frozen=True)
class DvlaResult:
    ok: bool
    colour: str | None = None
    marked_for_export: bool = False
    error: str | None = None
    no_record: bool = False  # DVLA does not know the registration


def lookup_dvla(
    reg: str,
    client: httpx.Client,
    api_key: str,
    cache_dir: Path,
    sleep: Callable[[float], None] = time.sleep,
) -> DvlaResult:
    name = f"dvla_{reg}"
    cached = read_cache(cache_dir, name)
    if cached is not None:
        return _result(cached)

    error = "no response"
    for attempt in range(ATTEMPTS):
        if attempt:
            sleep(2 ** attempt)
        _limiter.wait()
        try:
            response = client.post(URL, headers={"x-api-key": api_key},
                                   json={"registrationNumber": reg})
        except httpx.HTTPError as failure:
            error = f"DVLA could not be reached ({type(failure).__name__})"
            continue
        if response.status_code in (401, 403):
            raise DvlaAuthError("DVLA rejected the API key. Check DVLA_API_KEY in .env.")
        if response.status_code == 429 or response.status_code >= 500:
            error = f"DVLA is busy or unavailable (HTTP {response.status_code})"
            continue
        if response.status_code == 404:
            return DvlaResult(ok=False, error="Vehicle not found by DVLA", no_record=True)
        if response.status_code != 200:
            return DvlaResult(ok=False, error=f"DVLA refused the request (HTTP {response.status_code})")
        data = response.json()
        write_cache(cache_dir, name, data)
        return _result(data)
    return DvlaResult(ok=False, error=error)


def _result(data: dict) -> DvlaResult:
    colour = data.get("colour")
    return DvlaResult(
        ok=True,
        colour=colour.upper() if colour else None,
        marked_for_export=bool(data.get("markedForExport")),
    )
