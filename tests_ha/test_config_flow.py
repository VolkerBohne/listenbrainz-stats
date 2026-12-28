import pytest
from homeassistant import config_entries
from homeassistant.data_entry_flow import FlowResultType

from custom_components.listenbrainz_stats.const import DOMAIN
from listenbrainz_stats import ListenBrainzError

from .conftest import NOW, TOKEN, setup


async def start(hass):
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    return result


async def test_user_flow_without_token(hass, listenbrainz):
    result = await start(hass)

    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"username": " rj "})

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "ListenBrainz rj"
    assert result["data"] == {"username": "rj"}
    assert result["result"].unique_id == "rj"
    # The flow costs one request; the requests after it are the first update.
    assert listenbrainz.requests[:2] == ["listen-count", "listen-count"]


async def test_user_flow_with_token_takes_canonical_name(hass, listenbrainz):
    result = await start(hass)

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"username": "rj", "token": f" {TOKEN} "}
    )

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "ListenBrainz RJ"
    assert result["data"] == {"username": "RJ", "token": TOKEN}
    assert listenbrainz.requests[:3] == ["listen-count", "validate-token", "listen-count"]


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (ListenBrainzError("ListenBrainz error 404: Cannot find user: rj", 404), "user_not_found"),
        (ListenBrainzError("Network error talking to ListenBrainz: boom"), "cannot_connect"),
        (ListenBrainzError("ListenBrainz request failed with HTTP 503", 503), "cannot_connect"),
        (RuntimeError("boom"), "unknown"),
    ],
)
async def test_user_flow_errors(hass, listenbrainz, error, expected):
    listenbrainz.error = error
    result = await start(hass)

    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"username": "rj"})

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": expected}

    listenbrainz.error = None
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"username": "rj"})
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_user_flow_invalid_token(hass, listenbrainz):
    listenbrainz.token_user = None
    result = await start(hass)

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"username": "rj", "token": "bad"}
    )

    assert result["errors"] == {"base": "invalid_auth"}


async def test_user_flow_token_of_other_user(hass, listenbrainz):
    listenbrainz.token_user = "someone_else"
    result = await start(hass)

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"username": "rj", "token": TOKEN}
    )

    assert result["errors"] == {"base": "token_user_mismatch"}


async def test_user_flow_aborts_for_configured_user(hass, listenbrainz, config_entry):
    config_entry.add_to_hass(hass)
    result = await start(hass)

    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"username": "RJ"})

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_options_flow_sets_interval_and_token(hass, freezer, listenbrainz, config_entry):
    freezer.move_to(NOW)
    await setup(hass, config_entry)
    listenbrainz.requests.clear()

    result = await hass.config_entries.options.async_init(config_entry.entry_id)
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"scan_interval": 360, "token": TOKEN}
    )
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert config_entry.options == {"scan_interval": 360, "token": TOKEN}
    assert listenbrainz.requests[0] == "validate-token"


async def test_options_flow_rejects_invalid_token(hass, freezer, listenbrainz, config_entry):
    freezer.move_to(NOW)
    await setup(hass, config_entry)
    listenbrainz.token_user = None

    result = await hass.config_entries.options.async_init(config_entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"scan_interval": 180, "token": "bad"}
    )

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "invalid_auth"}


async def test_options_flow_without_token_needs_no_request(
    hass, freezer, listenbrainz, config_entry
):
    freezer.move_to(NOW)
    await setup(hass, config_entry)
    listenbrainz.requests.clear()

    result = await hass.config_entries.options.async_init(config_entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"scan_interval": 120}
    )
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert config_entry.options == {"scan_interval": 120, "token": ""}
    assert "validate-token" not in listenbrainz.requests


async def test_options_flow_rejects_too_short_interval(hass, freezer, listenbrainz, config_entry):
    freezer.move_to(NOW)
    await setup(hass, config_entry)

    result = await hass.config_entries.options.async_init(config_entry.entry_id)
    with pytest.raises(Exception):
        await hass.config_entries.options.async_configure(
            result["flow_id"], {"scan_interval": 15}
        )
