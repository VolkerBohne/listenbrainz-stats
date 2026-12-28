"""Config flow for ListenBrainz Stats."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.const import CONF_SCAN_INTERVAL, CONF_USERNAME
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.selector import (
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from listenbrainz_stats import ListenBrainzClient, ListenBrainzError
from listenbrainz_stats.api import STATUS_INVALID_TOKEN

from .const import (
    CONF_TOKEN,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    LOGGER,
    MAX_SCAN_INTERVAL,
    MIN_SCAN_INTERVAL,
    STATUS_USER_NOT_FOUND,
)
from .coordinator import entry_token

TOKEN_SELECTOR = TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))

USER_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_USERNAME): str,
        vol.Optional(CONF_TOKEN): TOKEN_SELECTOR,
    }
)


def _check(client: ListenBrainzClient, check_user: bool) -> str:
    """Blocking checks; return the user name to store."""
    username = client.username
    if check_user:
        client.get_listen_count()
    if client.token:
        token_user = client.validate_token()
        if token_user.lower() != username.lower():
            raise TokenUserMismatch(token_user)
        username = token_user
    return username


class TokenUserMismatch(Exception):
    """The token belongs to another ListenBrainz user."""


async def _validate(
    hass: HomeAssistant, username: str, token: str | None, *, check_user: bool = True
) -> tuple[str | None, str | None]:
    """Check user and token; return the canonical user name or an error key.

    Costs one request (listen-count), plus one (validate-token) with a token.
    """
    client = ListenBrainzClient(username, token)
    try:
        name = await hass.async_add_executor_job(_check, client, check_user)
    except TokenUserMismatch:
        return None, "token_user_mismatch"
    except ListenBrainzError as err:
        if err.status == STATUS_USER_NOT_FOUND:
            return None, "user_not_found"
        if err.status == STATUS_INVALID_TOKEN:
            return None, "invalid_auth"
        return None, "cannot_connect"
    except Exception:  # noqa: BLE001
        LOGGER.exception("Unexpected error while validating ListenBrainz settings")
        return None, "unknown"
    return name, None


class ListenBrainzStatsConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for ListenBrainz Stats."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            username = user_input[CONF_USERNAME].strip()
            token = (user_input.get(CONF_TOKEN) or "").strip() or None
            name, error = await _validate(self.hass, username, token)
            if error:
                errors["base"] = error
            else:
                # ListenBrainz finds user names regardless of case.
                await self.async_set_unique_id(name.lower())
                self._abort_if_unique_id_configured()
                data = {CONF_USERNAME: name}
                if token:
                    data[CONF_TOKEN] = token
                return self.async_create_entry(title=f"ListenBrainz {name}", data=data)

        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(USER_SCHEMA, user_input),
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry) -> ListenBrainzStatsOptionsFlow:
        return ListenBrainzStatsOptionsFlow()


class ListenBrainzStatsOptionsFlow(OptionsFlow):
    """Change the update interval and the optional token."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            token = (user_input.get(CONF_TOKEN) or "").strip()
            error = None
            if token:
                _, error = await _validate(
                    self.hass,
                    self.config_entry.data[CONF_USERNAME],
                    token,
                    check_user=False,
                )
            if error:
                errors["base"] = error
            else:
                return self.async_create_entry(
                    data={
                        CONF_SCAN_INTERVAL: user_input[CONF_SCAN_INTERVAL],
                        CONF_TOKEN: token,
                    }
                )

        current = self.config_entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
        schema = vol.Schema(
            {
                vol.Required(CONF_SCAN_INTERVAL, default=current): vol.All(
                    vol.Coerce(int),
                    vol.Range(min=MIN_SCAN_INTERVAL, max=MAX_SCAN_INTERVAL),
                ),
                vol.Optional(CONF_TOKEN): TOKEN_SELECTOR,
            }
        )
        suggested = {CONF_TOKEN: entry_token(self.config_entry) or ""}
        if user_input is not None:
            suggested = user_input
        return self.async_show_form(
            step_id="init",
            data_schema=self.add_suggested_values_to_schema(schema, suggested),
            errors=errors,
        )
