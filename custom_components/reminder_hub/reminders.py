"""Logica pura Reminder Hub: validazione, ricorrenze, permessi.

Nessuna dipendenza da Home Assistant: testabile da sola. Nessun dato
personale di default: destinatari sempre da configurare.
"""

from __future__ import annotations

import calendar
import re
import unicodedata
import uuid
from datetime import date, datetime, time, timedelta
from typing import Any

RECURRENCES = (
    "once",
    "daily",
    "weekdays",
    "weekly",
    "monthly",
    "month_end",
    "interval",
)
VISIBILITIES = ("private", "all")
AUTO_DELETE = ("none", "after_send", "after_done")
LEGACY_VISIBILITIES = {"personal": "private", "family": "all", "selected": "private"}
ICONS = (
    "🔔", "💊", "☀️", "💧", "🐱", "🐶", "🗑️", "🧺", "🛒", "📅",
    "🏠", "🚗", "🌱", "💡", "📞", "✉️", "🎂", "🏋️", "📚", "🧹",
)
_SERVICE_RE = re.compile(r"^[a-z0-9_]+$")
MAX_REMINDERS = 200
MAX_TIMES = 8
MAX_HISTORY = 500
# Retry consegna notify: attesa crescente, poi tetto a 15 minuti.
NOTIFY_RETRY_DELAYS_SECONDS = (30, 60, 120, 300, 600, 900)
# Servizi notify di sistema/non personali: in Gestione stanno in
# "Altri servizi" (avanzate), non tra telefoni e gruppi.
SYSTEM_NOTIFY_SERVICES = frozenset({
    "notify",
    "persistent_notification",
    "send_message",
    "google_assistant_sdk_custom",
})


def notify_retry_delay_seconds(retry_count: int) -> int:
    """Attesa prima del prossimo tentativo (retry_count parte da 1)."""
    index = max(0, min(int(retry_count) - 1, len(NOTIFY_RETRY_DELAYS_SECONDS) - 1))
    return NOTIFY_RETRY_DELAYS_SECONDS[index]


class ReminderError(ValueError):
    """Payload promemoria non valido."""


def _clean_text(value: Any, field: str, limit: int, required: bool = False) -> str:
    text = str(value or "").strip()
    if required and not text:
        raise ReminderError(f"{field} richiesto")
    if len(text) > limit:
        raise ReminderError(f"{field} troppo lungo (max {limit})")
    return text


def _parse_time(value: Any) -> str:
    text = str(value or "").strip()
    parts = text.split(":")
    if len(parts) < 2:
        raise ReminderError("orario non valido (HH:MM)")
    try:
        hour, minute = int(parts[0]), int(parts[1])
    except ValueError as err:
        raise ReminderError("orario non valido (HH:MM)") from err
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        raise ReminderError("orario non valido (HH:MM)")
    return f"{hour:02d}:{minute:02d}"


def _parse_date(value: Any, field: str) -> str | None:
    if value in (None, ""):
        return None
    try:
        return date.fromisoformat(str(value)[:10]).isoformat()
    except ValueError as err:
        raise ReminderError(f"{field} non valida (YYYY-MM-DD)") from err


def _int_range(value: Any, field: str, low: int, high: int, default: int) -> int:
    if value in (None, ""):
        return default
    try:
        number = int(value)
    except (TypeError, ValueError) as err:
        raise ReminderError(f"{field} non valido") from err
    if not low <= number <= high:
        raise ReminderError(f"{field} fuori intervallo {low}-{high}")
    return number


def normalize_recipients(value: Any) -> list[str]:
    """Destinatari: nomi servizio notify senza dominio, es. ``mobile_app_telefono``."""
    if value is None:
        return []
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, (list, tuple)):
        raise ReminderError("destinatari non validi")
    out: list[str] = []
    for item in value:
        name = str(item or "").strip().lower()
        if name.startswith("notify."):
            name = name[len("notify."):]
        if not name:
            continue
        if not _SERVICE_RE.match(name):
            raise ReminderError(f"destinatario non valido: {item}")
        if name not in out:
            out.append(name)
    if len(out) > 20:
        raise ReminderError("troppi destinatari (max 20)")
    return out


_RECIPIENT_LABELS = {
    "famiglia": "Famiglia",
    "google_assistant_sdk_custom": "Google Assistant",
    "notify": "Notifica",
    "persistent_notification": "Notifica persistente",
    "send_message": "Invia messaggio",
}


