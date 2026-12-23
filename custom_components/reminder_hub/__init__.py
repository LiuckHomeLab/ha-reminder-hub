"""Reminder Hub: promemoria configurabili da interfaccia.

Pannello in barra laterale (privati/tutti con permessi lato
server), card compatta, notifiche con Fatto/Rimanda 10 min/1 ora,
Salta prossima e Pausa per un periodo, insistenza e
storico. Nessun destinatario di default.
"""

from __future__ import annotations

import logging
import os

import voluptuous as vol
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, ServiceCall, SupportsResponse
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import config_validation as cv

from .const import (
    CARD_URL,
    DOMAIN,
    FRONTEND_URL,
    PANEL_ELEMENT,
    PANEL_ICON,
    PANEL_TITLE,
    PANEL_URL,
    PANEL_URL_PATH,
    PLATFORMS,
    VERSION,
)
from .manager import ReminderHubManager, get_manager
from .phone_api import ReminderHubPhoneApi
from .reminders import ReminderError
from .websocket import async_register_websocket

_LOGGER = logging.getLogger(__name__)
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def _async_register_frontend(hass: HomeAssistant) -> None:
    if "frontend" not in hass.config.components or "http" not in hass.config.components:
        return
    try:
        from homeassistant.components.frontend import (
            add_extra_js_url,
            async_register_built_in_panel,
            async_remove_panel,
        )
        from homeassistant.components.http import StaticPathConfig

        frontend_dir = os.path.join(os.path.dirname(__file__), "frontend")
        await hass.http.async_register_static_paths(
            [StaticPathConfig(FRONTEND_URL, frontend_dir, False)]
        )
        add_extra_js_url(hass, f"{CARD_URL}?v={VERSION}")
        # Sostituisci sempre la registrazione: senza rimozione, un reload
        # dell'integrazione lascerebbe module_url/tag della versione vecchia.
        try:
            async_remove_panel(hass, PANEL_URL_PATH)
        except (KeyError, ValueError):
            pass
        try:
            async_register_built_in_panel(
                hass,
                component_name="custom",
                sidebar_title=PANEL_TITLE,
                sidebar_icon=PANEL_ICON,
                frontend_url_path=PANEL_URL_PATH,
                config={
                    "_panel_custom": {
                        "name": PANEL_ELEMENT,
                        "module_url": f"{PANEL_URL}?v={VERSION}",
                        "embed_iframe": False,
                        "trust_external": False,
                    }
                },
                require_admin=False,
            )
        except ValueError:
            _LOGGER.debug("Pannello Reminder Hub già registrato")
    except Exception:  # noqa: BLE001
        _LOGGER.exception("Registrazione frontend Reminder Hub fallita")


