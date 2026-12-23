"""Logica pura Manutenzioni Reminder Hub: validazione, stati, soglie.

Nessuna dipendenza da Home Assistant: testabile da sola. Nessun dato
personale di default: attività, destinatari e sensori sempre da
configurare. Le manutenzioni vivono nello stesso store dei
promemoria, in una sezione versionata separata (``maintenance``):
store vecchi senza la sezione vengono migrati in modo sicuro senza
toccare promemoria, occorrenze o storico esistenti.
"""

from __future__ import annotations

import re
import uuid
from datetime import date, datetime, timedelta
from typing import Any

from .reminders import (
    LEGACY_VISIBILITIES,
    VISIBILITIES,
    ReminderError,
    _clean_text,
    _int_range,
    _parse_date,
    _parse_time,
    can_confirm,
    can_delete,
    can_edit,
    can_manage_view,
    normalize_recipients,
)

MAINTENANCE_SCHEMA = 1
MAX_MAINTENANCE = 200
MAX_MAINTENANCE_HISTORY = 20

# Categorie preset (chiave, etichetta, icona di partenza).
CATEGORIES = (
    ("batterie", "Batterie", "🔋"),
    ("filtri", "Filtri", "🌬️"),
    ("acqua", "Acqua e sale", "💧"),
    ("elettrodomestici", "Elettrodomestici", "🧺"),
    ("riscaldamento", "Riscaldamento", "🔥"),
    ("sicurezza", "Sicurezza", "🛡️"),
    ("casa", "Casa", "🏠"),
    ("giardino", "Giardino", "🌱"),
    ("veicolo", "Veicolo", "🚗"),
    ("scadenze", "Scadenze", "📅"),
    ("altro", "Altro", "🔧"),
)
CATEGORY_KEYS = tuple(key for key, _label, _icon in CATEGORIES)
CATEGORY_ICONS = {key: icon for key, _label, icon in CATEGORIES}
ICONS = (
    "🔧", "🔋", "🌬️", "💧", "🧂", "✨", "🧺", "🍽️", "🔥", "❄️",
    "🛡️", "🏠", "🌱", "🚗", "📅", "💡", "🧹", "🪟", "🚿", "⚙️",
)
OPERATORS = ("below", "above")
SNOOZE_CHOICES = ("1d", "7d", "30d")
SNOOZE_DAYS = {"1d": 1, "7d": 7, "30d": 30}
# Stati mostrati in pannello: ok / in arrivo / scaduta / da controllare,
# più pausa e disattivata come stati di servizio.
STATUSES = ("ok", "upcoming", "due", "check", "paused", "disabled")
_ENTITY_RE = re.compile(r"^[a-z0-9_]+\.[a-z0-9_]+$")


def _optional_int(value: Any, field: str, low: int, high: int) -> int | None:
    if value in (None, ""):
        return None
    return _int_range(value, field, low, high, low)


def _optional_float(value: Any, field: str) -> float | None:
    if value in (None, ""):
        return None
    try:
        number = float(str(value).replace(",", "."))
    except (TypeError, ValueError) as err:
        raise ReminderError(f"{field} non valido") from err
    if number != number or number in (float("inf"), float("-inf")):
        raise ReminderError(f"{field} non valido")
    return number