def recipient_label(service: Any, known_name: Any = None) -> str:
    """Nome leggibile destinatario; il servizio tecnico resta secondario."""
    known = str(known_name or "").strip()
    if known:
        return known
    name = str(service or "").strip().lower().removeprefix("notify.")
    if name in _RECIPIENT_LABELS:
        return _RECIPIENT_LABELS[name]
    if name.startswith("mobile_app_"):
        suffix = name[len("mobile_app_"):]
        words = [w for w in suffix.split("_") if w]
        # Codice modello senza parole (es. 23090ra98g): resta distinguibile,
        # ma presentato come telefono finché il dispositivo non ha un nome.
        if len(words) == 1 and any(c.isdigit() for c in words[0]):
            return f"Telefono ({words[0].upper()})"
        return " ".join(w.capitalize() for w in words) or "Telefono"
    return " ".join(w.capitalize() for w in name.split("_") if w) or "Destinatario"


def recipient_kind(service: Any) -> str:
    """Tipo destinatario: phone (persona automatica), group, other."""
    name = str(service or "").strip().lower().removeprefix("notify.")
    if name.startswith("mobile_app_"):
        return "phone"
    if name in SYSTEM_NOTIFY_SERVICES:
        return "other"
    return "group"


def is_doorbell_companion(service: Any) -> bool:
    """Servizio mobile_app del citofono, non un telefono personale."""
    name = str(service or "").strip().lower().removeprefix("notify.")
    return "doorbell_companion" in name


def recipient_is_advanced(service: Any) -> bool:
    """Destinatario da mostrare solo nella sezione avanzata di Gestione."""
    return recipient_kind(service) == "other" or is_doorbell_companion(service)


def _slug(value: Any) -> str:
    text = unicodedata.normalize("NFKD", str(value or ""))
    text = "".join(char for char in text if not unicodedata.combining(char))
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")


def mobile_app_device_id(service: Any, devices: Any) -> str | None:
    """Dispositivo di un servizio mobile_app, senza usare il modello.

    Il suffisso del servizio deriva dal nome dispositivo, mentre il
    modello può essere identico su più telefoni di casa: usarlo come
    chiave assegna il servizio al primo dispositivo incontrato. Qui
    valgono solo nome scelto dall'utente e nome dispositivo, e solo
    se il risultato è univoco.
    """
    name = str(service or "").strip().lower().removeprefix("notify.")
    if not name.startswith("mobile_app_"):
        return None
    suffix = name[len("mobile_app_"):]
    matches: set[str] = set()
    for device in devices or []:
        if isinstance(device, dict):
            device_id = device.get("id")
            candidates = (device.get("name_by_user"), device.get("name"))
        else:
            device_id = getattr(device, "id", None)
            candidates = (
                getattr(device, "name_by_user", None),
                getattr(device, "name", None),
            )
        if device_id and any(_slug(candidate) == suffix for candidate in candidates):
            matches.add(str(device_id))
    return next(iter(matches)) if len(matches) == 1 else None


def person_user_id_for_phone(
    display_name: Any, service: Any, people: dict[str, dict[str, Any]] | None
) -> str | None:
    """Fallback persona da nome telefono, solo con token esatto e univoco."""
    name = str(service or "").strip().lower().removeprefix("notify.")
    suffix = name.removeprefix("mobile_app_")
    tokens = set(_slug(f"{display_name or ''} {suffix}").split("_"))
    matches: set[str] = set()
    for user_id, person in (people or {}).items():
        first = _slug(str(person.get("name") or "").split()[0]) if person.get("name") else ""
        if first and first in tokens:
            matches.add(str(user_id))
    return next(iter(matches)) if len(matches) == 1 else None


