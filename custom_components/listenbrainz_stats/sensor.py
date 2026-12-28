"""Sensors for ListenBrainz Stats."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from homeassistant.components.sensor import SensorEntity, SensorStateClass
from homeassistant.const import CONF_USERNAME
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import slugify

from listenbrainz_stats.stats import month_names

from . import ListenBrainzStatsConfigEntry
from .const import DOMAIN
from .coordinator import ListenBrainzStatsCoordinator

UNIT = "listens"


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ListenBrainzStatsConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    entities: list[ListenBrainzStatsSensor] = [
        TotalListensSensor(coordinator),
        YearListensSensor(coordinator),
        ListensPerYearSensor(coordinator),
    ]
    entities.extend(MonthListensSensor(coordinator, month) for month in range(1, 13))
    async_add_entities(entities)


def _iso(moment: datetime | None) -> str | None:
    return moment.isoformat() if moment is not None else None


class ListenBrainzStatsSensor(CoordinatorEntity[ListenBrainzStatsCoordinator], SensorEntity):
    """Base class: one device per ListenBrainz user.

    Values the statistics do not provide are None, which Home Assistant shows
    as unknown; charts leave them out.
    """

    _attr_has_entity_name = True
    _attr_native_unit_of_measurement = UNIT
    _attr_icon = "mdi:music-note"

    def __init__(self, coordinator: ListenBrainzStatsCoordinator, key: str) -> None:
        super().__init__(coordinator)
        entry = coordinator.config_entry
        username = entry.data[CONF_USERNAME]
        self._attr_translation_key = key
        self._attr_unique_id = f"{entry.entry_id}_{key}"
        # Entity IDs would otherwise follow the translated name and differ per
        # UI language; fixed IDs keep dashboard examples valid everywhere.
        self.entity_id = f"sensor.listenbrainz_{slugify(username)}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=f"ListenBrainz {username}",
            manufacturer="MetaBrainz",
            entry_type=DeviceEntryType.SERVICE,
            configuration_url=f"https://listenbrainz.org/user/{username}/",
        )


class TotalListensSensor(ListenBrainzStatsSensor):
    """All-time listens, live from listen-count."""

    _attr_state_class = SensorStateClass.TOTAL_INCREASING

    def __init__(self, coordinator: ListenBrainzStatsCoordinator) -> None:
        super().__init__(coordinator, "total_listens")

    @property
    def native_value(self) -> int:
        return self.coordinator.data.total_listens


class YearListensSensor(ListenBrainzStatsSensor):
    """Listens in the current calendar year (UTC), months as attribute."""

    _attr_state_class = SensorStateClass.TOTAL

    def __init__(self, coordinator: ListenBrainzStatsCoordinator) -> None:
        super().__init__(coordinator, "year_listens")

    @property
    def native_value(self) -> int | None:
        return self.coordinator.data.year_listens

    @property
    def last_reset(self) -> datetime:
        return datetime(self.coordinator.data.year, 1, 1, tzinfo=timezone.utc)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        stats = self.coordinator.data
        return {
            "year": stats.year,
            "months": month_names(stats.months),
            "stats_until": _iso(stats.months_until),
            "stats_updated": _iso(stats.months_updated),
        }


class ListensPerYearSensor(ListenBrainzStatsSensor):
    """Average listens per year; the yearly counts feed the all-time chart."""

    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, coordinator: ListenBrainzStatsCoordinator) -> None:
        super().__init__(coordinator, "listens_per_year")

    @property
    def native_value(self) -> int | None:
        return self.coordinator.data.listens_per_year

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        stats = self.coordinator.data
        return {
            "years": {str(year): count for year, count in stats.years.items()},
            "stats_until": _iso(stats.years_until),
            "stats_updated": _iso(stats.years_updated),
        }


class MonthListensSensor(ListenBrainzStatsSensor):
    """Listens in one month of the current year; unknown if not provided."""

    _attr_state_class = SensorStateClass.TOTAL

    def __init__(self, coordinator: ListenBrainzStatsCoordinator, month: int) -> None:
        super().__init__(coordinator, f"month_{month:02d}")
        self._month = month

    @property
    def native_value(self) -> int | None:
        return self.coordinator.data.months[self._month]

    @property
    def last_reset(self) -> datetime:
        return datetime(self.coordinator.data.year, self._month, 1, tzinfo=timezone.utc)
