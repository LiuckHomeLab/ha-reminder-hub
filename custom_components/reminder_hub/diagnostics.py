"""Diagnostica Reminder Hub: conteggi, nessun contenuto personale."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .const import VERSION
from .manager import get_manager


async def async_get_config_entry_diagnostics(hass: HomeAssistant, entry: ConfigEntry):
    manager = get_manager(hass)
    summary = await manager.async_summary() if manager else {}
    return {
        "version": VERSION,
        "options": dict(entry.options or {}),
        "reminders_count": summary.get("reminders_count", 0),
        "due_count": summary.get("due_count", 0),
        "maintenance_count": summary.get("maintenance_count", 0),
        "maintenance_due_count": summary.get("maintenance_due_count", 0),
        "maintenance_check_count": summary.get("maintenance_check_count", 0),
    }