def known_notify_groups(
    entries: Any, existing_services: Any = None
) -> dict[str, list[str]]:
    """Gruppi notify già configurati, letti da schema noto e opzionale.

    Riconosce solo le chiavi esplicite ``notify_group_enabled``,
    ``notify_group_name`` e ``notify_group_services`` nelle opzioni di
    un config entry, qualunque integrazione le esponga. Nessuna
    dipendenza da una specifica integrazione: se lo schema non c'è,
    resta l'associazione manuale in Reminder Hub.

    Se il gruppo dichiarato è spento in quell'integrazione ma il
    servizio ``notify.<nome>`` esiste comunque (es. gruppo legacy
    definito in YAML), le opzioni restano la dichiarazione dei membri:
    senza questo, tornando al gruppo YAML i membri Famiglia
    sparirebbero dal catalogo pur essendo il gruppo attivo.
    """
    existing = {
        str(s or "").strip().lower().removeprefix("notify.")
        for s in (existing_services or [])
    }
    groups: dict[str, list[str]] = {}
    for entry in entries or []:
        options = entry.get("options") if isinstance(entry, dict) else getattr(entry, "options", None)
        if not isinstance(options, dict):
            continue
        name = str(options.get("notify_group_name") or "").strip().lower()
        name = name.removeprefix("notify.")
        if not options.get("notify_group_enabled") and name not in existing:
            continue
        if not _SERVICE_RE.match(name) or recipient_kind(name) != "group":
            continue
        raw_targets = options.get("notify_group_services")
        if isinstance(raw_targets, str):
            raw_targets = [raw_targets]
        if not isinstance(raw_targets, (list, tuple)):
            continue
        targets: list[str] = []
        for raw in raw_targets:
            target = str(raw or "").strip().lower().removeprefix("notify.")
            if (
                _SERVICE_RE.match(target)
                and target != name
                and target not in SYSTEM_NOTIFY_SERVICES
                and target not in targets
            ):
                targets.append(target)
        if targets:
            groups[name] = targets
    return groups


def normalize_recipient_users(value: Any) -> dict[str, list[str]]:
    """Associazioni gruppo/servizio -> user_id, salvate in Reminder Hub.

    I telefoni non si associano a mano: la persona si ricava dal
    dispositivo. Qui restano solo gruppi e servizi avanzati.
    """
    if not isinstance(value, dict):
        return {}
    out: dict[str, list[str]] = {}
    for raw_service, raw_users in value.items():
        service = str(raw_service or "").strip().lower().removeprefix("notify.")
        if not _SERVICE_RE.match(service) or recipient_kind(service) == "phone":
            continue
        users: list[str] = []
        if isinstance(raw_users, (list, tuple)):
            for raw_user in raw_users:
                user_id = str(raw_user or "").strip()
                if user_id and user_id not in users:
                    users.append(user_id)
        if users:
            out[service] = users[:50]
    return out


def normalize_recipient_visibility(value: Any) -> dict[str, bool]:
    """Visibilità in creazione per destinatario (override salvati).

    Un eventuale override Doorbell Companion salvato da versioni
    precedenti viene scartato: non deve riattivarlo né in creazione
    né nella lista principale di Gestione.
    """
    if not isinstance(value, dict):
        return {}
    out: dict[str, bool] = {}
    for raw_service, visible in value.items():
        service = str(raw_service or "").strip().lower().removeprefix("notify.")
        if (
            _SERVICE_RE.match(service)
            and isinstance(visible, bool)
            and not is_doorbell_companion(service)
        ):
            out[service] = visible
    return out


def recipient_visible_in_creation(service: Any, overrides: Any = None) -> bool:
    """Default: telefoni/gruppi visibili, servizi tecnici nascosti.

    Doorbell Companion registra un servizio mobile_app, ma non è un
    telefono destinatario dei promemoria: resta sempre nascosto in
    creazione, anche se uno store precedente lo aveva salvato visibile.
    In Gestione compare solo nella sezione avanzata esplicita.
    """
    name = str(service or "").strip().lower().removeprefix("notify.")
    if is_doorbell_companion(name):
        return False
    stored = normalize_recipient_visibility(overrides)
    if name in stored:
        return stored[name]
    return recipient_kind(name) != "other"


def effective_recipient_user_ids(
    reminder: dict, catalog: dict[str, dict] | None
) -> list[str]:
    """Utenti destinatari effettivi dai servizi scelti nel promemoria."""
    out: list[str] = []
    for service in reminder.get("recipients") or []:
        entry = (catalog or {}).get(service) or {}
        for user_id in entry.get("user_ids") or []:
            user_id = str(user_id)
            if user_id and user_id not in out:
                out.append(user_id)
    return out


def is_recipient(
    reminder: dict, user_id: str | None, catalog: dict[str, dict] | None = None
) -> bool:
    return bool(user_id) and user_id in effective_recipient_user_ids(reminder, catalog)


