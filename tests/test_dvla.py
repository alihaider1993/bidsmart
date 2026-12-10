import json
from datetime import datetime, timedelta

import httpx
import pytest

from bidsmart.cache import read_cache, write_cache
from bidsmart.dvla import DvlaAuthError, lookup_dvla
from bidsmart.ratelimit import RateLimiter

VEHICLE = {"registrationNumber": "AB18CDE", "colour": "Grey", "markedForExport": False}


def fake_dvla(*responses):
    """An HTTP client that returns the given (status, body) pairs in order."""
    queue = list(responses)
    requests = []

    def handle(request):
        requests.append(request)
        status, body = queue.pop(0)
        return httpx.Response(status, json=body)

    return httpx.Client(transport=httpx.MockTransport(handle)), requests


def lookup(client, tmp_path, reg="AB18CDE"):
    return lookup_dvla(reg, client, "test-key", tmp_path, sleep=lambda _: None)


def test_parses_colour_and_export_marker(tmp_path):
    client, requests = fake_dvla((200, {**VEHICLE, "markedForExport": True}))

    result = lookup(client, tmp_path)

    assert (result.ok, result.colour, result.marked_for_export) == (True, "GREY", True)
    assert requests[0].headers["x-api-key"] == "test-key"
    assert json.loads(requests[0].content) == {"registrationNumber": "AB18CDE"}


def test_unknown_reg_is_not_ok_and_does_not_raise(tmp_path):
    client, _ = fake_dvla((404, {"errors": [{"title": "Vehicle Not Found"}]}))

    result = lookup(client, tmp_path)

    assert result.ok is False
    assert "not found" in result.error.lower()
    assert result.no_record is True


def test_rate_limited_request_is_retried(tmp_path):
    client, requests = fake_dvla((429, {}), (200, VEHICLE))

    assert lookup(client, tmp_path).ok is True
    assert len(requests) == 2


def test_gives_up_after_repeated_server_errors(tmp_path):
    client, requests = fake_dvla((503, {}), (503, {}), (503, {}), (503, {}))

    assert lookup(client, tmp_path).ok is False
    assert len(requests) == 4


def test_network_failure_is_not_ok(tmp_path):
    def fail(request):
        raise httpx.ConnectError("no network")

    client = httpx.Client(transport=httpx.MockTransport(fail))

    assert lookup(client, tmp_path).ok is False


def test_rejected_key_stops_the_run(tmp_path):
    client, _ = fake_dvla((403, {}))

    with pytest.raises(DvlaAuthError):
        lookup(client, tmp_path)


def test_success_is_cached(tmp_path):
    client, requests = fake_dvla((200, VEHICLE))

    lookup(client, tmp_path)
    second = lookup(client, tmp_path)

    assert second.colour == "GREY"
    assert len(requests) == 1


def test_failure_is_not_cached(tmp_path):
    client, requests = fake_dvla((404, {}), (200, VEHICLE))

    lookup(client, tmp_path)

    assert lookup(client, tmp_path).ok is True
    assert len(requests) == 2


def test_cache_older_than_7_days_is_ignored(tmp_path):
    write_cache(tmp_path, "dvla_AB18CDE", VEHICLE)
    path = tmp_path / "dvla_AB18CDE.json"
    entry = json.loads(path.read_text())
    entry["saved_at"] = (datetime.now() - timedelta(days=8)).isoformat()
    path.write_text(json.dumps(entry))

    assert read_cache(tmp_path, "dvla_AB18CDE") is None


def test_damaged_cache_file_is_ignored(tmp_path):
    (tmp_path / "dvla_AB18CDE.json").write_text("{half a file")

    assert read_cache(tmp_path, "dvla_AB18CDE") is None


def test_rate_limiter_spaces_calls_half_a_second_apart():
    now, waits = [100.0], []

    def sleep(seconds):
        waits.append(seconds)
        now[0] += seconds

    limiter = RateLimiter(per_second=2, clock=lambda: now[0], sleep=sleep)
    for _ in range(3):
        limiter.wait()

    assert waits == [0.5, 0.5]
