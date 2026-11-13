"""Talks to ollama-lock-api on the Ollama host."""
from __future__ import annotations

from datetime import timedelta
import logging
from typing import Any

import aiohttp

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, CONF_PORT
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import CONF_TOKEN, DOMAIN

_LOGGER = logging.getLogger(__name__)

POLL_TIMEOUT = aiohttp.ClientTimeout(total=10)
# Locking and unlocking restart Ollama, which can take a while.
ACTION_TIMEOUT = aiohttp.ClientTimeout(total=60)


class OllamaLockApiError(HomeAssistantError):
    """The lock API refused a request or could not be reached."""


async def async_api_request(
    hass: HomeAssistant,
    host: str,
    port: int,
    token: str,
    method: str,
    path: str,
    timeout: aiohttp.ClientTimeout = POLL_TIMEOUT,
) -> dict[str, Any]:
    session = async_get_clientsession(hass)
    url = f"http://{host}:{port}{path}"
    headers = {"Authorization": f"Bearer {token}"}
    try:
        async with session.request(method, url, headers=headers, timeout=timeout) as resp:
            if resp.status == 401:
                raise OllamaLockApiError("invalid_auth")
            payload = await resp.json()
            if resp.status != 200:
                raise OllamaLockApiError(payload.get("error", f"HTTP {resp.status}"))
            return payload
    except (aiohttp.ClientError, TimeoutError, ValueError) as err:
        raise OllamaLockApiError(f"cannot_connect: {err}") from err


class OllamaLockCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        super().__init__(hass, _LOGGER, name=DOMAIN, update_interval=timedelta(seconds=30))
        self._host = entry.data[CONF_HOST]
        self._port = entry.data[CONF_PORT]
        self._token = entry.data[CONF_TOKEN]

    async def _request(self, method: str, path: str, timeout=POLL_TIMEOUT) -> dict[str, Any]:
        return await async_api_request(
            self.hass, self._host, self._port, self._token, method, path, timeout
        )

    async def _async_update_data(self) -> dict[str, Any]:
        try:
            return await self._request("GET", "/status")
        except OllamaLockApiError as err:
            raise UpdateFailed(str(err)) from err

    async def async_lock(self) -> None:
        self.async_set_updated_data(await self._request("POST", "/lock", ACTION_TIMEOUT))

    async def async_unlock(self, minutes: int) -> None:
        self.async_set_updated_data(
            await self._request("POST", f"/unlock?minutes={minutes}", ACTION_TIMEOUT)
        )
