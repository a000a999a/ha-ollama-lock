"""Config flow for Ollama Network Lock."""
from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry, ConfigFlow, OptionsFlow
from homeassistant.const import CONF_HOST, CONF_PORT
from homeassistant.core import callback

from .const import (
    CONF_TOKEN,
    CONF_UNLOCK_MINUTES,
    DEFAULT_HOST,
    DEFAULT_PORT,
    DEFAULT_UNLOCK_MINUTES,
    DOMAIN,
    MAX_UNLOCK_MINUTES,
)
from .coordinator import OllamaLockApiError, async_api_request

MINUTES = vol.All(vol.Coerce(int), vol.Range(min=1, max=MAX_UNLOCK_MINUTES))


class OllamaLockConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None):
        errors: dict[str, str] = {}
        if user_input is not None:
            host, port = user_input[CONF_HOST], user_input[CONF_PORT]
            await self.async_set_unique_id(f"{host}:{port}")
            self._abort_if_unique_id_configured()
            try:
                await async_api_request(
                    self.hass, host, port, user_input[CONF_TOKEN], "GET", "/status"
                )
            except OllamaLockApiError as err:
                errors["base"] = "invalid_auth" if str(err) == "invalid_auth" else "cannot_connect"
            else:
                return self.async_create_entry(title=f"Ollama ({host})", data=user_input)

        schema = vol.Schema(
            {
                vol.Required(CONF_HOST, default=DEFAULT_HOST): str,
                vol.Required(CONF_PORT, default=DEFAULT_PORT): vol.Coerce(int),
                vol.Required(CONF_TOKEN): str,
                vol.Required(CONF_UNLOCK_MINUTES, default=DEFAULT_UNLOCK_MINUTES): MINUTES,
            }
        )
        return self.async_show_form(step_id="user", data_schema=schema, errors=errors)

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return OllamaLockOptionsFlow()


class OllamaLockOptionsFlow(OptionsFlow):
    async def async_step_init(self, user_input: dict[str, Any] | None = None):
        if user_input is not None:
            return self.async_create_entry(title="", data=user_input)
        current = self.config_entry.options.get(
            CONF_UNLOCK_MINUTES,
            self.config_entry.data.get(CONF_UNLOCK_MINUTES, DEFAULT_UNLOCK_MINUTES),
        )
        schema = vol.Schema({vol.Required(CONF_UNLOCK_MINUTES, default=current): MINUTES})
        return self.async_show_form(step_id="init", data_schema=schema)