def reminder_times(reminder: dict) -> list[str]:
    """Orari promemoria, con fallback legacy sul singolo ``time``."""
    raw = reminder.get("times")
    values = raw if isinstance(raw, (list, tuple)) and raw else [reminder.get("time") or "09:00"]
    out: list[str] = []
    for value in values:
        try:
            parsed = _parse_time(value)
        except ReminderError:
            continue
        if parsed not in out:
            out.append(parsed)
    return sorted(out) or ["09:00"]


def _normalize_times(payload: dict, base: dict) -> list[str]:
    if payload.get("times") is not None:
        raw = payload.get("times")
        if isinstance(raw, str):
            raw = [raw]
        if not isinstance(raw, (list, tuple)) or not raw:
            raise ReminderError("scegli almeno un orario")
        if len(raw) > MAX_TIMES:
            raise ReminderError(f"massimo {MAX_TIMES} orari per promemoria")
        times = sorted({_parse_time(value) for value in raw})
        return times
    if payload.get("time"):
        return [_parse_time(payload.get("time"))]
    return reminder_times(base)


def normalize_reminder(
    payload: Any,
    *,
    user_id: str | None,
    existing: dict[str, Any] | None = None,
    now_iso: str = "",
) -> dict[str, Any]:
    """Valida e normalizza un promemoria. ``existing`` per le modifiche."""
    if not isinstance(payload, dict):
        raise ReminderError("payload non valido")
    base = existing or {}
    recurrence = str(payload.get("recurrence") or base.get("recurrence") or "daily")
    if recurrence not in RECURRENCES:
        raise ReminderError(f"ricorrenza non valida: {recurrence}")
    visibility = str(payload.get("visibility") or base.get("visibility") or "all")
    visibility = LEGACY_VISIBILITIES.get(visibility, visibility)
    if visibility not in VISIBILITIES:
        raise ReminderError(f"visibilità non valida: {visibility}")
    icon = _clean_text(payload.get("icon") or base.get("icon") or "🔔", "icona", 8)
    days_raw = payload.get("days", base.get("days", []))
    days: list[int] = []
    if isinstance(days_raw, (list, tuple)):
        for day in days_raw:
            try:
                number = int(day)
            except (TypeError, ValueError):
                continue
            if 0 <= number <= 6 and number not in days:
                days.append(number)
    days.sort()
    if recurrence in ("weekdays", "weekly") and not days:
        raise ReminderError("scegli almeno un giorno della settimana")
    if recurrence == "weekly":
        days = days[:1]
    auto_delete = str(payload.get("auto_delete") or base.get("auto_delete") or "none")
    if auto_delete not in AUTO_DELETE:
        raise ReminderError(f"auto-eliminazione non valida: {auto_delete}")
    if auto_delete != "none" and recurrence != "once":
        raise ReminderError("auto-eliminazione solo per promemoria una tantum")
    once_date = _parse_date(payload.get("once_date", base.get("once_date")), "data")
    if recurrence == "once" and not once_date:
        raise ReminderError("data richiesta per promemoria una tantum")
    start_date = _parse_date(payload.get("start_date", base.get("start_date")), "inizio")
    end_date = _parse_date(payload.get("end_date", base.get("end_date")), "scadenza")
    if start_date and end_date and end_date < start_date:
        raise ReminderError("scadenza precedente all'inizio")
    times = _normalize_times(payload, base)
    record = {
        "reminder_id": base.get("reminder_id") or uuid.uuid4().hex,
        "title": _clean_text(payload.get("title", base.get("title")), "nome", 80, True),
        "message": _clean_text(payload.get("message", base.get("message")), "messaggio", 300),
        "icon": icon,
        "enabled": bool(payload.get("enabled", base.get("enabled", True))),
        "time": times[0],  # compatibilità: primo orario
        "times": times,
        "recurrence": recurrence,
        "days": days,
        "once_date": once_date,
        "auto_delete": auto_delete,
        "month_day": _int_range(payload.get("month_day", base.get("month_day")), "giorno del mese", 1, 31, 1),
        "last_days": _int_range(payload.get("last_days", base.get("last_days")), "ultimi giorni", 1, 7, 3),
        "interval_days": _int_range(payload.get("interval_days", base.get("interval_days")), "intervallo giorni", 1, 365, 2),
        "start_date": start_date,
        "end_date": end_date,
        "recipients": normalize_recipients(payload.get("recipients", base.get("recipients", []))),
        "visibility": visibility,
        "require_confirmation": bool(payload.get("require_confirmation", base.get("require_confirmation", True))),
        # Multi-orario: confermando un orario, gli altri dello stesso
        # giorno non arrivano. Default spenta: scelta in creazione.
        "confirm_skips_rest_of_day": bool(payload.get("confirm_skips_rest_of_day", base.get("confirm_skips_rest_of_day", False))),
        "allow_snooze": bool(payload.get("allow_snooze", base.get("allow_snooze", True))),
        # Pausa: stato del destinatario, mai dal payload editor/import.
        # L'editor la conserva; la cambiano solo pausa/ripresa.
        "paused_until": _parse_date(base.get("paused_until"), "pausa fino al"),
        "paused_by": base.get("paused_by"),
        "paused_at": base.get("paused_at"),
        "pause_resumed_at": base.get("pause_resumed_at"),
        "insist_enabled": bool(payload.get("insist_enabled", base.get("insist_enabled", False))),
        "insist_every_minutes": _int_range(payload.get("insist_every_minutes", base.get("insist_every_minutes")), "insistenza minuti", 5, 1440, 30),
        "insist_max": _int_range(payload.get("insist_max", base.get("insist_max")), "insistenza max", 1, 10, 3),
        "owner_id": base.get("owner_id") or user_id,
        "import_key": _clean_text(
            payload.get("import_key", base.get("import_key")), "chiave importazione", 200
        ) or None,
        "created_at": base.get("created_at") or now_iso,
        "updated_at": now_iso,
        "updated_by": user_id,
    }
    return record


