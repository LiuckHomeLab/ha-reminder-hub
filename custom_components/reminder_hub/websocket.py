"""Comandi websocket Reminder Hub.

Permessi lato server: Gestione privato = solo proprietario (nemmeno
admin), tutti = ogni autenticato; viste personali e
Fatto/Rimanda/Salta/Pausa solo destinatario effettivo (telefoni
automatici, gruppi associati in Reminder Hub). Modifica proprietario (admin solo su "tutti"). L'id promemoria viaggia come ``reminder_id`` (``id``
è riservato da HA per la richiesta websocket).
"""

from __future__ import annotations

import voluptuous as vol
from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant, callback

from .const import DOMAIN
from .manager import get_manager
from .reminders import ReminderError


def _user(connection):
    user = connection.user
    return (user.id if user else None, bool(user and user.is_admin))


async def _guard(hass, connection, msg):
    manager = get_manager(hass)
    if manager is None:
        connection.send_error(msg["id"], "not_configured", "Reminder Hub non configurata")
    return manager


async def _list(hass, connection, msg):
    manager = await _guard(hass, connection, msg)
    if manager:
        user_id, is_admin = _user(connection)
        connection.send_result(msg["id"], await manager.async_list(user_id, is_admin))


async def _my_pending_count(hass, connection, msg):
    manager = await _guard(hass, connection, msg)
    if manager:
        user_id, is_admin = _user(connection)
        connection.send_result(msg["id"], await manager.async_my_pending_count(user_id, is_admin))


async def _save(hass, connection, msg):
    manager = await _guard(hass, connection, msg)
    if not manager:
        return
    user_id, is_admin = _user(connection)
    payload = {k: v for k, v in msg.items() if k not in ("id", "type")}
    try:
        record = await manager.async_save(payload, user_id, is_admin)
    except ReminderError as err:
        connection.send_error(msg["id"], "invalid_reminder", str(err))
        return
    connection.send_result(msg["id"], {"reminder": record})


async def _delete(hass, connection, msg):
    manager = await _guard(hass, connection, msg)
    if not manager:
        return
    user_id, is_admin = _user(connection)
    try:
        deleted = await manager.async_delete(msg["reminder_id"], user_id, is_admin)
    except ReminderError as err:
        connection.send_error(msg["id"], "not_allowed", str(err))
        return
    connection.send_result(msg["id"], {"deleted": deleted})


def _occ_handler(method: str):
    async def _handler(hass, connection, msg):
        manager = await _guard(hass, connection, msg)
        if not manager:
            return
        user_id, is_admin = _user(connection)
        try:
            if method == "snooze":
                result = await manager.async_snooze(
                    msg["occurrence_id"], msg.get("minutes"), user_id, is_admin,
                    choice=msg.get("choice"),
                )
            elif method == "unsnooze":
                result = await manager.async_unsnooze(
                    msg["occurrence_id"], user_id, is_admin
                )
            elif method == "unskip":
                result = await manager.async_unskip(
                    msg["occurrence_id"], user_id, is_admin
                )
            elif method == "done":
                result = await manager.async_done(msg["occurrence_id"], user_id, is_admin)
            else:
                result = await manager.async_skip(msg["occurrence_id"], user_id, is_admin)
        except ReminderError as err:
            connection.send_error(msg["id"], "invalid_occurrence", str(err))
            return
        connection.send_result(msg["id"], {"occurrence": result})

    return _handler


def _reminder_handler(method: str):
    async def _handler(hass, connection, msg):
        manager = await _guard(hass, connection, msg)
        if not manager:
            return
        user_id, is_admin = _user(connection)
        try:
            if method == "skip_next":
                result = await manager.async_skip_next(
                    msg["reminder_id"], user_id, is_admin,
                    expected_at=msg.get("scheduled_at"),
                )
                connection.send_result(msg["id"], {"occurrence": result})
                return
            if method == "pause":
                result = await manager.async_pause(
                    msg["reminder_id"], msg.get("until"), user_id, is_admin
                )
            else:
                result = await manager.async_resume(
                    msg["reminder_id"], user_id, is_admin
                )
        except ReminderError as err:
            connection.send_error(msg["id"], "not_allowed", str(err))
            return
        connection.send_result(msg["id"], {"reminder": result})

    return _handler


