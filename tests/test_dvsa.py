from datetime import date

import httpx
import pytest

from bidsmart.cache import write_cache
from bidsmart.dvsa import DvsaAuthError, DvsaClient, MotTest, mot_expiry


def mot(completed, result="PASSED", miles="50000", unit="MI", read="READ", defects=()):
    return {"completedDate": completed, "testResult": result, "odometerValue": miles,
            "odometerUnit": unit, "odometerResultType": read, "defects": list(defects)}


def vehicle(*tests):
    return {"registration": "AB18CDE", "motTests": list(tests)}


class FakeDvsa:
    """Answers token requests, then returns the given (status, body) lookups in order."""

    def __init__(self, *lookups, token_status=200):
        self.lookups = list(lookups)
        self.token_status = token_status
        self.token_requests = 0
        self.lookup_requests = []

    def __call__(self, request):
        if request.method == "POST":
            self.token_requests += 1
            return httpx.Response(self.token_status, json={
                "access_token": f"token-{self.token_requests}", "expires_in": 3599})
        self.lookup_requests.append(request)
        status, body = self.lookups.pop(0)
        return httpx.Response(status, json=body)


def dvsa(fake, tmp_path, clock=lambda: 0.0):
    return DvsaClient(
        httpx.Client(transport=httpx.MockTransport(fake)), client_id="id",
        client_secret="secret", api_key="key", token_url="https://login.example/token",
        scope="scope", cache_dir=tmp_path, clock=clock, sleep=lambda _: None)


def test_sends_token_and_api_key(tmp_path):
    fake = FakeDvsa((200, vehicle()))

    dvsa(fake, tmp_path).lookup("AB18CDE")

    request = fake.lookup_requests[0]
    assert str(request.url).endswith("/v1/trade/vehicles/registration/AB18CDE")
    assert request.headers["Authorization"] == "Bearer token-1"
    assert request.headers["X-API-Key"] == "key"


def test_token_is_requested_once_for_two_lookups(tmp_path):
    fake = FakeDvsa((200, vehicle()), (200, vehicle()))
    client = dvsa(fake, tmp_path)

    client.lookup("AB18CDE")
    client.lookup("XY19ZZZ")

    assert fake.token_requests == 1


def test_old_token_is_replaced(tmp_path):
    now = [0.0]
    fake = FakeDvsa((200, vehicle()), (200, vehicle()))
    client = dvsa(fake, tmp_path, clock=lambda: now[0])

    client.lookup("AB18CDE")
    now[0] = 3600.0
    client.lookup("XY19ZZZ")

    assert fake.token_requests == 2


def test_tests_are_parsed_oldest_first(tmp_path):
    advisory = {"type": "ADVISORY", "text": "Brake pipe corroded"}
    major = {"type": "MAJOR", "text": "Headlamp inoperative"}
    fake = FakeDvsa((200, vehicle(
        mot("2025-12-11T09:13:07.000Z", miles="100115"),
        mot("2025-12-11T09:13:06.000Z", result="FAILED", defects=[major]),
        mot("2024-12-04T09:52:39.000Z", miles="89849", defects=[advisory]),
    )))

    result = dvsa(fake, tmp_path).lookup("AB18CDE")

    assert result.ok is True
    assert [(t.date, t.passed) for t in result.tests] == [
        (date(2024, 12, 4), True), (date(2025, 12, 11), False), (date(2025, 12, 11), True)]
    assert result.tests[0].miles == 89849
    assert result.tests[0].advisories == ("Brake pipe corroded",)
    assert result.tests[1].advisories == ()


@pytest.mark.parametrize("types, fixed", [
    (["PRS"], True),
    (["PRS", "ADVISORY"], True),
    (["PRS", "MAJOR"], False),
    (["MAJOR"], False),
    ([], False),
])
def test_fail_where_every_fault_was_fixed_at_the_station(tmp_path, types, fixed):
    defects = [{"type": kind, "text": kind} for kind in types]
    fake = FakeDvsa((200, vehicle(
        mot("2025-01-01T00:00:00.000Z", result="FAILED", defects=defects))))

    assert dvsa(fake, tmp_path).lookup("AB18CDE").tests[0].fixed_on_site is fixed


def test_km_reading_is_converted(tmp_path):
    fake = FakeDvsa((200, vehicle(mot("2025-01-01T00:00:00.000Z", miles="100000", unit="KM"))))

    assert dvsa(fake, tmp_path).lookup("AB18CDE").tests[0].miles == 62137


