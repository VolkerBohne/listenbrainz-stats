import sys
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.listenbrainz_stats.const import DOMAIN
from listenbrainz_stats import ListenBrainzClient, ListenBrainzError
from listenbrainz_stats.activity import ListeningActivity

# Reuse the payload builders and screenshot data of the library tests.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tests"))
from helpers import (  # noqa: E402
    SCREENSHOT_TOTAL,
    SCREENSHOT_YEARS,
    month_payload,
    year_payload,
)

pytest_plugins = "pytest_homeassistant_custom_component"

NOW = datetime(2026, 12, 28, 12, tzinfo=timezone.utc)
CUT_OFF = datetime(2026, 9, 16, tzinfo=timezone.utc)
TOKEN = "00000000-1111-2222-3333-444444444444"


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    yield


def default_this_year():
    counts = {(2025, month): 50 for month in range(1, 13)}
    counts.update({(2026, month): 10 * month for month in range(1, 10)})
    return month_payload(counts, until=CUT_OFF)


class FakeListenBrainz:
    """Replaces the ListenBrainz requests of ListenBrainzClient and records them."""

    def __init__(self):
        self.total = SCREENSHOT_TOTAL
        self.payloads = {
            "this_year": default_this_year(),
            "all_time": year_payload(SCREENSHOT_YEARS, until=datetime(2026, 12, 27, tzinfo=timezone.utc)),
        }
        self.token_user = "RJ"
        self.error = None
        self.requests = []
        self.tokens = []

    def _record(self, client, name):
        self.requests.append(name)
        self.tokens.append(client.token)
        if self.error is not None:
            raise self.error

    def get_listen_count(self, client):
        self._record(client, "listen-count")
        return self.total

    def get_listening_activity(self, client, range_):
        self._record(client, range_)
        payload = self.payloads[range_]
        return None if payload is None else ListeningActivity.from_payload(payload)

    def validate_token(self, client):
        self._record(client, "validate-token")
        if self.token_user is None:
            raise ListenBrainzError("Invalid ListenBrainz token", 401)
        return self.token_user


@pytest.fixture
def listenbrainz():
    fake = FakeListenBrainz()
    with (
        patch.object(ListenBrainzClient, "get_listen_count", autospec=True, side_effect=fake.get_listen_count),
        patch.object(ListenBrainzClient, "get_listening_activity", autospec=True, side_effect=fake.get_listening_activity),
        patch.object(ListenBrainzClient, "validate_token", autospec=True, side_effect=fake.validate_token),
    ):
        yield fake


@pytest.fixture
def config_entry():
    return MockConfigEntry(
        domain=DOMAIN,
        title="ListenBrainz RJ",
        unique_id="rj",
        data={"username": "RJ"},
    )


async def setup(hass, entry):
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