# ---------------------------------------------------------------- permessi

def _visibility(reminder: dict) -> str:
    value = str(reminder.get("visibility") or "all")
    return LEGACY_VISIBILITIES.get(value, value)


def can_manage_view(reminder: dict, user_id: str | None) -> bool:
    """Gestione: privato solo proprietario; tutti ogni autenticato."""
    if not user_id:
        return False
    if reminder.get("owner_id") == user_id:
        return True
    return _visibility(reminder) == "all"


def can_view(reminder: dict, user_id: str | None) -> bool:
    """Compatibilità: vista Gestione (non la vista personale)."""
    return can_manage_view(reminder, user_id)


def can_confirm(
    reminder: dict, user_id: str | None, catalog: dict[str, dict] | None = None
) -> bool:
    """Fatto/Rimanda/Salta: solo destinatario effettivo.

    Proprietario, admin e visibilità Tutti non danno bypass.
    """
    return is_recipient(reminder, user_id, catalog)


def can_edit(reminder: dict, user_id: str | None, is_admin: bool) -> bool:
    # Modifica: proprietario; admin solo su "tutti", mai su privato altrui.
    if user_id and reminder.get("owner_id") == user_id:
        return True
    return is_admin and _visibility(reminder) != "private"


def can_delete(reminder: dict, user_id: str | None, is_admin: bool) -> bool:
    return can_edit(reminder, user_id, is_admin)


# ---------------------------------------------------------------- ricorrenze

def _at(day: date, hhmm: str) -> time:
    hour, minute = hhmm.split(":")
    return time(int(hour), int(minute))


def _matches(reminder: dict, day: date) -> bool:
    recurrence = reminder["recurrence"]
    if recurrence == "once":
        return reminder.get("once_date") == day.isoformat()
    if recurrence == "daily":
        return True
    if recurrence in ("weekdays", "weekly"):
        return day.weekday() in reminder.get("days", [])
    if recurrence == "monthly":
        last = calendar.monthrange(day.year, day.month)[1]
        return day.day == min(int(reminder.get("month_day", 1)), last)
    if recurrence == "month_end":
        last = calendar.monthrange(day.year, day.month)[1]
        return day.day > last - int(reminder.get("last_days", 3))
    if recurrence == "interval":
        start_raw = reminder.get("start_date")
        if not start_raw:
            return True
        start = date.fromisoformat(start_raw)
        if day < start:
            return False
        return (day - start).days % int(reminder.get("interval_days", 2)) == 0
    return False


