from datetime import timedelta

from homeassistant.config_entries import ConfigEntryState
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import async_fire_time_changed

from custom_components.listenbrainz_stats.const import DOMAIN, STORAGE_VERSION
from listenbrainz_stats import ListenBrainzError

from .conftest import NOW, TOKEN, setup


def storage_key(entry):
    return f"{DOMAIN}.{entry.entry_id}"


async def fire(hass, delta):
    # The coordinator schedules on the event loop clock, which freezer.tick
    # does not move; passing the target time fires the timer.
    async_fire_time_changed(hass, dt_util.utcnow() + delta)
    await hass.async_block_till_done()


async def test_first_update_costs_three_requests_and_fills_store(
    hass, hass_storage, freezer, listenbrainz, config_entry
):
    freezer.move_to(NOW)

    await setup(hass, config_entry)

    assert config_entry.state is ConfigEntryState.LOADED
    assert listenbrainz.requests == ["listen-count", "this_year", "all_time"]
    data = hass_storage[storage_key(config_entry)]["data"]
    # Statistics end 16 Sep: January to August are final, September is not.
    assert sorted(data["months"]) == [f"2026-{month:02d}" for month in range(1, 9)]
    assert sorted(data["activity"]) == ["all_time", "this_year"]


async def test_updates_reuse_stored_statistics(hass, freezer, listenbrainz, config_entry):
    freezer.move_to(NOW)
    await setup(hass, config_entry)

    listenbrainz.requests.clear()
    freezer.move_to(NOW + timedelta(hours=3))
    await fire(hass, timedelta(minutes=181))
    assert listenbrainz.requests == ["listen-count"]

    listenbrainz.requests.clear()
    freezer.move_to(NOW + timedelta(hours=12, minutes=1))
    await config_entry.runtime_data.async_refresh()
    assert listenbrainz.requests == ["listen-count", "this_year"]

    listenbrainz.requests.clear()
    freezer.move_to(NOW + timedelta(hours=24, minutes=1))
    await config_entry.runtime_data.async_refresh()
    assert listenbrainz.requests == ["listen-count", "this_year", "all_time"]


async def test_restart_with_fresh_store_costs_one_request(
    hass, hass_storage, freezer, listenbrainz, config_entry
):
    freezer.move_to(NOW)
    await setup(hass, config_entry)
    stored = hass_storage[storage_key(config_entry)]
    assert await hass.config_entries.async_unload(config_entry.entry_id)

    listenbrainz.requests.clear()
    hass_storage[storage_key(config_entry)] = stored
    freezer.move_to(NOW + timedelta(hours=1))
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    assert listenbrainz.requests == ["listen-count"]


async def test_loads_store_written_by_older_run(
    hass, hass_storage, freezer, listenbrainz, config_entry
):
    freezer.move_to(NOW)
    hass_storage[storage_key(config_entry)] = {
        "version": STORAGE_VERSION,
        "minor_version": 1,
        "key": storage_key(config_entry),
        "data": {"months": {"2026-01": 999, "bad": 1}},
    }

    await setup(hass, config_entry)

    assert config_entry.runtime_data.data.months[1] == 999


async def test_errors_retry_setup(hass, freezer, listenbrainz, config_entry):
    freezer.move_to(NOW)
    listenbrainz.error = ListenBrainzError("ListenBrainz request failed with HTTP 503", 503)

    await setup(hass, config_entry)

    assert config_entry.state is ConfigEntryState.SETUP_RETRY
    assert hass.config_entries.flow.async_progress() == []


async def test_failed_update_keeps_entry_loaded(hass, freezer, listenbrainz, config_entry):
    freezer.move_to(NOW)
    await setup(hass, config_entry)

    listenbrainz.error = ListenBrainzError("Network error talking to ListenBrainz: boom")
    await config_entry.runtime_data.async_refresh()

    assert config_entry.runtime_data.last_update_success is False
    assert config_entry.state is ConfigEntryState.LOADED


async def test_unload_and_remove_deletes_store(
    hass, hass_storage, freezer, listenbrainz, config_entry
):
    freezer.move_to(NOW)
    await setup(hass, config_entry)
    assert storage_key(config_entry) in hass_storage

    assert await hass.config_entries.async_unload(config_entry.entry_id)
    assert config_entry.state is ConfigEntryState.NOT_LOADED
    await hass.config_entries.async_remove(config_entry.entry_id)
    await hass.async_block_till_done()

    assert storage_key(config_entry) not in hass_storage


async def test_options_change_reloads_with_new_interval_and_token(
    hass, freezer, listenbrainz, config_entry
):
    freezer.move_to(NOW)
    await setup(hass, config_entry)
    assert config_entry.runtime_data.update_interval == timedelta(minutes=180)
    assert listenbrainz.tokens[0] is None

    listenbrainz.tokens.clear()
    hass.config_entries.async_update_entry(
        config_entry, options={"scan_interval": 60, "token": TOKEN}
    )
    await hass.async_block_till_done()

    assert config_entry.runtime_data.update_interval == timedelta(minutes=60)
    assert listenbrainz.tokens[0] == TOKEN