def _register_services(hass: HomeAssistant) -> None:

    async def _call(method: str, call: ServiceCall) -> None:
        manager = get_manager(hass)
        if manager is None:
            raise HomeAssistantError("Reminder Hub non configurata")
        user_id = call.context.user_id
        user = await hass.auth.async_get_user(user_id) if user_id else None
        is_admin = bool(user and user.is_admin)
        try:
            if method == "done":
                await manager.async_done(call.data["occurrence_id"], user_id, is_admin)
            elif method == "skip":
                await manager.async_skip(call.data["occurrence_id"], user_id, is_admin)
            elif method == "skip_next":
                await manager.async_skip_next(
                    call.data["reminder_id"], user_id, is_admin
                )
            elif method == "pause":
                await manager.async_pause(
                    call.data["reminder_id"], call.data.get("until"),
                    user_id, is_admin,
                )
            elif method == "resume":
                await manager.async_resume(
                    call.data["reminder_id"], user_id, is_admin
                )
            else:
                await manager.async_snooze(
                    call.data["occurrence_id"], call.data.get("minutes"),
                    user_id, is_admin, choice=call.data.get("choice"),
                )
        except ReminderError as err:
            raise HomeAssistantError(str(err)) from err

    async def _done(call: ServiceCall) -> None:
        await _call("done", call)

    async def _skip(call: ServiceCall) -> None:
        await _call("skip", call)

    async def _snooze(call: ServiceCall) -> None:
        await _call("snooze", call)

    async def _skip_next(call: ServiceCall) -> None:
        await _call("skip_next", call)

    async def _pause(call: ServiceCall) -> None:
        await _call("pause", call)

    async def _resume(call: ServiceCall) -> None:
        await _call("resume", call)

    async def _maintenance_call(method: str, call: ServiceCall) -> None:
        manager = get_manager(hass)
        if manager is None:
            raise HomeAssistantError("Reminder Hub non configurata")
        user_id = call.context.user_id
        user = await hass.auth.async_get_user(user_id) if user_id else None
        is_admin = bool(user and user.is_admin)
        try:
            if method == "done":
                await manager.async_maintenance_done(
                    call.data["maintenance_id"], user_id, is_admin
                )
            elif method == "snooze":
                await manager.async_maintenance_snooze(
                    call.data["maintenance_id"], call.data.get("choice"),
                    user_id, is_admin,
                )
            elif method == "pause":
                await manager.async_maintenance_pause(
                    call.data["maintenance_id"], user_id, is_admin
                )
            else:
                await manager.async_maintenance_resume(
                    call.data["maintenance_id"], user_id, is_admin
                )
        except ReminderError as err:
            raise HomeAssistantError(str(err)) from err

    async def _maintenance_done(call: ServiceCall) -> None:
        await _maintenance_call("done", call)

    async def _maintenance_snooze(call: ServiceCall) -> None:
        await _maintenance_call("snooze", call)

    async def _maintenance_pause(call: ServiceCall) -> None:
        await _maintenance_call("pause", call)

    async def _maintenance_resume(call: ServiceCall) -> None:
        await _maintenance_call("resume", call)

    async def _import_reminders(call: ServiceCall) -> dict:
        manager = get_manager(hass)
        if manager is None:
            raise HomeAssistantError("Reminder Hub non configurata")
        user_id = call.context.user_id
        user = await hass.auth.async_get_user(user_id) if user_id else None
        if not user or not user.is_admin:
            raise HomeAssistantError(
                "importazione promemoria riservata agli amministratori"
            )
        try:
            return await manager.async_import_reminders(
                call.data.get("reminders"),
                user_id,
                True,
                update_existing=bool(call.data.get("update_existing", False)),
            )
        except ReminderError as err:
            raise HomeAssistantError(str(err)) from err

    schema = vol.Schema({vol.Required("occurrence_id"): cv.string})
    if not hass.services.has_service(DOMAIN, "done"):
        hass.services.async_register(DOMAIN, "done", _done, schema=schema)
    if not hass.services.has_service(DOMAIN, "skip"):
        hass.services.async_register(DOMAIN, "skip", _skip, schema=schema)
    if not hass.services.has_service(DOMAIN, "snooze"):
        hass.services.async_register(
            DOMAIN, "snooze", _snooze,
            schema=schema.extend({
                vol.Optional("choice"): vol.In(["10m", "1h", "tomorrow"]),
                vol.Optional("minutes"): vol.All(int, vol.Range(5, 1440)),
            }),
        )
    reminder_schema = vol.Schema({vol.Required("reminder_id"): cv.string})
    if not hass.services.has_service(DOMAIN, "skip_next"):
        hass.services.async_register(
            DOMAIN, "skip_next", _skip_next, schema=reminder_schema
        )
    if not hass.services.has_service(DOMAIN, "pause"):
        hass.services.async_register(
            DOMAIN, "pause", _pause,
            schema=reminder_schema.extend(
                {vol.Required("until"): cv.string}
            ),
        )
    if not hass.services.has_service(DOMAIN, "resume"):
        hass.services.async_register(
            DOMAIN, "resume", _resume, schema=reminder_schema
        )
    maintenance_schema = vol.Schema({vol.Required("maintenance_id"): cv.string})
    if not hass.services.has_service(DOMAIN, "maintenance_done"):
        hass.services.async_register(
            DOMAIN, "maintenance_done", _maintenance_done,
            schema=maintenance_schema,
        )
    if not hass.services.has_service(DOMAIN, "maintenance_snooze"):
        hass.services.async_register(
            DOMAIN, "maintenance_snooze", _maintenance_snooze,
            schema=maintenance_schema.extend(
                {vol.Required("choice"): vol.In(["1d", "7d", "30d"])}
            ),
        )
    if not hass.services.has_service(DOMAIN, "maintenance_pause"):
        hass.services.async_register(
            DOMAIN, "maintenance_pause", _maintenance_pause,
            schema=maintenance_schema,
        )
    if not hass.services.has_service(DOMAIN, "maintenance_resume"):
        hass.services.async_register(
            DOMAIN, "maintenance_resume", _maintenance_resume,
            schema=maintenance_schema,
        )
    if not hass.services.has_service(DOMAIN, "import_reminders"):
        hass.services.async_register(
            DOMAIN,
            "import_reminders",
            _import_reminders,
            schema=vol.Schema(
                {
                    vol.Required("reminders"): [dict],
                    vol.Optional("update_existing", default=False): cv.boolean,
                }
            ),
            supports_response=SupportsResponse.OPTIONAL,
        )


async def async_setup(hass: HomeAssistant, config: dict) -> bool:
    async_register_websocket(hass)
    await _async_register_frontend(hass)
    _register_services(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    manager = ReminderHubManager(hass, dict(entry.options or {}))
    data = hass.data.setdefault(DOMAIN, {})
    data["manager"] = manager
    # API interna per Habix Home (widget telefono): solo in processo,
    # nessun servizio/websocket nuovo. Tracciata per entry così
    # l'unload di una entry non la toglie alle altre.
    data.setdefault("_managers", {})[entry.entry_id] = manager
    data.setdefault("_phone_apis", {})[entry.entry_id] = (
        ReminderHubPhoneApi(manager)
    )
    data["phone_api"] = data["_phone_apis"][entry.entry_id]
    await manager.async_start()
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_reload))
    return True


async def _async_reload(hass: HomeAssistant, entry: ConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    data = hass.data.get(DOMAIN, {})
    managers = data.get("_managers") or {}
    manager = managers.pop(entry.entry_id, None)
    if manager is None and not managers:
        # Entry mai tracciata (setup incompleto): fallback storico.
        manager = get_manager(hass)
    phone_apis = data.get("_phone_apis") or {}
    phone_apis.pop(entry.entry_id, None)
    if phone_apis:
        # Restano altre entry: phone_api punta all'ultima rimasta.
        data["phone_api"] = next(reversed(phone_apis.values()))
    else:
        data.pop("phone_api", None)
        data.pop("_phone_apis", None)
    if manager is not None:
        await manager.async_stop()
        if data.get("manager") is manager:
            if managers:
                data["manager"] = next(reversed(managers.values()))
            else:
                data.pop("manager", None)
    if not managers:
        data.pop("_managers", None)
    return unload_ok