def _within(reminder: dict, day: date) -> bool:
    if reminder.get("start_date") and day.isoformat() < reminder["start_date"]:
        return False
    if reminder.get("end_date") and day.isoformat() > reminder["end_date"]:
        return False
    return True


def occurrences_between(
    reminder: dict, start: datetime, end: datetime
) -> list[datetime]:
    """Occorrenze programmate in (start, end], fuso di start/end."""
    if not reminder.get("enabled", True):
        return []
    out: list[datetime] = []
    day = start.date() - timedelta(days=1)
    last_day = end.date() + timedelta(days=1)
    while day <= last_day:
        if _within(reminder, day) and _matches(reminder, day):
            for hhmm in reminder_times(reminder):
                when = datetime.combine(day, _at(day, hhmm), tzinfo=start.tzinfo)
                if start < when <= end:
                    out.append(when)
        day += timedelta(days=1)
    return sorted(out)


def next_occurrence(reminder: dict, after: datetime) -> datetime | None:
    """Prossima occorrenza strettamente dopo ``after`` (max ~400 giorni)."""
    if not reminder.get("enabled", True):
        return None
    found = occurrences_between(reminder, after, after + timedelta(days=400))
    return found[0] if found else None


def group_key(reminder: dict, when: datetime) -> str:
    """Chiave gruppo: per month_end un solo 'fatto' copre tutto il mese."""
    if reminder.get("recurrence") == "month_end":
        # Un solo orario: chiave legacy invariata. Più orari: conferma
        # separata per fascia oraria, sempre un Fatto per mese e orario.
        if len(reminder_times(reminder)) > 1:
            return f"{reminder['reminder_id']}|{when:%Y-%m}|{when:%H:%M}"
        return f"{reminder['reminder_id']}|{when:%Y-%m}"
    return f"{reminder['reminder_id']}|{when.isoformat()}"


def occurrence_id(reminder: dict, when: datetime) -> str:
    return uuid.uuid5(uuid.NAMESPACE_URL, group_key(reminder, when)).hex




# ------------------------------------------------- pausa / salta / rimanda

SNOOZE_CHOICES = ("10m", "1h", "tomorrow")
OPEN_STATUSES = ("pending", "snoozed")


def snooze_until_for(choice: str, scheduled_at: datetime, now: datetime) -> datetime:
    """Istante di ripresa per Rimanda 10 minuti / 1 ora / domani.

    Domani = giorno dopo (rispetto a oggi o all'occorrenza, il più
    tardo) alla stessa ora dell'occorrenza.
    """
    if choice == "10m":
        return now + timedelta(minutes=10)
    if choice == "1h":
        return now + timedelta(hours=1)
    if choice == "tomorrow":
        day = max(now.date(), scheduled_at.date()) + timedelta(days=1)
        return datetime.combine(day, scheduled_at.timetz())
    raise ReminderError("scelta rimanda non valida (10 minuti, 1 ora o domani)")


def parse_pause_until(value: Any, today: date) -> date:
    """Data di fine pausa inclusa: da oggi, massimo un anno."""
    parsed = _parse_date(value, "pausa fino al")
    if not parsed:
        raise ReminderError("data di fine pausa richiesta")
    until = date.fromisoformat(parsed)
    if until < today:
        raise ReminderError("la pausa deve finire oggi o dopo")
    if until > today + timedelta(days=366):
        raise ReminderError("pausa troppo lunga (massimo un anno)")
    return until


def pause_until_date(reminder: dict) -> date | None:
    raw = reminder.get("paused_until")
    try:
        return date.fromisoformat(str(raw)[:10]) if raw else None
    except ValueError:
        return None


def is_paused(reminder: dict, today: date) -> bool:
    """Pausa attiva: data inclusa non passata e non ripresa a mano."""
    until = pause_until_date(reminder)
    return bool(
        until and today <= until and not reminder.get("pause_resumed_at")
    )


def pause_suppresses(reminder: dict, when: datetime) -> bool:
    """Occorrenza da non notificare perché cade nella pausa.

    Vale anche dopo la ripresa automatica (catch-up al riavvio: le
    occorrenze del periodo in pausa non vengono recuperate) e, dopo
    una ripresa manuale, solo per gli istanti precedenti alla ripresa:
    quelle successive tornano regolari.
    """
    until = pause_until_date(reminder)
    if not until or when.date() > until:
        return False
    resumed_raw = reminder.get("pause_resumed_at")
    if resumed_raw:
        try:
            resumed = datetime.fromisoformat(str(resumed_raw))
        except ValueError:
            resumed = None
        if resumed is not None:
            if resumed.tzinfo is None and when.tzinfo is not None:
                resumed = resumed.replace(tzinfo=when.tzinfo)
            return when < resumed
    return True