async def _recipient_users(hass, connection, msg):
    manager = await _guard(hass, connection, msg)
    if not manager:
        return
    user_id, is_admin = _user(connection)
    try:
        result = await manager.async_set_recipient_users(
            msg["service"], msg.get("user_ids") or [], user_id, is_admin
        )
    except ReminderError as err:
        connection.send_error(msg["id"], "not_allowed", str(err))
        return
    connection.send_result(msg["id"], result)


async def _recipient_visibility(hass, connection, msg):
    manager = await _guard(hass, connection, msg)
    if not manager:
        return
    user_id, is_admin = _user(connection)
    try:
        result = await manager.async_set_recipient_visibility(
            msg["service"], bool(msg["visible"]), user_id, is_admin
        )
    except ReminderError as err:
        connection.send_error(msg["id"], "not_allowed", str(err))
        return
    connection.send_result(msg["id"], result)


async def _maintenance_save(hass, connection, msg):
    manager = await _guard(hass, connection, msg)
    if not manager:
        return
    user_id, is_admin = _user(connection)
    payload = {k: v for k, v in msg.items() if k not in ("id", "type")}
    try:
        record = await manager.async_maintenance_save(payload, user_id, is_admin)
    except ReminderError as err:
        connection.send_error(msg["id"], "invalid_maintenance", str(err))
        return
    connection.send_result(msg["id"], {"maintenance": record})


def _maintenance_handler(method: str):
    async def _handler(hass, connection, msg):
        manager = await _guard(hass, connection, msg)
        if not manager:
            return
        user_id, is_admin = _user(connection)
        try:
            if method == "delete":
                result = await manager.async_maintenance_delete(
                    msg["maintenance_id"], user_id, is_admin
                )
                connection.send_result(msg["id"], {"deleted": result})
                return
            if method == "done":
                result = await manager.async_maintenance_done(
                    msg["maintenance_id"], user_id, is_admin
                )
            elif method == "snooze":
                result = await manager.async_maintenance_snooze(
                    msg["maintenance_id"], msg.get("choice"), user_id, is_admin
                )
            elif method == "pause":
                result = await manager.async_maintenance_pause(
                    msg["maintenance_id"], user_id, is_admin
                )
            else:
                result = await manager.async_maintenance_resume(
                    msg["maintenance_id"], user_id, is_admin
                )
        except ReminderError as err:
            connection.send_error(msg["id"], "not_allowed", str(err))
            return
        connection.send_result(msg["id"], {"maintenance": result})

    return _handler


async def _test(hass, connection, msg):
    manager = await _guard(hass, connection, msg)
    if not manager:
        return
    user_id, is_admin = _user(connection)
    try:
        sent = await manager.async_test(msg["reminder_id"], user_id, is_admin)
    except ReminderError as err:
        connection.send_error(msg["id"], "test_failed", str(err))
        return
    connection.send_result(msg["id"], {"sent": sent})


