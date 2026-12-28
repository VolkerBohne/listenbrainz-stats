from homeassistant.const import STATE_UNKNOWN
from homeassistant.helpers import entity_registry as er

from helpers import SCREENSHOT_YEARS

from .conftest import NOW, setup


async def test_month_and_year_sensors(hass, freezer, listenbrainz, config_entry):
    freezer.move_to(NOW)

    await setup(hass, config_entry)

    year = hass.states.get("sensor.listenbrainz_rj_year_listens")
    assert year.state == str(sum(10 * month for month in range(1, 10)))
    assert year.attributes["unit_of_measurement"] == "listens"
    assert year.attributes["state_class"] == "total"
    assert year.attributes["year"] == 2026
    assert year.attributes["months"]["January"] == 10
    assert year.attributes["months"]["September"] == 90
    assert year.attributes["months"]["October"] is None
    assert year.attributes["months"]["December"] is None
    assert year.attributes["stats_until"] == "2026-09-16T00:00:00+00:00"

    assert hass.states.get("sensor.listenbrainz_rj_month_01").state == "10"
    assert hass.states.get("sensor.listenbrainz_rj_month_09").state == "90"
    # Missing values are unknown, never 0.
    assert hass.states.get("sensor.listenbrainz_rj_month_10").state == STATE_UNKNOWN
    assert hass.states.get("sensor.listenbrainz_rj_month_12").state == STATE_UNKNOWN


async def test_total_and_listens_per_year(hass, freezer, listenbrainz, config_entry):
    freezer.move_to(NOW)

    await setup(hass, config_entry)

    total = hass.states.get("sensor.listenbrainz_rj_total_listens")
    assert total.state == "76933"
    assert total.attributes["state_class"] == "total_increasing"

    per_year = hass.states.get("sensor.listenbrainz_rj_listens_per_year")
    assert per_year.state == "4275"
    assert per_year.attributes["years"] == {str(y): c for y, c in SCREENSHOT_YEARS.items()}
    assert per_year.attributes["stats_until"] == "2026-12-27T00:00:00+00:00"


async def test_without_statistics_everything_but_total_is_unknown(
    hass, freezer, listenbrainz, config_entry
):
    freezer.move_to(NOW)
    listenbrainz.payloads = {"this_year": None, "all_time": None}

    await setup(hass, config_entry)

    assert hass.states.get("sensor.listenbrainz_rj_total_listens").state == "76933"
    assert hass.states.get("sensor.listenbrainz_rj_year_listens").state == STATE_UNKNOWN
    assert hass.states.get("sensor.listenbrainz_rj_listens_per_year").state == STATE_UNKNOWN
    assert hass.states.get("sensor.listenbrainz_rj_listens_per_year").attributes["years"] == {}
    assert hass.states.get("sensor.listenbrainz_rj_month_01").state == STATE_UNKNOWN


async def test_entity_ids_are_fixed_and_on_one_device(hass, freezer, listenbrainz, config_entry):
    freezer.move_to(NOW)
    hass.config.language = "de"

    await setup(hass, config_entry)

    registry = er.async_get(hass)
    entries = er.async_entries_for_config_entry(registry, config_entry.entry_id)
    assert sorted(entry.entity_id for entry in entries) == sorted(
        ["sensor.listenbrainz_rj_total_listens", "sensor.listenbrainz_rj_year_listens",
         "sensor.listenbrainz_rj_listens_per_year"]
        + [f"sensor.listenbrainz_rj_month_{month:02d}" for month in range(1, 13)]
    )
    assert len({entry.device_id for entry in entries}) == 1