def _record_for(records: dict, reminder: dict, when: datetime) -> dict | None:
    return (records or {}).get(occurrence_id(reminder, when))


def confirm_skips_suppresses(
    reminder: dict, when: datetime, records: dict | None = None
) -> bool:
    """Occorrenza soppressa da un Fatto dello stesso giorno.

    Solo con ``confirm_skips_rest_of_day``: se un altro orario dello
    stesso promemoria è già stato confermato in quella data, questo
    non deve arrivare né risultare prossimo.
    """
    if not reminder.get("confirm_skips_rest_of_day"):
        return False
    for record in (records or {}).values():
        if record.get("reminder_id") != reminder.get("reminder_id"):
            continue
        if record.get("status") != "done":
            continue
        try:
            done_when = datetime.fromisoformat(str(record.get("scheduled_at")))
        except (TypeError, ValueError):
            continue
        if done_when.date() == when.date() and done_when != when:
            return True
    return False


def effective_next_occurrence(
    reminder: dict,
    after: datetime,
    records: dict | None = None,
) -> datetime | None:
    """Prossima occorrenza reale: salta pausa, saltate e già risolte."""
    if not reminder.get("enabled", True):
        return None
    horizon = after + timedelta(days=400)
    for when in occurrences_between(reminder, after, horizon):
        if pause_suppresses(reminder, when):
            continue
        if confirm_skips_suppresses(reminder, when, records):
            continue
        record = _record_for(records or {}, reminder, when)
        if record and record.get("status") not in OPEN_STATUSES:
            continue
        return when
    return None


def future_skipped_occurrence(
    reminder: dict, now: datetime, records: dict | None = None
) -> dict | None:
    """Occorrenza futura già saltata (annullabile finché è futura)."""
    candidates = []
    for record in (records or {}).values():
        if record.get("reminder_id") != reminder.get("reminder_id"):
            continue
        if record.get("status") != "skipped":
            continue
        try:
            when = datetime.fromisoformat(str(record.get("scheduled_at")))
        except (TypeError, ValueError):
            continue
        if when.tzinfo is None and now.tzinfo is not None:
            when = when.replace(tzinfo=now.tzinfo)
        if when > now:
            candidates.append((when, record))
    if not candidates:
        return None
    candidates.sort(key=lambda item: item[0])
    return candidates[0][1]


def first_unresolved_occurrence(
    reminder: dict, now: datetime, records: dict | None = None
) -> dict | None:
    """Prima occorrenza non risolta, bersaglio di «Salta prossima».

    Quella da fare se c'è, altrimenti la prossima futura non già
    saltata/fatta. ``None`` per una tantum, in pausa, o se esiste già
    un salto futuro annullabile (niente salti impilati).
    """
    if reminder.get("recurrence") == "once":
        return None
    if is_paused(reminder, now.date()):
        return None
    records = records or {}
    open_records = []
    for record in records.values():
        if record.get("reminder_id") != reminder.get("reminder_id"):
            continue
        if record.get("status") in OPEN_STATUSES:
            open_records.append(record)
    if open_records:
        open_records.sort(key=lambda r: str(r.get("scheduled_at") or ""))
        record = open_records[0]
        try:
            when = datetime.fromisoformat(str(record.get("scheduled_at")))
        except (TypeError, ValueError):
            return None
        return {
            "occurrence_id": record.get("occurrence_id"),
            "scheduled_at": when,
            "is_open": True,
        }
    if future_skipped_occurrence(reminder, now, records):
        return None
    when = effective_next_occurrence(reminder, now, records)
    if when is None:
        return None
    return {
        "occurrence_id": occurrence_id(reminder, when),
        "scheduled_at": when,
        "is_open": False,
    }


def following_occurrence(
    reminder: dict, target: datetime, records: dict | None = None
) -> datetime | None:
    """Occorrenza successiva a quella saltata (resta regolare)."""
    return effective_next_occurrence(reminder, target, records)
