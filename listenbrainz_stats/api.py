from __future__ import annotations

import logging
import time
from collections.abc import Callable
from typing import TYPE_CHECKING, Any, Literal

import requests

from . import __version__

if TYPE_CHECKING:
    from .activity import ListeningActivity

API_URL = "https://api.listenbrainz.org/1"
USER_AGENT = (
    f"listenbrainz-stats/{__version__} "
    "(+https://github.com/VolkerBohne/listenbrainz-stats)"
)
# ListenBrainz asks clients for at most one request per second. Every run makes
# at most three requests, so twice that gap costs a few seconds and no data.
REQUEST_DELAY = 2.0
MAX_RETRIES = 3
RETRY_STATUS_CODES = {429, 500, 502, 503, 504}
# Status this client reports for a token that validate-token rejects; the API
# itself answers that call with HTTP 200 and "valid": false.
STATUS_INVALID_TOKEN = 401

ActivityRange = Literal["this_year", "all_time"]

_LOGGER = logging.getLogger(__name__)


class ListenBrainzError(Exception):
    """Raised when ListenBrainz cannot be queried successfully."""

    def __init__(self, message: str, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


class ListenBrainzClient:
    """Read-only client for the few ListenBrainz endpoints this project needs.

    It never pages through ``/user/<name>/listens``: monthly and yearly counts
    come from the statistics API, the all-time total from ``listen-count``.
    """

    def __init__(
        self,
        username: str,
        token: str | None = None,
        *,
        session: requests.Session | None = None,
        request_delay: float = REQUEST_DELAY,
        timeout: float = 15.0,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.username = username
        self.token = token or None
        self.request_delay = request_delay
        self.timeout = timeout
        self._sleep = sleep
        self._clock = clock
        self._session = session or requests.Session()
        self._last_request: float | None = None
        self._wait_until: float | None = None
        self.request_count = 0

    def get_listen_count(self) -> int:
        """All-time number of listens, live."""
        payload = self._get(f"/user/{self.username}/listen-count")
        count = _as_dict(_as_dict(payload).get("payload")).get("count")
        if not _is_count(count):
            raise ListenBrainzError("ListenBrainz response did not include a listen count")
        return count

    def get_listening_activity(self, range_: ActivityRange) -> ListeningActivity | None:
        """Listening activity statistics, or None if they are not calculated yet."""
        from .activity import ListeningActivity

        payload = self._get(
            f"/stats/user/{self.username}/listening-activity", range=range_
        )
        if payload is None:
            return None
        return ListeningActivity.from_payload(_as_dict(payload).get("payload"))

    def validate_token(self) -> str:
        """Return the user name the token belongs to."""
        if not self.token:
            raise ValueError("no token configured")
        payload = _as_dict(self._get("/validate-token"))
        if payload.get("valid") is not True:
            raise ListenBrainzError("Invalid ListenBrainz token", STATUS_INVALID_TOKEN)
        user_name = payload.get("user_name")
        if not isinstance(user_name, str) or not user_name:
            raise ListenBrainzError("ListenBrainz response did not include a user name")
        return user_name

    def _get(self, path: str, **params: Any) -> dict[str, Any] | None:
        headers = {"User-Agent": USER_AGENT}
        if self.token:
            headers["Authorization"] = f"Token {self.token}"

        for attempt in range(MAX_RETRIES + 1):
            self._throttle()
            self.request_count += 1
            _LOGGER.debug("GET %s %s", path, params)
            try:
                response = self._session.get(
                    API_URL + path, params=params, headers=headers, timeout=self.timeout
                )
            except requests.RequestException as exc:
                if attempt >= MAX_RETRIES:
                    raise ListenBrainzError(
                        f"Network error talking to ListenBrainz: {exc}"
                    ) from exc
                self._sleep(_backoff(attempt))
                continue
            finally:
                self._last_request = self._clock()

            reset_in = _header_float(response, "X-RateLimit-Reset-In")
            if _header_float(response, "X-RateLimit-Remaining") == 0 and reset_in:
                self._wait_until = self._clock() + reset_in

            if response.status_code in RETRY_STATUS_CODES:
                if attempt >= MAX_RETRIES:
                    raise ListenBrainzError(
                        _error_message(response), response.status_code
                    )
                if response.status_code == 429 and reset_in:
                    self._sleep(reset_in)
                else:
                    self._sleep(_backoff(attempt))
                continue

            if response.status_code == 204:
                return None

            if response.status_code >= 400:
                raise ListenBrainzError(_error_message(response), response.status_code)

            try:
                payload = response.json()
            except ValueError as exc:
                raise ListenBrainzError(
                    f"ListenBrainz returned invalid JSON (HTTP {response.status_code})"
                ) from exc
            if not isinstance(payload, dict):
                raise ListenBrainzError("ListenBrainz returned an unexpected response")
            return payload

        raise ListenBrainzError("ListenBrainz request failed after retries")

    def _throttle(self) -> None:
        now = self._clock()
        wait = 0.0
        if self._last_request is not None:
            wait = self._last_request + self.request_delay - now
        if self._wait_until is not None:
            wait = max(wait, self._wait_until - now)
            self._wait_until = None
        if wait > 0:
            self._sleep(wait)


def _error_message(response: Any) -> str:
    detail = None
    try:
        body = response.json()
    except ValueError:
        body = None
    if isinstance(body, dict):
        detail = body.get("error") or body.get("message")
    if detail:
        return f"ListenBrainz error {response.status_code}: {detail}"
    return f"ListenBrainz request failed with HTTP {response.status_code}"


def _header_float(response: Any, name: str) -> float | None:
    headers = getattr(response, "headers", None) or {}
    try:
        return float(headers.get(name))
    except (TypeError, ValueError):
        return None


def _as_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _is_count(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def _backoff(attempt: int) -> float:
    return min(2.0 * (2**attempt), 30.0)
