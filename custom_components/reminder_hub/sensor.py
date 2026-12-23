"""Sensore riepilogo Reminder Hub: solo conteggi condivisi, nessun titolo."""

from __future__ import annotations

from homeassistant.components.sensor import SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN, VERSION
from .manager import get_manager


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    async_add_entities([ReminderHubNextSensor(hass, entry)])


class ReminderHubNextSensor(SensorEntity):
    _attr_has_entity_name = True
    _attr_name = "Prossimo promemoria"
    _attr_icon = "mdi:bell-ring-outline"
    _attr_suggested_object_id = "reminder_hub_prossimo"

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self._attr_unique_id = f"{entry.entry_id}_next"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name="Reminder Hub",
            manufacturer="Reminder Hub",
            sw_version=VERSION,
        )
        self._summary: dict = {}
        self._unsub = None

    async def async_added_to_hass(self) -> None:
        manager = get_manager(self.hass)
        if manager:
            self._unsub = manager.add_listener(self._refresh)
        await self._load()

    async def async_will_remove_from_hass(self) -> None:
        if self._unsub:
            self._unsub()

    @callback
    def _refresh(self) -> None:
        self.hass.async_create_task(self._load())

    async def _load(self) -> None:
        manager = get_manager(self.hass)
        if manager:
            self._summary = await manager.async_summary()
            self.async_write_ha_state()

    @property
    def native_value(self):
        return self._summary.get("due_count", 0)

    @property
    def extra_state_attributes(self):
        return {
            "next_at": self._summary.get("next_at"),
            "due_count": self._summary.get("due_count", 0),
            "reminders_count": self._summary.get("reminders_count", 0),
            "maintenance_due_count": self._summary.get("maintenance_due_count", 0),
            "maintenance_check_count": self._summary.get("maintenance_check_count", 0),
            "maintenance_count": self._summary.get("maintenance_count", 0),
        }
