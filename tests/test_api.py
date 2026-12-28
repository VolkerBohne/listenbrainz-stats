import pytest
import requests

from conftest import month_payload, utc
from listenbrainz_stats.api import API_URL, ListenBrainzClient, ListenBrainzError


class FakeResponse:
    def __init__(self, payload=None, status_code=200, headers=None):
        self.payload = payload
        self.status_code = status_code
        self.headers = headers or {}

    def json(self):
        if isinstance(self.payload, Exception):
            raise self.payload
        if self.payload is None:
            raise ValueError("no body")
        return self.payload


class FakeSession:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def get(self, url, params=None, headers=None, timeout=None):
        self.calls.append({"url": url, "params": params, "headers": headers})
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response


class Clock:
    """Monotonic clock that sleeping advances."""

    def __init__(self):
        self.now = 1000.0
        self.sleeps = []

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.now += seconds


def make_client(responses, token=None, **kwargs):
    session = FakeSession(responses)
    clock = Clock()
    client = ListenBrainzClient(
        "rj", token, session=session, sleep=clock.sleep, clock=clock, **kwargs
    )
    return client, session, clock


def test_get_listen_count():
    client, session, _ = make_client([FakeResponse({"payload": {"count": 220287}})])

    assert client.get_listen_count() == 220287
    assert session.calls[0]["url"] == f"{API_URL}/user/rj/listen-count"
    assert "Authorization" not in session.calls[0]["headers"]
    assert session.calls[0]["headers"]["User-Agent"].startswith("listenbrainz-stats/")
    assert client.request_count == 1


@pytest.mark.parametrize("payload", [{}, {"payload": {}}, {"payload": {"count": "5"}}, {"payload": {"count": -1}}])
def test_get_listen_count_rejects_missing_count(payload):
    client, _, _ = make_client([FakeResponse(payload)])

    with pytest.raises(ListenBrainzError, match="listen count"):
        client.get_listen_count()


def test_token_is_sent_as_authorization_header():
    client, session, _ = make_client([FakeResponse({"payload": {"count": 1}})], token="abc")

    client.get_listen_count()

    assert session.calls[0]["headers"]["Authorization"] == "Token abc"


def test_get_listening_activity_parses_payload():
    payload = month_payload({(2026, 1): 225, (2026, 2): None}, until=utc(2026, 9, 16))
    client, session, _ = make_client([FakeResponse({"payload": payload})])

    activity = client.get_listening_activity("this_year")

    assert session.calls[0]["url"] == f"{API_URL}/stats/user/rj/listening-activity"
    assert session.calls[0]["params"] == {"range": "this_year"}
    assert activity.month_counts(2026)[1] == 225
    assert activity.month_counts(2026)[2] is None


def test_get_listening_activity_returns_none_on_204():
    client, _, _ = make_client([FakeResponse(None, status_code=204)])

    assert client.get_listening_activity("all_time") is None


def test_not_found_uses_error_text():
    client, _, _ = make_client(
        [FakeResponse({"code": 404, "error": "Cannot find user: xyz"}, status_code=404)]
    )

    with pytest.raises(ListenBrainzError, match="ListenBrainz error 404: Cannot find user: xyz") as info:
        client.get_listen_count()
    assert info.value.status == 404


def test_validate_token_returns_user_name():
    client, session, _ = make_client(
        [FakeResponse({"code": 200, "message": "Token valid.", "valid": True, "user_name": "RJ"})],
        token="abc",
    )

    assert client.validate_token() == "RJ"
    assert session.calls[0]["url"] == f"{API_URL}/validate-token"


def test_validate_token_rejects_invalid_token():
    client, _, _ = make_client(
        [FakeResponse({"code": 200, "message": "Token invalid.", "valid": False})], token="bad"
    )

    with pytest.raises(ListenBrainzError) as info:
        client.validate_token()
    assert info.value.status == 401


def test_validate_token_needs_a_token():
    client, _, _ = make_client([])

    with pytest.raises(ValueError):
        client.validate_token()


def test_requests_are_at_least_two_seconds_apart():
    ok = FakeResponse({"payload": {"count": 1}})
    client, _, clock = make_client([ok, ok])

    client.get_listen_count()
    clock.now += 0.5
    client.get_listen_count()

    assert clock.sleeps == [pytest.approx(1.5)]


def test_no_wait_after_a_long_pause():
    ok = FakeResponse({"payload": {"count": 1}})
    client, _, clock = make_client([ok, ok])

    client.get_listen_count()
    clock.now += 60
    client.get_listen_count()

    assert clock.sleeps == []


def test_retries_429_after_reset_in():
    client, session, clock = make_client(
        [
            FakeResponse({"error": "slow down"}, 429, {"X-RateLimit-Reset-In": "7"}),
            FakeResponse({"payload": {"count": 3}}),
        ]
    )

    assert client.get_listen_count() == 3
    assert len(session.calls) == 2
    assert clock.sleeps[0] == 7
    assert client.request_count == 2


def test_retries_server_errors_with_backoff():
    client, _, clock = make_client(
        [FakeResponse(None, 503), FakeResponse(None, 502), FakeResponse({"payload": {"count": 3}})]
    )

    assert client.get_listen_count() == 3
    assert clock.sleeps[:1] == [2.0]


def test_gives_up_after_retries():
    client, session, _ = make_client([FakeResponse(None, 500)] * 4)

    with pytest.raises(ListenBrainzError, match="HTTP 500"):
        client.get_listen_count()
    assert len(session.calls) == 4


def test_retries_network_errors():
    client, _, _ = make_client(
        [requests.ConnectionError("boom"), FakeResponse({"payload": {"count": 3}})]
    )

    assert client.get_listen_count() == 3


def test_network_error_after_retries():
    client, _, _ = make_client([requests.ConnectionError("boom")] * 4)

    with pytest.raises(ListenBrainzError, match="Network error"):
        client.get_listen_count()


def test_waits_when_rate_limit_is_exhausted():
    client, _, clock = make_client(
        [
            FakeResponse(
                {"payload": {"count": 1}},
                headers={"X-RateLimit-Remaining": "0", "X-RateLimit-Reset-In": "9"},
            ),
            FakeResponse({"payload": {"count": 2}}),
        ]
    )

    client.get_listen_count()
    client.get_listen_count()

    assert clock.sleeps == [9]


def test_invalid_json_is_an_error():
    client, _, _ = make_client([FakeResponse(ValueError("bad"))])

    with pytest.raises(ListenBrainzError, match="invalid JSON"):
        client.get_listen_count()