def normalize_maintenance(
    payload: Any,
    *,
    user_id: str | None,
    existing: dict[str, Any] | None = None,
    now_iso: str = "",
    today: date | None = None,
) -> dict[str, Any]:
    """Valida e normalizza un'attività di manutenzione.

    Serve almeno un criterio di scadenza: intervallo in giorni, data
    di scadenza, oppure sensore con soglia. Con intervallo e ultima
    esecuzione la prossima scadenza si calcola da lì; con intervallo
    senza ultima esecuzione serve la prossima scadenza esplicita
    (nessuna data inventata).
    """
    if not isinstance(payload, dict):
        raise ReminderError("payload non valido")
    base = existing or {}
    category = str(payload.get("category") or base.get("category") or "altro")
    if category not in CATEGORY_KEYS:
        raise ReminderError(f"categoria non valida: {category}")
    icon = _clean_text(
        payload.get("icon") or base.get("icon") or CATEGORY_ICONS[category],
        "icona", 8,
    )
    if icon not in ICONS:
        icon = CATEGORY_ICONS[category]
    visibility = str(payload.get("visibility") or base.get("visibility") or "all")
    visibility = LEGACY_VISIBILITIES.get(visibility, visibility)
    if visibility not in VISIBILITIES:
        raise ReminderError(f"visibilità non valida: {visibility}")
    interval_days = _optional_int(
        payload.get("interval_days", base.get("interval_days")),
        "intervallo giorni", 1, 3650,
    )
    last_done_date = _parse_date(
        payload.get("last_done_date", base.get("last_done_date")),
        "ultima esecuzione",
    )
    next_due_date = _parse_date(
        payload.get("next_due_date", base.get("next_due_date")),
        "prossima scadenza",
    )
    # Se l'editor manda ultima esecuzione + intervallo senza scadenza
    # esplicita nuova, la scadenza deriva dall'ultima esecuzione.
    if (
        interval_days
        and last_done_date
        and payload.get("next_due_date") in (None, "")
        and (
            not existing
            or payload.get("last_done_date") != base.get("last_done_date")
            or payload.get("interval_days") != base.get("interval_days")
        )
    ):
        next_due_date = (
            date.fromisoformat(last_done_date) + timedelta(days=interval_days)
        ).isoformat()
    sensor_entity_id = _clean_text(
        payload.get("sensor_entity_id", base.get("sensor_entity_id")),
        "sensore", 120,
    ).lower() or None
    if sensor_entity_id and not _ENTITY_RE.match(sensor_entity_id):
        raise ReminderError("sensore non valido (es. sensor.livello_sale)")
    operator = str(
        payload.get("sensor_operator") or base.get("sensor_operator") or "below"
    )
    if operator not in OPERATORS:
        raise ReminderError(f"operatore soglia non valido: {operator}")
    threshold = _optional_float(
        payload.get("sensor_threshold", base.get("sensor_threshold")), "soglia"
    )
    if sensor_entity_id and threshold is None:
        raise ReminderError("soglia richiesta con il sensore")
    if not sensor_entity_id:
        operator, threshold = "below", None
    if not interval_days and not next_due_date and not sensor_entity_id:
        raise ReminderError(
            "scegli un intervallo, una scadenza o un sensore con soglia"
        )
    if interval_days and not next_due_date and not sensor_entity_id:
        raise ReminderError(
            "con l'intervallo indica l'ultima esecuzione o la prossima scadenza"
        )
    record = {
        "maintenance_id": base.get("maintenance_id") or uuid.uuid4().hex,
        "name": _clean_text(payload.get("name", base.get("name")), "nome", 80, True),
        "category": category,
        "icon": icon,
        "notes": _clean_text(payload.get("notes", base.get("notes")), "note", 500),
        "enabled": bool(payload.get("enabled", base.get("enabled", True))),
        "interval_days": interval_days,
        "last_done_date": last_done_date,
        "next_due_date": next_due_date,
        "lead_days": _int_range(
            payload.get("lead_days", base.get("lead_days")),
            "preavviso giorni", 0, 365, 0,
        ),
        "notify_time": _parse_time(
            payload.get("notify_time") or base.get("notify_time") or "09:00"
        ),
        "sensor_entity_id": sensor_entity_id,
        "sensor_operator": operator,
        "sensor_threshold": threshold,
        "recipients": normalize_recipients(
            payload.get("recipients", base.get("recipients", []))
        ),
        "visibility": visibility,
        "owner_id": base.get("owner_id") or user_id,
        # Stato runtime: mai dal payload editor, solo dalle azioni.
        "paused": bool(base.get("paused", False)),
        "paused_by": base.get("paused_by"),
        "paused_at": base.get("paused_at"),
        "snooze_until": _parse_date(base.get("snooze_until"), "rimanda fino al"),
        "snoozed_by": base.get("snoozed_by"),
        "last_done_at": base.get("last_done_at"),
        "last_done_by": base.get("last_done_by"),
        "notified_keys": list(base.get("notified_keys") or [])[-20:],
        # Soglia: dopo Fatto/Rimanda non riallerta finché il sensore
        # non torna sopra/sotto soglia (riarmo) o scade il rimando.
        "sensor_armed": bool(base.get("sensor_armed", True)),
        "next_retry_at": base.get("next_retry_at"),
        "history": list(base.get("history") or [])[-MAX_MAINTENANCE_HISTORY:],
        "created_at": base.get("created_at") or now_iso,
        "updated_at": now_iso,
        "updated_by": user_id,
    }
    return record