_COMMANDS = (
    ("list", {}, _list),
    ("my_pending_count", {}, _my_pending_count),
    ("save", {
        vol.Required("title"): str,
        vol.Optional("reminder_id"): vol.Any(str, None),
        vol.Optional("message"): vol.Any(str, None),
        vol.Optional("icon"): vol.Any(str, None),
        vol.Optional("enabled"): bool,
        vol.Optional("time"): str,
        vol.Optional("times"): [str],
        vol.Optional("recurrence"): str,
        vol.Optional("days"): [int],
        vol.Optional("once_date"): vol.Any(str, None),
        vol.Optional("auto_delete"): str,
        vol.Optional("month_day"): vol.Any(int, None),
        vol.Optional("last_days"): vol.Any(int, None),
        vol.Optional("interval_days"): vol.Any(int, None),
        vol.Optional("start_date"): vol.Any(str, None),
        vol.Optional("end_date"): vol.Any(str, None),
        vol.Optional("recipients"): [str],
        vol.Optional("visibility"): str,
        vol.Optional("require_confirmation"): bool,
        vol.Optional("confirm_skips_rest_of_day"): bool,
        vol.Optional("allow_snooze"): bool,
        vol.Optional("snooze_minutes"): vol.Any(int, None),
        vol.Optional("insist_enabled"): bool,
        vol.Optional("insist_every_minutes"): vol.Any(int, None),
        vol.Optional("insist_max"): vol.Any(int, None),
    }, _save),
    ("delete", {vol.Required("reminder_id"): str}, _delete),
    ("done", {vol.Required("occurrence_id"): str}, _occ_handler("done")),
    ("skip", {vol.Required("occurrence_id"): str}, _occ_handler("skip")),
    ("snooze", {
        vol.Required("occurrence_id"): str,
        vol.Optional("minutes"): vol.Any(int, None),
        vol.Optional("choice"): vol.Any(
            vol.In(["10m", "1h", "tomorrow"]), None
        ),
    }, _occ_handler("snooze")),
    ("unsnooze", {vol.Required("occurrence_id"): str}, _occ_handler("unsnooze")),
    ("unskip", {vol.Required("occurrence_id"): str}, _occ_handler("unskip")),
    ("skip_next", {
        vol.Required("reminder_id"): str,
        vol.Optional("scheduled_at"): vol.Any(str, None),
    }, _reminder_handler("skip_next")),
    ("pause", {
        vol.Required("reminder_id"): str,
        vol.Required("until"): str,
    }, _reminder_handler("pause")),
    ("resume", {vol.Required("reminder_id"): str}, _reminder_handler("resume")),
    ("test", {vol.Required("reminder_id"): str}, _test),
    ("maintenance_save", {
        vol.Required("name"): str,
        vol.Optional("maintenance_id"): vol.Any(str, None),
        vol.Optional("category"): str,
        vol.Optional("icon"): vol.Any(str, None),
        vol.Optional("notes"): vol.Any(str, None),
        vol.Optional("enabled"): bool,
        vol.Optional("interval_days"): vol.Any(int, None),
        vol.Optional("last_done_date"): vol.Any(str, None),
        vol.Optional("next_due_date"): vol.Any(str, None),
        vol.Optional("lead_days"): vol.Any(int, None),
        vol.Optional("notify_time"): str,
        vol.Optional("sensor_entity_id"): vol.Any(str, None),
        vol.Optional("sensor_operator"): str,
        vol.Optional("sensor_threshold"): vol.Any(int, float, None),
        vol.Optional("recipients"): [str],
        vol.Optional("visibility"): str,
    }, _maintenance_save),
    ("maintenance_delete", {vol.Required("maintenance_id"): str},
     _maintenance_handler("delete")),
    ("maintenance_done", {vol.Required("maintenance_id"): str},
     _maintenance_handler("done")),
    ("maintenance_snooze", {
        vol.Required("maintenance_id"): str,
        vol.Required("choice"): vol.In(["1d", "7d", "30d"]),
    }, _maintenance_handler("snooze")),
    ("maintenance_pause", {vol.Required("maintenance_id"): str},
     _maintenance_handler("pause")),
    ("maintenance_resume", {vol.Required("maintenance_id"): str},
     _maintenance_handler("resume")),
    ("recipient_users", {
        vol.Required("service"): str,
        vol.Optional("user_ids"): [str],
    }, _recipient_users),
    ("recipient_visibility", {
        vol.Required("service"): str,
        vol.Required("visible"): bool,
    }, _recipient_visibility),
)


@callback
def async_register_websocket(hass: HomeAssistant) -> None:
    data = hass.data.setdefault(DOMAIN, {})
    if data.get("websocket_registered"):
        return
    data["websocket_registered"] = True
    for suffix, schema, handler in _COMMANDS:
        command = websocket_api.websocket_command(
            {vol.Required("type"): f"{DOMAIN}/{suffix}", **schema}
        )(websocket_api.async_response(handler))
        websocket_api.async_register_command(hass, command)
