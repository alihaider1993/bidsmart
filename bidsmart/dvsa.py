"""DVSA MOT History API: past MOT tests for a registration."""
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import httpx

from bidsmart.cache import read_cache, write_cache
from bidsmart.models import KM_TO_MILES
from bidsmart.ratelimit import RateLimiter

URL = "https://history.mot.api.gov.uk/v1/trade/vehicles/registration/"
ATTEMPTS = 4
ADVISORY_TYPES = ("ADVISORY", "MINOR")
# DVSA allows 15 requests a second on average; stay under it.
_limiter = RateLimiter(per_second=10)


class DvsaAuthError(RuntimeError):
    """DVSA rejected the credentials, so every lookup would fail."""


@dataclass(frozen=True)
class MotTest:
    date: date
    passed: bool
    miles: int | None
    advisories: tuple[str, ...]
    fixed_on_site: bool = False  # failed, but every fault was put right there
    defects: tuple[tuple[str, str], ...] = ()  # every fault: (DVSA type, text)
    expires: date | None = None  # only a pass has one


@dataclass(frozen=True)
class DvsaResult:
    ok: bool
    tests: tuple[MotTest, ...] = ()  # oldest first
    error: str | None = None
    no_record: bool = False  # DVSA does not know the registration


class DvsaClient:
    def __init__(
        self,
        client: httpx.Client,
        client_id: str,
        client_secret: str,
        api_key: str,
        token_url: str,
        scope: str,
        cache_dir: Path,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ):
        self._client = client
        self._login = {"grant_type": "client_credentials", "client_id": client_id,
                       "client_secret": client_secret, "scope": scope}
        self._api_key = api_key
        self._token_url = token_url
        self._cache_dir = cache_dir
        self._clock = clock
        self._sleep = sleep
        self._token: str | None = None
        self._token_expires = 0.0
        self._lock = threading.Lock()

    def lookup(self, reg: str) -> DvsaResult:
        name = f"dvsa_{reg}"
        cached = read_cache(self._cache_dir, name)
        if cached is not None:
            return _result(cached)

        error = "no response"
        renewed = False
        attempt = 0
        while attempt < ATTEMPTS:
            if attempt:
                self._sleep(2 ** attempt)
            try:
                token = self._get_token()
                _limiter.wait()
                response = self._client.get(URL + reg, headers={
                    "Authorization": f"Bearer {token}", "X-API-Key": self._api_key})
            except httpx.HTTPError as failure:
                error = f"DVSA could not be reached ({type(failure).__name__})"
                attempt += 1
                continue
            if response.status_code in (401, 403):
                if renewed:
                    raise DvsaAuthError(
                        "DVSA rejected the credentials. Check DVSA_API_KEY in .env "
                        "(unused keys are revoked after 90 days).")
                renewed = True
                self._token = None  # may simply have expired: log in once more
                continue
            if response.status_code == 429 or response.status_code >= 500:
                error = f"DVSA is busy or unavailable (HTTP {response.status_code})"
                attempt += 1
                continue
            if response.status_code == 404:
                return DvsaResult(ok=False, error="Vehicle not found by DVSA", no_record=True)
            if response.status_code != 200:
                return DvsaResult(ok=False, error=f"DVSA refused the request (HTTP {response.status_code})")
            data = response.json()
            write_cache(self._cache_dir, name, data)
            return _result(data)
        return DvsaResult(ok=False, error=error)

    def _get_token(self) -> str:
        with self._lock:
            if self._token is None or self._clock() >= self._token_expires:
                response = self._client.post(self._token_url, data=self._login)
                if 400 <= response.status_code < 500 and response.status_code != 429:
                    raise DvsaAuthError(
                        "DVSA login failed. Check the DVSA_ values in .env "
                        "(the client secret expires every 2 years).")
                response.raise_for_status()
                body = response.json()
                self._token = body["access_token"]
                self._token_expires = self._clock() + body["expires_in"] - 60
            return self._token


def mot_expiry(export_date: date | None, tests: tuple[MotTest, ...]) -> date | None:
    """The latest known, as the MOT may have been renewed since the export."""
    dates = [export_date, *(test.expires for test in tests)]
    return max((day for day in dates if day), default=None)


def _result(data: dict) -> DvsaResult:
    # A vehicle too new for an MOT has no "motTests" at all.
    tests = sorted(data.get("motTests") or [], key=lambda test: test["completedDate"])
    return DvsaResult(ok=True, tests=tuple(_test(test) for test in tests))


def _test(raw: dict) -> MotTest:
    passed = raw.get("testResult") == "PASSED"
    defects = raw.get("defects") or []
    types = {defect.get("type") for defect in defects}
    return MotTest(
        date=date.fromisoformat(raw["completedDate"][:10]),
        passed=passed,
        miles=_miles(raw),
        advisories=tuple(
            defect["text"] for defect in defects if defect.get("type") in ADVISORY_TYPES
        ),
        # PRS is DVSA's "pass after rectification at the station".
        fixed_on_site=not passed and "PRS" in types and types <= {"PRS", *ADVISORY_TYPES},
        defects=tuple((defect.get("type") or "", defect.get("text") or "") for defect in defects),
        expires=date.fromisoformat(raw["expiryDate"][:10]) if raw.get("expiryDate") else None,
    )


def _miles(raw: dict) -> int | None:
    value = raw.get("odometerValue")
    if raw.get("odometerResultType") != "READ" or not value:
        return None
    return round(int(value) * KM_TO_MILES) if raw.get("odometerUnit") == "KM" else int(value)