def migrate_maintenance_store(raw: Any) -> dict[str, Any]:
    """Sezione manutenzioni dello store, migrazione sicura.

    Store vecchi (senza sezione), sezione corrotta o schema futuro:
    si riparte da una sezione vuota valida senza toccare il resto
    dello store. Le attività malformate vengono scartate una a una,
    quelle valide restano.
    """
    section = raw if isinstance(raw, dict) else {}
    schema = section.get("schema")
    items_raw = section.get("items")
    items: dict[str, Any] = {}
    if isinstance(items_raw, dict) and isinstance(schema, int) and schema <= MAINTENANCE_SCHEMA:
        for item_id, item in items_raw.items():
            if not isinstance(item, dict):
                continue
            if not item.get("maintenance_id") or not item.get("name"):
                continue
            items[str(item_id)] = item
    return {"schema": MAINTENANCE_SCHEMA, "items": items}


# ---------------------------------------------------------------- permessi
# Stesse regole dei promemoria: Gestione privato = solo proprietario,
# tutti = ogni autenticato; Fatto/Rimanda/Pausa solo destinatario
# effettivo; modifica proprietario (admin solo su "tutti").

def maintenance_can_manage_view(item: dict, user_id: str | None) -> bool:
    return can_manage_view(item, user_id)


def maintenance_can_edit(item: dict, user_id: str | None, is_admin: bool) -> bool:
    return can_edit(item, user_id, is_admin)


def maintenance_can_delete(item: dict, user_id: str | None, is_admin: bool) -> bool:
    return can_delete(item, user_id, is_admin)


def maintenance_can_act(
    item: dict, user_id: str | None, catalog: dict[str, dict] | None = None
) -> bool:
    return can_confirm(item, user_id, catalog)


# ---------------------------------------------------------------- stati

def parse_sensor_value(raw: Any) -> float | None:
    """Valore numerico sensore; None se sconosciuto/non numerico."""
    if raw is None:
        return None
    text = str(raw).strip().lower()
    if text in ("", "unknown", "unavailable", "none", "nan"):
        return None
    try:
        number = float(text.replace(",", "."))
    except ValueError:
        return None
    if number != number or number in (float("inf"), float("-inf")):
        return None
    return number


def sensor_breached(item: dict, value: float | None) -> bool | None:
    """True/False se la soglia è superata; None se non valutabile."""
    if not item.get("sensor_entity_id") or value is None:
        return None
    threshold = item.get("sensor_threshold")
    if threshold is None:
        return None
    if item.get("sensor_operator") == "above":
        return value > float(threshold)
    return value < float(threshold)


def _date_or_none(value: Any) -> date | None:
    try:
        return date.fromisoformat(str(value)[:10]) if value else None
    except ValueError:
        return None


def is_snoozed(item: dict, today: date) -> bool:
    until = _date_or_none(item.get("snooze_until"))
    return bool(until and today < until)


def maintenance_status(
    item: dict, today: date, sensor_value: float | None = None
) -> dict[str, Any]:
    """Stato attività: ok / upcoming / due / check / paused / disabled.

    Priorità: disattivata e pausa prima; poi scaduta per data o per
    soglia; poi sensore da controllare; poi in arrivo entro il
    preavviso; altrimenti ok. ``sensor_warning`` resta vero anche
    quando lo stato principale è un altro, così il pannello può
    segnalare il sensore non leggibile senza nascondere la scadenza.
    """
    due = _date_or_none(item.get("next_due_date"))
    days_left = (due - today).days if due else None
    breached = sensor_breached(item, sensor_value)
    sensor_warning = bool(item.get("sensor_entity_id")) and breached is None
    result: dict[str, Any] = {
        "status": "ok",
        "reason": None,
        "days_left": days_left,
        "sensor_breached": breached,
        "sensor_warning": sensor_warning,
        "snoozed": is_snoozed(item, today),
        "completed": bool(
            not due and not item.get("sensor_entity_id")
            and item.get("last_done_date")
        ),
    }
    if not item.get("enabled", True):
        result["status"] = "disabled"
        return result
    if item.get("paused"):
        result["status"] = "paused"
        return result
    if due and today >= due:
        result.update(status="due", reason="date")
        return result
    if breached:
        result.update(status="due", reason="sensor")
        return result
    if sensor_warning:
        result.update(status="check", reason="sensor")
        return result
    lead = int(item.get("lead_days") or 0)
    if due and lead and days_left is not None and 0 < days_left <= lead:
        result.update(status="upcoming", reason="date")
        return result
    return result


