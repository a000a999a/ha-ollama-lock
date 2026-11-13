"""Switch: on = Ollama is cut off from the internet, off = download mode."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import CONF_UNLOCK_MINUTES, DEFAULT_UNLOCK_MINUTES, DOMAIN
from .coordinator import OllamaLockCoordinator


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    async_add_entities([OllamaLockSwitch(hass.data[DOMAIN][entry.entry_id], entry)])


class OllamaLockSwitch(CoordinatorEntity[OllamaLockCoordinator], SwitchEntity):
    _attr_has_entity_name = True
    _attr_translation_key = "network_lock"

    def __init__(self, coordinator: OllamaLockCoordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator)
        self._entry = entry
        self._attr_unique_id = f"{entry.entry_id}_network_lock"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=entry.title,
            entry_type=DeviceEntryType.SERVICE,
        )

    @property
    def is_on(self) -> bool:
        return self.coordinator.data["status"] == "locked"

    @property
    def icon(self) -> str:
        return "mdi:shield-lock" if self.is_on else "mdi:shield-off-outline"

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        relock_at = self.coordinator.data.get("relock_at")
        if self.is_on or not relock_at:
            return {"relock_at": None}
        return {"relock_at": datetime.fromtimestamp(relock_at, timezone.utc).isoformat()}

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self.coordinator.async_lock()

    async def async_turn_off(self, **kwargs: Any) -> None:
        minutes = self._entry.options.get(
            CONF_UNLOCK_MINUTES,
            self._entry.data.get(CONF_UNLOCK_MINUTES, DEFAULT_UNLOCK_MINUTES),
        )
        await self.coordinator.async_unlock(int(minutes))
