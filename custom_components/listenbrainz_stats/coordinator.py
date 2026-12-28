"""Data update coordinator for ListenBrainz Stats."""

from __future__ import annotations

from datetime import timedelta
from functools import partial
from typing import TYPE_CHECKING, Any

from homeassistant.const import CONF_SCAN_INTERVAL, CONF_USERNAME
from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from listenbrainz_stats import (
    ListenBrainzClient,
    ListenBrainzError,
    ListenStats,
    StatsCache,
    collect_stats,
)

from .const import CONF_TOKEN, DEFAULT_SCAN_INTERVAL, DOMAIN, LOGGER, STORAGE_VERSION

if TYPE_CHECKING:
    from . import ListenBrainzStatsConfigEntry


def stats_store(hass: HomeAssistant, entry_id: str) -> Store[dict[str, Any]]:
    """Return the store with final months and statistics in <config>/.storage."""
    return Store(hass, STORAGE_VERSION, f"{DOMAIN}.{entry_id}")


def entry_token(entry: ListenBrainzStatsConfigEntry) -> str | None:
    """The token from the options flow, else the one from setup, else None."""
    if CONF_TOKEN in entry.options:
        return entry.options[CONF_TOKEN] or None
    return entry.data.get(CONF_TOKEN) or None


class ListenBrainzStatsCoordinator(DataUpdateCoordinator[ListenStats]):
    """Fetches the listen statistics of one ListenBrainz user."""

    config_entry: ListenBrainzStatsConfigEntry

    def __init__(self, hass: HomeAssistant, entry: ListenBrainzStatsConfigEntry) -> None:
        interval = entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
        super().__init__(
            hass,
            LOGGER,
            config_entry=entry,
            name=f"{DOMAIN} {entry.data[CONF_USERNAME]}",
            update_interval=timedelta(minutes=interval),
        )
        self._client = ListenBrainzClient(entry.data[CONF_USERNAME], entry_token(entry))
        self._store = stats_store(hass, entry.entry_id)
        self._cache_data: dict[str, Any] = {}

    async def async_load_cache(self) -> None:
        """Load stored months and statistics; a missing store means an empty cache."""
        data = await self._store.async_load()
        self._cache_data = StatsCache.from_dict(data).as_dict()

    async def _async_update_data(self) -> ListenStats:
        cache = StatsCache.from_dict(self._cache_data)
        try:
            # requests blocks, so the ListenBrainz calls run in the executor.
            stats = await self.hass.async_add_executor_job(
                partial(collect_stats, self._client, cache=cache, now=dt_util.utcnow())
            )
        except ListenBrainzError as err:
            # Read endpoints ignore invalid tokens, so there is no auth failure here.
            raise UpdateFailed(str(err)) from err

        if cache.dirty:
            self._cache_data = cache.as_dict()
            await self._store.async_save(self._cache_data)
        return stats