def alert_key(item: dict, status: dict[str, Any], today: date) -> str | None:
    """Chiave allarme da notificare ora, o None se niente da inviare.

    Notifica solo quando dovuto: all'ingresso nel preavviso (se
    configurato), alla scadenza, o al superamento soglia. Ogni
    chiave si invia una volta per ciclo: Fatto/Rimanda/pausa e il
    riarmo del sensore azzerano o sospendono le chiavi.
    """
    if status["status"] in ("disabled", "paused", "check", "ok"):
        return None
    if status.get("snoozed"):
        return None
    if status["status"] == "upcoming":
        return f"lead:{item.get('next_due_date')}"
    if status["status"] == "due" and status.get("reason") == "date":
        return f"due:{item.get('next_due_date')}"
    if status["status"] == "due" and status.get("reason") == "sensor":
        if not item.get("sensor_armed", True):
            return None
        return f"sensor:{item.get('last_done_date') or 'start'}"
    return None


def apply_done(item: dict, today: date, now_iso: str, user_id: str | None) -> dict:
    """Fatto: ultima esecuzione oggi, prossima da intervallo se c'è.

    Senza intervallo l'attività a data fissa si completa (niente
    prossima scadenza); con solo sensore resta attiva e la soglia si
    riarma quando il valore torna normale.
    """
    item = dict(item)
    item["last_done_date"] = today.isoformat()
    item["last_done_at"] = now_iso
    item["last_done_by"] = user_id
    interval = item.get("interval_days")
    item["next_due_date"] = (
        (today + timedelta(days=int(interval))).isoformat() if interval else None
    )
    item["snooze_until"] = None
    item["snoozed_by"] = None
    item["notified_keys"] = []
    item["next_retry_at"] = None
    if item.get("sensor_entity_id"):
        item["sensor_armed"] = False
    return item


def apply_snooze(
    item: dict, choice: str, today: date, user_id: str | None
) -> dict:
    """Rimanda di 1 giorno / 1 settimana / 1 mese da oggi."""
    if choice not in SNOOZE_DAYS:
        raise ReminderError("scelta rimanda non valida (1 giorno, 1 settimana o 1 mese)")
    item = dict(item)
    item["snooze_until"] = (today + timedelta(days=SNOOZE_DAYS[choice])).isoformat()
    item["snoozed_by"] = user_id
    # Alla fine del rimando l'allarme può ripartire una volta.
    item["notified_keys"] = []
    item["next_retry_at"] = None
    return item


def apply_pause(item: dict, now_iso: str, user_id: str | None) -> dict:
    item = dict(item)
    item["paused"] = True
    item["paused_by"] = user_id
    item["paused_at"] = now_iso
    item["next_retry_at"] = None
    return item


def apply_resume(item: dict) -> dict:
    item = dict(item)
    item["paused"] = False
    item["paused_by"] = None
    item["paused_at"] = None
    # Ripresa: se è già dovuta, l'allarme riparte una volta.
    item["notified_keys"] = []
    return item


def log_history(
    item: dict, event: str, now_iso: str, user_id: str | None = None, **extra: Any
) -> None:
    """Storico minimo per attività, ultimo in fondo, tetto 20 voci."""
    entry = {"at": now_iso, "event": event, "by": user_id}
    entry.update(extra)
    history = list(item.get("history") or [])
    history.append(entry)
    item["history"] = history[-MAX_MAINTENANCE_HISTORY:]


def sort_key(item: dict, status: dict[str, Any]) -> tuple:
    """Ordine pannello: scadute, da controllare, in arrivo, ok, pausa."""
    order = {"due": 0, "check": 1, "upcoming": 2, "ok": 3, "paused": 4, "disabled": 5}
    days_left = status.get("days_left")
    return (
        order.get(status.get("status"), 6),
        days_left if days_left is not None else 10**6,
        str(item.get("name") or "").lower(),
    )


def due_datetime(item: dict) -> datetime | None:
    due = _date_or_none(item.get("next_due_date"))
    if not due:
        return None
    hour, minute = str(item.get("notify_time") or "09:00").split(":")
    return datetime(due.year, due.month, due.day, int(hour), int(minute))