def test_unread_odometer_is_none(tmp_path):
    fake = FakeDvsa((200, vehicle(
        mot("2025-01-01T00:00:00.000Z", miles=None, unit=None, read="UNREADABLE"))))

    assert dvsa(fake, tmp_path).lookup("AB18CDE").tests[0].miles is None


def test_new_vehicle_with_no_tests_is_ok_and_empty(tmp_path):
    fake = FakeDvsa((200, {"registration": "SF24VMB", "motTestDueDate": "2027-07-30"}))

    result = dvsa(fake, tmp_path).lookup("SF24VMB")

    assert (result.ok, result.tests) == (True, ())


def test_unknown_reg_is_not_ok_and_not_cached(tmp_path):
    fake = FakeDvsa((404, {"errorCode": "MOTH-NF-01"}), (200, vehicle()))
    client = dvsa(fake, tmp_path)

    first = client.lookup("AB18CDE")

    assert (first.ok, first.no_record) == (False, True)
    assert client.lookup("AB18CDE").ok is True


def test_success_is_cached_without_logging_in_again(tmp_path):
    fake = FakeDvsa((200, vehicle(mot("2025-01-01T00:00:00.000Z"))))
    dvsa(fake, tmp_path).lookup("AB18CDE")
    later = FakeDvsa()

    result = dvsa(later, tmp_path).lookup("AB18CDE")

    assert result.tests[0].miles == 50000
    assert later.token_requests == 0


def test_rate_limited_lookup_is_retried(tmp_path):
    fake = FakeDvsa((429, {"errorCode": "MOTH-RL-02"}), (200, vehicle()))

    assert dvsa(fake, tmp_path).lookup("AB18CDE").ok is True


def test_expired_token_is_renewed_once(tmp_path):
    fake = FakeDvsa((403, {"errorCode": "MOTH-FB-02"}), (200, vehicle()))

    assert dvsa(fake, tmp_path).lookup("AB18CDE").ok is True
    assert fake.token_requests == 2


def test_rejected_api_key_stops_the_run(tmp_path):
    fake = FakeDvsa((403, {}), (403, {}))

    with pytest.raises(DvsaAuthError):
        dvsa(fake, tmp_path).lookup("AB18CDE")


def test_rejected_login_stops_the_run(tmp_path):
    with pytest.raises(DvsaAuthError):
        dvsa(FakeDvsa(token_status=401), tmp_path).lookup("AB18CDE")


def test_every_fault_is_kept_with_its_type(tmp_path):
    defects = [{"type": "DANGEROUS", "text": "Tyre cords exposed"},
               {"type": "ADVISORY", "text": "Brake pipe corroded"}]
    data = {"motTests": [{"completedDate": "2025-03-04T10:00:00Z", "testResult": "FAILED",
                          "odometerValue": "50000", "odometerResultType": "READ",
                          "odometerUnit": "MI", "defects": defects}]}
    write_cache(tmp_path, "dvsa_AB18CDE", data)

    (test,) = dvsa(None, tmp_path).lookup("AB18CDE").tests

    assert test.defects == (("DANGEROUS", "Tyre cords exposed"), ("ADVISORY", "Brake pipe corroded"))


def test_expiry_date_is_read_from_a_pass(tmp_path):
    passed = {**mot("2025-03-04T10:00:00Z"), "expiryDate": "2026-03-03"}
    failed = mot("2026-03-01T10:00:00Z", result="FAILED")

    result = dvsa(FakeDvsa((200, vehicle(passed, failed))), tmp_path).lookup("AB18CDE")

    assert [test.expires for test in result.tests] == [date(2026, 3, 3), None]


@pytest.mark.parametrize("listed, expiries, expected", [
    (date(2027, 9, 29), [date(2027, 3, 1)], date(2027, 3, 1)),
    (date(2027, 9, 29), [date(2026, 3, 1), date(2027, 3, 1)], date(2027, 3, 1)),
    (date(2027, 9, 29), [None], date(2027, 9, 29)),
    (None, [], None)])
def test_dvsa_mot_expiry_wins_over_the_listing(listed, expiries, expected):
    tests = tuple(MotTest(date=date(2026, 1, 1), passed=True, miles=None, advisories=(),
                          expires=expires) for expires in expiries)

    assert mot_expiry(listed, tests) == expected
