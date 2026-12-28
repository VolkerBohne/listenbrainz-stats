"""Offline stand-in for the ListenBrainz API, used by driver.py.

The data mimics the reference screenshot docs/listenbrainz-alltime.png
(18 years, 76,933 listens, 4,275 per year) and the statistics stall seen in
December 2026: this_year ends about 100 days before now, so the last months
stay empty.
"""

from __future__ import annotations

import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "tests"))

from helpers import SCREENSHOT_TOTAL, SCREENSHOT_YEARS, month_payload, year_payload  # noqa: E402

from listenbrainz_stats.activity import ListeningActivity  # noqa: E402

STALL = timedelta(days=100)


def payloads(now: datetime) -> dict:
    """this_year and all_time payloads relative to ``now``."""
    shift = now.year - max(SCREENSHOT_YEARS)
    years = {year + shift: count for year, count in SCREENSHOT_YEARS.items()}

    until = (now - STALL).replace(hour=0, minute=0, second=0, microsecond=0)
    months = {}
    for year in (now.year - 1, now.year):
        for month in range(1, 13):
            if datetime(year, month, 1, tzinfo=timezone.utc) <= until:
                # Same shape every year: more listens in winter.
                months[(year, month)] = 300 + 40 * abs(6 - month)
    return {
        "this_year": month_payload(months, until=until, updated=until + timedelta(hours=5)),
        "all_time": year_payload(years, until=now - timedelta(days=1)),
    }


class FakeClient:
    """Same interface as ListenBrainzClient; records requests instead of sending them."""

    def __init__(self, username: str = "demo", token: str | None = None, now: datetime | None = None):
        self.username = username
        self.token = token
        self.requests: list[str] = []
        self._now = now

    @property
    def request_count(self) -> int:
        return len(self.requests)

    def get_listen_count(self) -> int:
        self.requests.append("listen-count")
        return SCREENSHOT_TOTAL

    def get_listening_activity(self, range_: str) -> ListeningActivity | None:
        self.requests.append(range_)
        now = self._now or datetime.now(timezone.utc)
        return ListeningActivity.from_payload(payloads(now)[range_])

    def validate_token(self) -> str:
        self.requests.append("validate-token")
        return self.username


def install() -> None:
    """Patch ListenBrainzClient so a whole Home Assistant process runs offline."""
    import logging

    from listenbrainz_stats import api

    log = logging.getLogger("fake_listenbrainz")

    def listen_count(self):
        log.warning("offline request: listen-count")
        return SCREENSHOT_TOTAL

    def activity(self, range_):
        log.warning("offline request: %s", range_)
        return ListeningActivity.from_payload(payloads(datetime.now(timezone.utc))[range_])

    def validate(self):
        log.warning("offline request: validate-token")
        return self.username

    api.ListenBrainzClient.get_listen_count = listen_count
    api.ListenBrainzClient.get_listening_activity = activity
    api.ListenBrainzClient.validate_token = validate
