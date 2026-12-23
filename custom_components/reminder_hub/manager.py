"""Manager Reminder Hub: store, scheduler, notifiche, Fatto/Rimanda/Salta/Pausa.

Regole:
- nessun destinatario di default: senza destinatari il promemoria resta
  in Gestione ma non invia notifiche e non compare nelle viste personali;
- Oggi/Prossimi/Fatti e Fatto/Rimanda/Salta/Pausa sono solo del destinatario
  effettivo: telefoni associati automaticamente alla persona, gruppi e
  servizi avanzati associati alle persone in Reminder Hub (Gestione);
  proprietario/admin/Tutti non danno bypass alla conferma;
- catch-up dopo spegnimento HA: solo occorrenze delle ultime
  ``catch_up_hours`` (default 12), le più vecchie finiscono in storico
  come "missed" senza tempesta di notifiche;
- month_end: un "Fatto" copre tutto il mese (group_key);
- insistenza solo se conferma richiesta e non confermato;
- catch-up iniziale solo ad avvio HA completo; se un servizio notify
  non è ancora registrato o l'invio fallisce, retry con backoff solo
  verso i destinatari non consegnati, senza segnare l'occorrenza come
  notificata/fatta finché la consegna non è completa.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import timedelta
from typing import Any, Callable

from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.start import async_at_started
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import (
    ACTION_DONE_PREFIX,
    ACTION_MAINT_DONE_PREFIX,
    ACTION_MAINT_SNOOZE_PREFIX,
    ACTION_SNOOZE_10_PREFIX,
    ACTION_SNOOZE_60_PREFIX,
    ACTION_SNOOZE_PREFIX,
    DOMAIN,
    STORAGE_KEY,
    STORAGE_VERSION,
)
from .maintenance import (
    MAX_MAINTENANCE,
    alert_key,
    apply_done,
    apply_pause,
    apply_resume,
    apply_snooze,
    log_history,
    maintenance_can_act,
    maintenance_can_delete,
    maintenance_can_edit,
    maintenance_can_manage_view,
    maintenance_status,
    migrate_maintenance_store,
    normalize_maintenance,
    parse_sensor_value,
    sort_key as maintenance_sort_key,
)
from .reminders import (
    MAX_HISTORY,
    MAX_REMINDERS,
    ReminderError,
    can_confirm,
    can_delete,
    can_edit,
    can_manage_view,
    group_key,
    is_doorbell_companion,
    known_notify_groups,
    next_occurrence,
    effective_recipient_user_ids,
    is_recipient,
    mobile_app_device_id,
    normalize_recipient_users,
    normalize_recipient_visibility,
    recipient_is_advanced,
    recipient_visible_in_creation,
    normalize_reminder,
    person_user_id_for_phone,
    recipient_kind,
    recipient_label,
    reminder_times,
    notify_retry_delay_seconds,
    occurrence_id,
    occurrences_between,
    effective_next_occurrence,
    first_unresolved_occurrence,
    following_occurrence,
    future_skipped_occurrence,
    confirm_skips_suppresses,
    is_paused,
    parse_pause_until,
    pause_suppresses,
    snooze_until_for,
)

_LOGGER = logging.getLogger(__name__)
TICK = timedelta(seconds=30)
OPEN_STATUSES = ("pending", "snoozed")


def _now_iso() -> str:
    return dt_util.now().isoformat(timespec="seconds")


class ReminderHubManager:
    def __init__(self, hass: HomeAssistant, options: dict[str, Any]) -> None:
        self.hass = hass
        self.options = options or {}
        self._store: Store[dict[str, Any]] = Store(hass, STORAGE_VERSION, STORAGE_KEY)
        self._data: dict[str, Any] | None = None
        self._lock = asyncio.Lock()
        self._listeners: list[Callable[[], None]] = []
        self._unsub_tick = None
        self._unsub_action = None
        self._unsub_started = None
        self._last_tick = None
        self._started = False
        self._process_lock = asyncio.Lock()
        self._sending: set[str] = set()

    # ------------------------------------------------------------ ciclo vita
    async def async_start(self) -> None:
        await self._loaded()
        self._last_tick = dt_util.now() - timedelta(
            hours=float(self.options.get("catch_up_hours", 12))
        )
        self._unsub_tick = async_track_time_interval(self.hass, self._tick, TICK)
        self._unsub_action = self.hass.bus.async_listen(
            "mobile_app_notification_action", self._on_action
        )
        # Non processare il catch-up durante lo startup: integrazioni
        # notify (mobile_app, gruppi notify di altre integrazioni)
        # possono non aver ancora registrato i loro servizi. I tick
        # restano gated da _started; _last_tick conserva la finestra.
        self._unsub_started = async_at_started(self.hass, self._on_started)

    @callback
    def _on_started(self, _hass: HomeAssistant) -> None:
        self._started = True
        self._unsub_started = None
        self.hass.async_create_task(self._process_due())

    async def async_stop(self) -> None:
        if self._unsub_tick:
            self._unsub_tick()
            self._unsub_tick = None
        if self._unsub_action:
            self._unsub_action()
            self._unsub_action = None
        if self._unsub_started:
            self._unsub_started()
            self._unsub_started = None
        self._started = False

    def add_listener(self, cb: Callable[[], None]) -> Callable[[], None]:
        self._listeners.append(cb)

        def _remove() -> None:
            if cb in self._listeners:
                self._listeners.remove(cb)

        return _remove

    def _notify_listeners(self) -> None:
        for cb in list(self._listeners):
            try:
                cb()
            except Exception:  # noqa: BLE001
                _LOGGER.exception("Listener Reminder Hub fallito")

    # ------------------------------------------------------------ store
    async def _loaded(self) -> dict[str, Any]:
        if self._data is not None and "maintenance" not in self._data:
            self._data["maintenance"] = migrate_maintenance_store(None)
        if self._data is None:
            raw = await self._store.async_load()
            data = raw if isinstance(raw, dict) else {}
            self._data = {
                "reminders": data.get("reminders") if isinstance(data.get("reminders"), dict) else {},
                "occurrences": data.get("occurrences") if isinstance(data.get("occurrences"), dict) else {},
                "history": data.get("history") if isinstance(data.get("history"), list) else [],
                "recipient_users": normalize_recipient_users(data.get("recipient_users")),
                "recipient_visibility": normalize_recipient_visibility(
                    data.get("recipient_visibility")
                ),
                # Sezione versionata separata: store vecchi senza
                # manutenzioni migrano vuoti, il resto non si tocca.
                "maintenance": migrate_maintenance_store(data.get("maintenance")),
            }
        return self._data

    async def _save(self) -> None:
        assert self._data is not None
        self._data["history"] = self._data["history"][-MAX_HISTORY:]
        await self._store.async_save(self._data)

    def _log(self, data: dict, event: str, reminder: dict, occ: dict | None, user_id=None, **extra) -> None:
        entry = {
            "at": _now_iso(),
            "event": event,
            "reminder_id": reminder.get("reminder_id"),
            "title": reminder.get("title"),
            "occurrence_id": (occ or {}).get("occurrence_id"),
            "scheduled_at": (occ or {}).get("scheduled_at"),
            "by": user_id,
        }
        entry.update(extra)
        data["history"].append(entry)

    # ------------------------------------------------------------ CRUD
    async def _people(self) -> dict[str, dict[str, Any]]:
        """Utenti autenticabili con nome persona quando disponibile."""
        people: dict[str, dict[str, Any]] = {}
        try:
            users = await self.hass.auth.async_get_users()
        except Exception:  # noqa: BLE001
            users = []
        for user in users or []:
            if getattr(user, "system_generated", False):
                continue
            if not getattr(user, "is_active", True):
                continue
            people[user.id] = {
                "id": user.id,
                "name": (getattr(user, "name", None) or "Utente").strip(),
                "is_admin": bool(getattr(user, "is_admin", False)),
            }
        # Nome e tracker dalla persona collegata all'utente.
        try:
            states = self.hass.states.async_all("person")
        except Exception:  # noqa: BLE001
            states = []
        for state in states or []:
            attrs = state.attributes or {}
            user_id = attrs.get("user_id")
            if not user_id:
                continue
            person = people.setdefault(user_id, {
                "id": user_id, "name": "Utente", "is_admin": False,
            })
            friendly = str(attrs.get("friendly_name") or "").strip()
            if friendly:
                person["name"] = friendly
            person["person_entity"] = state.entity_id
            person["device_trackers"] = list(attrs.get("device_trackers") or [])
        return people

    def _device_maps(self):
        """Mappe dispositivo per riconoscere telefono -> persona.

        Il modello non è una chiave: telefoni diversi possono avere lo
        stesso modello e il servizio mobile_app di uno finirebbe
        assegnato all'altro. Il matching per nome univoco sta in
        ``mobile_app_device_id``.
        """
        devices: dict[str, Any] = {}
        entity_device: dict[str, str] = {}
        try:
            from homeassistant.helpers import device_registry as dr
            from homeassistant.helpers import entity_registry as er

            for device in dr.async_get(self.hass).devices.values():
                devices[device.id] = device
            for entry in er.async_get(self.hass).entities.values():
                if entry.device_id:
                    entity_device[entry.entity_id] = entry.device_id
        except Exception:  # noqa: BLE001 - riconoscimento best effort
            _LOGGER.debug("Registri dispositivi non disponibili", exc_info=True)
        return devices, entity_device

    def _configured_notify_groups(self) -> dict[str, list[str]]:
        """Gruppi notify già configurati in HA, se schema noto presente.

        Lettura in-process delle sole chiavi ``notify_group_*`` delle
        opzioni config entry: nessuna dipendenza da una specifica
        integrazione e nessuna scrittura. Se nessuno espone quello
        schema, il catalogo usa l'associazione manuale.
        """
        keys = (
            "notify_group_enabled",
            "notify_group_name",
            "notify_group_services",
        )
        try:
            entries = self.hass.config_entries.async_entries()
        except Exception:  # noqa: BLE001 - lettore opzionale
            return {}
        minimal = []
        for entry in entries or []:
            options = getattr(entry, "options", None)
            if isinstance(options, dict) and any(key in options for key in keys):
                minimal.append({"options": {key: options.get(key) for key in keys}})
        # Gruppo spento nell'integrazione che lo dichiara ma presente
        # come servizio (es. gruppo YAML): membri comunque leggibili.
        existing = self.hass.services.async_services().get("notify", {})
        return known_notify_groups(minimal, existing)

    async def _recipient_catalog(
        self, data: dict[str, Any]
    ) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
        """Catalogo destinatari con persone effettive.

        Telefono: persona automatica da dispositivo/tracker, nessuna
        associazione manuale. Gruppo già configurato in HA con schema
        noto: membri letti dai servizi destinatari. Altrimenti persone
        associate in Reminder Hub (``recipient_users`` nello store).
        """
        people = await self._people()
        devices, entity_device = self._device_maps()
        # device_id -> user_id dai tracker della persona.
        device_user: dict[str, str] = {}
        for user_id, person in people.items():
            for tracker in person.get("device_trackers") or []:
                device_id = entity_device.get(tracker)
                if device_id:
                    device_user.setdefault(device_id, user_id)
        stored = normalize_recipient_users(data.get("recipient_users"))
        configured_groups = self._configured_notify_groups()
        visibility = normalize_recipient_visibility(data.get("recipient_visibility"))
        services = self.hass.services.async_services().get("notify", {})
        # Servizi salvati nei promemoria/associazioni ma temporaneamente
        # assenti restano nel catalogo, così permessi e UI non li perdono.
        service_names = set(services.keys()) | set(stored.keys()) | set(configured_groups)
        for targets in configured_groups.values():
            service_names.update(targets)
        for reminder in data["reminders"].values():
            service_names.update(reminder.get("recipients") or [])
        for item in (data.get("maintenance") or {}).get("items", {}).values():
            service_names.update(item.get("recipients") or [])
        catalog: list[dict[str, Any]] = []
        for service in sorted(service_names):
            kind = recipient_kind(service)
            device_id = None
            display = None
            user_ids: list[str] = []
            if kind == "phone":
                device_id = mobile_app_device_id(service, devices.values())
                device = devices.get(device_id) if device_id else None
                if device is not None:
                    display = (device.name_by_user or device.name or "").strip() or None
                    user_id = device_user.get(device.id)
                    if user_id:
                        user_ids = [user_id]
                if not user_ids:
                    # Fallback: primo nome persona come token esatto e
                    # univoco in nome telefono/servizio.
                    user_id = person_user_id_for_phone(display, service, people)
                    if user_id:
                        user_ids = [user_id]
            elif service not in configured_groups:
                user_ids = [u for u in stored.get(service, []) if u in people]
            catalog.append({
                "id": service,
                "name": recipient_label(service, display),
                "service": f"notify.{service}",
                "kind": kind,
                "automatic": kind == "phone" or service in configured_groups,
                "member_source": (
                    "configured" if service in configured_groups
                    else "automatic" if kind == "phone"
                    else "manual"
                ),
                "visible_in_creation": recipient_visible_in_creation(service, visibility),
                "advanced": recipient_is_advanced(service),
                "available": service in services,
                "device_id": device_id,
                "user_ids": user_ids,
                "people": [
                    {"id": u, "name": people[u]["name"]}
                    for u in user_ids if u in people
                ],
            })
        catalog_by_id = {item["id"]: item for item in catalog}

        def resolve(service: str, visiting: frozenset[str]) -> list[str]:
            if service in visiting:
                return []
            targets = configured_groups.get(service)
            if targets is None:
                return list(catalog_by_id.get(service, {}).get("user_ids") or [])
            resolved: list[str] = []
            for target in targets:
                for user_id in resolve(target, visiting | {service}):
                    if user_id in people and user_id not in resolved:
                        resolved.append(user_id)
            return resolved

        for service in configured_groups:
            entry = catalog_by_id.get(service)
            if entry is None:
                continue
            entry["user_ids"] = resolve(service, frozenset())
            entry["people"] = [
                {"id": u, "name": people[u]["name"]}
                for u in entry["user_ids"] if u in people
            ]
        catalog.sort(key=lambda item: (
            bool(item.get("advanced")),
            {"phone": 0, "group": 1, "other": 2}.get(item["kind"], 3),
            item["name"].lower(), item["id"],
        ))
        return catalog, catalog_by_id, people

    async def async_list(self, user_id: str | None, is_admin: bool) -> dict[str, Any]:
        async with self._lock:
            data = await self._loaded()
            catalog, catalog_by_id, people = await self._recipient_catalog(data)
            now = dt_util.now()
            reminders = []
            for reminder in data["reminders"].values():
                manage = can_manage_view(reminder, user_id)
                recipient = is_recipient(reminder, user_id, catalog_by_id)
                if not manage and not recipient:
                    continue
                item = dict(reminder)
                records = data["occurrences"]
                nxt = effective_next_occurrence(reminder, now, records)
                item["next_at"] = nxt.isoformat() if nxt else None
                paused = is_paused(reminder, now.date())
                item["is_paused"] = paused
                # Ripresa: prima occorrenza reale dopo la pausa
                # (next_at la salta già); in pausa è quella mostrata.
                item["resume_at"] = item["next_at"] if paused else None
                paused_by = reminder.get("paused_by")
                item["paused_by_name"] = (
                    people[paused_by]["name"] if paused_by in people else None
                )
                skipped = future_skipped_occurrence(reminder, now, records)
                if skipped:
                    skipped_by = skipped.get("resolved_by")
                    item["skipped_next"] = {
                        "scheduled_at": skipped.get("scheduled_at"),
                        "by_name": (
                            people[skipped_by]["name"]
                            if skipped_by in people else None
                        ),
                        # Id azione solo al destinatario: in Gestione
                        # pausa/salto sono sola lettura.
                        "occurrence_id": (
                            skipped.get("occurrence_id") if recipient else None
                        ),
                    }
                else:
                    item["skipped_next"] = None
                target = (
                    first_unresolved_occurrence(reminder, now, records)
                    if recipient else None
                )
                if target:
                    following = following_occurrence(
                        reminder, target["scheduled_at"], records
                    )
                    item["skip_target"] = {
                        "occurrence_id": target["occurrence_id"],
                        "scheduled_at": target["scheduled_at"].isoformat(),
                        "is_open": target["is_open"],
                        "following_at": (
                            following.isoformat() if following else None
                        ),
                    }
                else:
                    item["skip_target"] = None
                item["can_manage"] = manage
                item["is_recipient"] = recipient
                item["recipient_user_ids"] = effective_recipient_user_ids(
                    reminder, catalog_by_id
                )
                item["recipient_people"] = [
                    {"id": u, "name": people[u]["name"]}
                    for u in item["recipient_user_ids"] if u in people
                ]
                item["can_edit"] = manage and can_edit(reminder, user_id, is_admin)
                item["can_confirm"] = recipient
                item["can_delete"] = manage and can_delete(reminder, user_id, is_admin)
                reminders.append(item)
            # Occorrenze e storico: solo viste personali del destinatario.
            personal_ids = {r["reminder_id"] for r in reminders if r["is_recipient"]}
            occurrences = []
            for occ in data["occurrences"].values():
                if occ.get("reminder_id") not in personal_ids:
                    continue
                enriched = dict(occ)
                resolved_by = occ.get("resolved_by")
                enriched["resolved_by_name"] = (
                    people[resolved_by]["name"] if resolved_by in people else None
                )
                occurrences.append(enriched)
            occurrences.sort(key=lambda o: o.get("scheduled_at") or "")
            history = []
            for entry in data["history"]:
                if entry.get("reminder_id") not in personal_ids:
                    continue
                enriched = dict(entry)
                by = entry.get("by")
                enriched["by_name"] = people[by]["name"] if by in people else None
                history.append(enriched)
            history = history[-100:]
            maintenance = self._maintenance_view(data, user_id, is_admin, catalog_by_id, people, now)
            public_catalog = [
                {k: v for k, v in item.items() if k != "device_id"}
                for item in catalog
            ]
            return {
                "maintenance": maintenance,
                "reminders": sorted(reminders, key=lambda r: (reminder_times(r)[0], r.get("title") or "")),
                "occurrences": occurrences,
                "history": list(reversed(history)),
                "notify_services": public_catalog,
                "people": sorted(
                    ({"id": p["id"], "name": p["name"]} for p in people.values()),
                    key=lambda p: p["name"].lower(),
                ),
                "current_user_id": user_id,
                "can_manage_recipients": bool(is_admin and user_id),
                "now": now.isoformat(),
            }

    async def async_my_pending_count(self, user_id: str | None, is_admin: bool) -> dict[str, Any]:
        """Conteggio personale da gestire per il badge (solo destinatario)."""
        data = await self.async_list(user_id, is_admin)
        ids = {x["reminder_id"] for x in data["reminders"]
               if x.get("is_recipient") and x.get("enabled") and not x.get("is_paused")}
        count = sum(1 for o in data["occurrences"]
                    if o.get("status") in ("pending", "snoozed")
                    and o.get("reminder_id") in ids)
        # Manutenzioni scadute (data o soglia) del destinatario, non
        # rimandate: stesso badge "da gestire".
        count += sum(
            1 for item in data.get("maintenance") or []
            if item.get("is_recipient") and item.get("status") == "due"
            and not item.get("snoozed")
        )
        return {"count": count}

    # ------------------------------------------------------------ manutenzioni
    def _sensor_reading(self, item: dict) -> dict[str, Any]:
        """Valore/nome/unità del sensore soglia, se configurato."""
        entity_id = item.get("sensor_entity_id")
        if not entity_id:
            return {"value": None, "name": None, "unit": None, "state": None}
        state = None
        getter = getattr(self.hass.states, "get", None)
        if getter is not None:
            try:
                state = getter(entity_id)
            except Exception:  # noqa: BLE001 - lettura best effort
                state = None
        if state is None:
            return {"value": None, "name": None, "unit": None, "state": None}
        attrs = getattr(state, "attributes", None) or {}
        raw = getattr(state, "state", None)
        return {
            "value": parse_sensor_value(raw),
            "name": str(attrs.get("friendly_name") or "").strip() or None,
            "unit": str(attrs.get("unit_of_measurement") or "").strip() or None,
            "state": str(raw) if raw is not None else None,
        }

    def _maintenance_view(self, data, user_id, is_admin, catalog_by_id, people, now):
        """Manutenzioni visibili: Gestione (privato/tutti) o destinatario."""
        items = (data.get("maintenance") or {}).get("items", {})
        out = []
        for item in items.values():
            manage = maintenance_can_manage_view(item, user_id)
            recipient = maintenance_can_act(item, user_id, catalog_by_id)
            if not manage and not recipient:
                continue
            reading = self._sensor_reading(item)
            status = maintenance_status(item, now.date(), reading["value"])
            entry = dict(item)
            entry.update(status)
            entry["sensor_value"] = reading["value"]
            entry["sensor_name"] = reading["name"]
            entry["sensor_unit"] = reading["unit"]
            entry["can_manage"] = manage
            entry["is_recipient"] = recipient
            entry["can_act"] = recipient
            entry["can_edit"] = manage and maintenance_can_edit(item, user_id, is_admin)
            entry["can_delete"] = manage and maintenance_can_delete(item, user_id, is_admin)
            entry["recipient_user_ids"] = effective_recipient_user_ids(item, catalog_by_id)
            entry["recipient_people"] = [
                {"id": u, "name": people[u]["name"]}
                for u in entry["recipient_user_ids"] if u in people
            ]
            entry["paused_by_name"] = (
                people[item["paused_by"]]["name"]
                if item.get("paused_by") in people else None
            )
            entry["last_done_by_name"] = (
                people[item["last_done_by"]]["name"]
                if item.get("last_done_by") in people else None
            )
            entry["history"] = [
                {**h, "by_name": people[h["by"]]["name"] if h.get("by") in people else None}
                for h in reversed(item.get("history") or [])
            ]
            out.append((maintenance_sort_key(item, status), entry))
        out.sort(key=lambda pair: pair[0])
        return [entry for _key, entry in out]

    async def async_maintenance_save(self, payload: dict, user_id, is_admin) -> dict:
        async with self._lock:
            data = await self._loaded()
            items = data["maintenance"]["items"]
            item_id = payload.get("maintenance_id")
            existing = items.get(item_id) if item_id else None
            if item_id and existing is None:
                raise ReminderError("manutenzione non trovata")
            if existing and not maintenance_can_edit(existing, user_id, is_admin):
                raise ReminderError("non autorizzato a modificare questa manutenzione")
            if not existing and len(items) >= MAX_MAINTENANCE:
                raise ReminderError(f"massimo {MAX_MAINTENANCE} manutenzioni")
            if existing and payload.get("visibility") not in (None, existing.get("visibility")):
                if existing.get("owner_id") != user_id:
                    raise ReminderError("solo il proprietario cambia la visibilità")
            record = normalize_maintenance(
                payload, user_id=user_id, existing=existing,
                now_iso=_now_iso(), today=dt_util.now().date(),
            )
            # Modifica che cambia scadenza/sensore: l'allarme del nuovo
            # ciclo deve poter partire; il resto dello stato resta.
            if existing and (
                record["next_due_date"] != existing.get("next_due_date")
                or record["sensor_entity_id"] != existing.get("sensor_entity_id")
                or record["sensor_threshold"] != existing.get("sensor_threshold")
                or record["sensor_operator"] != existing.get("sensor_operator")
            ):
                record["notified_keys"] = []
                record["sensor_armed"] = True
                record["next_retry_at"] = None
            log_history(
                record, "updated" if existing else "created", _now_iso(), user_id
            )
            items[record["maintenance_id"]] = record
            await self._save()
        self._notify_listeners()
        return record

    async def async_maintenance_delete(self, item_id: str, user_id, is_admin) -> bool:
        async with self._lock:
            data = await self._loaded()
            items = data["maintenance"]["items"]
            item = items.get(item_id)
            if item is None:
                return False
            if not maintenance_can_delete(item, user_id, is_admin):
                raise ReminderError("non autorizzato a eliminare questa manutenzione")
            del items[item_id]
            await self._save()
        self._notify_listeners()
        return True

    async def _maintenance_recipient_item(self, data, item_id, user_id, action):
        item = data["maintenance"]["items"].get(item_id)
        if item is None:
            raise ReminderError("manutenzione non trovata")
        _, catalog_by_id, _ = await self._recipient_catalog(data)
        if not maintenance_can_act(item, user_id, catalog_by_id):
            raise ReminderError(
                f"solo il destinatario può {action} questa manutenzione"
            )
        return item

    async def async_maintenance_done(self, item_id: str, user_id, is_admin) -> dict:
        """Fatto: ultima esecuzione oggi, prossima da intervallo."""
        async with self._lock:
            data = await self._loaded()
            item = await self._maintenance_recipient_item(
                data, item_id, user_id, "segnare fatta"
            )
            now = dt_util.now()
            record = apply_done(item, now.date(), _now_iso(), user_id)
            log_history(
                record, "done", _now_iso(), user_id,
                next_due_date=record["next_due_date"],
            )
            data["maintenance"]["items"][item_id] = record
            await self._save()
        self._notify_listeners()
        return record

    async def async_maintenance_snooze(
        self, item_id: str, choice: str, user_id, is_admin
    ) -> dict:
        async with self._lock:
            data = await self._loaded()
            item = await self._maintenance_recipient_item(
                data, item_id, user_id, "rimandare"
            )
            record = apply_snooze(item, str(choice or ""), dt_util.now().date(), user_id)
            log_history(
                record, "snoozed", _now_iso(), user_id,
                snooze_until=record["snooze_until"], choice=choice,
            )
            data["maintenance"]["items"][item_id] = record
            await self._save()
        self._notify_listeners()
        return record

    async def async_maintenance_pause(self, item_id: str, user_id, is_admin) -> dict:
        async with self._lock:
            data = await self._loaded()
            item = await self._maintenance_recipient_item(
                data, item_id, user_id, "mettere in pausa"
            )
            if item.get("paused"):
                return dict(item)
            record = apply_pause(item, _now_iso(), user_id)
            log_history(record, "paused", _now_iso(), user_id)
            data["maintenance"]["items"][item_id] = record
            await self._save()
        self._notify_listeners()
        return record

    async def async_maintenance_resume(self, item_id: str, user_id, is_admin) -> dict:
        async with self._lock:
            data = await self._loaded()
            item = await self._maintenance_recipient_item(
                data, item_id, user_id, "riprendere"
            )
            if not item.get("paused"):
                raise ReminderError("manutenzione non in pausa")
            record = apply_resume(item)
            log_history(record, "resumed", _now_iso(), user_id)
            data["maintenance"]["items"][item_id] = record
            await self._save()
        self._notify_listeners()
        return record

    async def async_set_recipient_users(
        self, service: str, user_ids: Any, user_id: str | None, is_admin: bool
    ) -> dict[str, Any]:
        """Associa persone a un gruppo/servizio avanzato (solo admin).

        I telefoni sono esclusi: la persona è automatica.
        """
        if not user_id or not is_admin:
            raise ReminderError("associazione destinatari riservata agli amministratori")
        service = str(service or "").strip().lower().removeprefix("notify.")
        if recipient_kind(service) == "phone":
            raise ReminderError("i telefoni seguono automaticamente la persona")
        async with self._lock:
            data = await self._loaded()
            people = await self._people()
            chosen: list[str] = []
            if isinstance(user_ids, (list, tuple)):
                for raw in user_ids:
                    candidate = str(raw or "").strip()
                    if candidate in people and candidate not in chosen:
                        chosen.append(candidate)
            stored = normalize_recipient_users(data.get("recipient_users"))
            if chosen:
                stored[service] = chosen
            else:
                stored.pop(service, None)
            data["recipient_users"] = stored
            await self._save()
            catalog, _, _ = await self._recipient_catalog(data)
            entry = next((c for c in catalog if c["id"] == service), None)
        self._notify_listeners()
        return {"recipient": entry}

    async def async_set_recipient_visibility(
        self, service: str, visible: bool, user_id: str | None, is_admin: bool
    ) -> dict[str, Any]:
        """Mostra/nasconde un destinatario nella tendina di creazione."""
        if not user_id or not is_admin:
            raise ReminderError("visibilità destinatari riservata agli amministratori")
        service = str(service or "").strip().lower().removeprefix("notify.")
        if not service:
            raise ReminderError("destinatario non valido")
        async with self._lock:
            data = await self._loaded()
            stored = normalize_recipient_visibility(data.get("recipient_visibility"))
            # normalize scarta Doorbell Companion; non reinserirlo qui,
            # altrimenti un vecchio toggle lo riattiverebbe in creazione.
            if not is_doorbell_companion(service):
                stored[service] = bool(visible)
            data["recipient_visibility"] = stored
            await self._save()
            catalog, _, _ = await self._recipient_catalog(data)
            entry = next((c for c in catalog if c["id"] == service), None)
        self._notify_listeners()
        return {"recipient": entry}

    async def async_save(self, payload: dict, user_id: str | None, is_admin: bool) -> dict:
        async with self._lock:
            data = await self._loaded()
            reminder_id = payload.get("reminder_id")
            existing = data["reminders"].get(reminder_id) if reminder_id else None
            if reminder_id and existing is None:
                raise ReminderError("promemoria non trovato")
            if existing and not can_edit(existing, user_id, is_admin):
                raise ReminderError("non autorizzato a modificare questo promemoria")
            if not existing and len(data["reminders"]) >= MAX_REMINDERS:
                raise ReminderError(f"massimo {MAX_REMINDERS} promemoria")
            # Visibilità (privato/tutti): la cambia solo il proprietario.
            if existing and payload.get("visibility") not in (None, existing.get("visibility")):
                if existing.get("owner_id") != user_id:
                    raise ReminderError("solo il proprietario cambia la visibilità")
            record = normalize_reminder(
                payload, user_id=user_id, existing=existing, now_iso=_now_iso()
            )
            data["reminders"][record["reminder_id"]] = record
            self._log(data, "updated" if existing else "created", record, None, user_id)
            await self._save()
        self._notify_listeners()
        return record

    async def async_delete(self, reminder_id: str, user_id: str | None, is_admin: bool) -> bool:
        async with self._lock:
            data = await self._loaded()
            reminder = data["reminders"].get(reminder_id)
            if reminder is None:
                return False
            if not can_delete(reminder, user_id, is_admin):
                raise ReminderError("non autorizzato a eliminare questo promemoria")
            del data["reminders"][reminder_id]
            data["occurrences"] = {
                k: v for k, v in data["occurrences"].items()
                if v.get("reminder_id") != reminder_id
            }
            self._log(data, "deleted", reminder, None, user_id)
            await self._save()
        self._notify_listeners()
        return True

    async def async_import_reminders(
        self,
        reminders: Any,
        user_id: str | None,
        is_admin: bool,
        update_existing: bool = False,
    ) -> dict[str, Any]:
        """Importa promemoria in blocco (solo admin), in modo idempotente.

        La chiave di deduplica è ``import_key``; in sua assenza, se il
        payload dichiara ``source_automation``, la chiave deriva da
        sorgente+nome+orario (una stessa automazione può generare più
        promemoria). Validazione completa prima di scrivere: se un
        elemento è invalido non viene importato nulla.
        """
        if not is_admin or not user_id:
            raise ReminderError("importazione riservata agli amministratori")
        if not isinstance(reminders, list) or not reminders:
            raise ReminderError("elenco promemoria da importare mancante")
        if len(reminders) > MAX_REMINDERS:
            raise ReminderError(f"massimo {MAX_REMINDERS} promemoria per importazione")

        prepared: list[dict[str, Any]] = []
        seen_keys: set[str] = set()
        for index, raw in enumerate(reminders, start=1):
            if not isinstance(raw, dict):
                raise ReminderError(f"promemoria {index}: payload non valido")
            payload = dict(raw)
            payload.pop("reminder_id", None)
            payload.pop("owner_id", None)
            import_key = str(payload.get("import_key") or "").strip()
            if not import_key and payload.get("source_automation"):
                import_key = (
                    f"{payload['source_automation']}|{payload.get('title', '')}"
                    f"|{payload.get('time', '')}"
                )
            if import_key:
                if import_key in seen_keys:
                    raise ReminderError(
                        f"promemoria {index}: chiave importazione duplicata"
                    )
                seen_keys.add(import_key)
                payload["import_key"] = import_key
            try:
                prepared.append(
                    normalize_reminder(payload, user_id=user_id, now_iso=_now_iso())
                )
            except ReminderError as err:
                raise ReminderError(f"promemoria {index}: {err}") from err

        created: list[dict[str, Any]] = []
        updated: list[dict[str, Any]] = []
        skipped: list[dict[str, Any]] = []
        async with self._lock:
            data = await self._loaded()
            by_key = {
                r.get("import_key"): r
                for r in data["reminders"].values()
                if r.get("import_key")
            }
            new_count = sum(
                1 for r in prepared
                if not r.get("import_key") or r["import_key"] not in by_key
            )
            if len(data["reminders"]) + new_count > MAX_REMINDERS:
                raise ReminderError(f"massimo {MAX_REMINDERS} promemoria")
            for record in prepared:
                key = record.get("import_key")
                existing = by_key.get(key) if key else None
                summary = {
                    "title": record["title"],
                    "import_key": key,
                }
                if existing and not update_existing:
                    summary["reminder_id"] = existing["reminder_id"]
                    skipped.append(summary)
                    continue
                if existing:
                    # Conserva identità, proprietario e creazione originali.
                    record["reminder_id"] = existing["reminder_id"]
                    record["owner_id"] = existing.get("owner_id") or user_id
                    record["created_at"] = existing.get("created_at") or record["created_at"]
                    for pause_key in (
                        "paused_until", "paused_by", "paused_at",
                        "pause_resumed_at",
                    ):
                        record[pause_key] = existing.get(pause_key)
                    data["reminders"][record["reminder_id"]] = record
                    self._log(data, "import_updated", record, None, user_id)
                    summary["reminder_id"] = record["reminder_id"]
                    updated.append(summary)
                else:
                    data["reminders"][record["reminder_id"]] = record
                    self._log(data, "imported", record, None, user_id)
                    summary["reminder_id"] = record["reminder_id"]
                    created.append(summary)
                if key:
                    by_key[key] = record
            await self._save()
        self._notify_listeners()
        return {
            "created": len(created),
            "updated": len(updated),
            "skipped": len(skipped),
            "reminders": created + updated + skipped,
            "created_reminders": created,
            "updated_reminders": updated,
            "skipped_reminders": skipped,
        }

    def _auto_delete_locked(self, data: dict, reminder: dict, occ: dict, reason: str) -> None:
        """Elimina promemoria una tantum e sue occorrenze; storico resta."""
        reminder_id = reminder.get("reminder_id")
        data["reminders"].pop(reminder_id, None)
        data["occurrences"] = {
            k: v for k, v in data["occurrences"].items()
            if v.get("reminder_id") != reminder_id
        }
        self._log(data, f"auto_deleted_{reason}", reminder, occ)

    # ------------------------------------------------------------ occorrenze
    async def async_done(self, occ_id: str, user_id: str | None, is_admin: bool) -> dict:
        return await self._resolve(occ_id, "done", user_id, is_admin)

    async def async_skip(self, occ_id: str, user_id: str | None, is_admin: bool) -> dict:
        return await self._resolve(occ_id, "skipped", user_id, is_admin)

    async def _resolve(self, occ_id: str, status: str, user_id, is_admin, trusted_action: bool = False) -> dict:
        async with self._lock:
            data = await self._loaded()
            occ = data["occurrences"].get(occ_id)
            if occ is None:
                raise ReminderError("occorrenza non trovata")
            reminder = data["reminders"].get(occ["reminder_id"], {})
            _, catalog_by_id, _ = await self._recipient_catalog(data)
            if not can_confirm(reminder, user_id, catalog_by_id):
                raise ReminderError("solo il destinatario può confermare questo promemoria")
            if occ.get("status") == status:
                # Idempotenza: doppio tocco/retry sulla stessa
                # occorrenza già risolta così, niente secondo log.
                return dict(occ)
            occ["status"] = status
            occ["next_retry_at"] = None
            occ["snooze_until"] = None
            occ["resolved_at"] = _now_iso()
            occ["resolved_by"] = user_id
            self._log(data, status, reminder, occ, user_id)
            if status == "done" and reminder.get("confirm_skips_rest_of_day"):
                # Confermato un orario: gli altri aperti dello stesso
                # giorno si chiudono come saltati; quelli futuri non
                # vengono creati (confirm_skips_suppresses).
                done_day = (
                    dt_util.parse_datetime(occ.get("scheduled_at") or "")
                    or dt_util.now()
                ).date()
                for other in list(data["occurrences"].values()):
                    if other.get("occurrence_id") == occ_id:
                        continue
                    if other.get("reminder_id") != occ.get("reminder_id"):
                        continue
                    if other.get("status") not in OPEN_STATUSES:
                        continue
                    other_when = dt_util.parse_datetime(
                        other.get("scheduled_at") or ""
                    )
                    if not other_when or other_when.date() != done_day:
                        continue
                    other["status"] = "skipped"
                    other["next_retry_at"] = None
                    other["snooze_until"] = None
                    other["resolved_at"] = _now_iso()
                    other["resolved_by"] = user_id
                    self._log(
                        data, "skipped", reminder, other, user_id,
                        via="confirm_skips_rest_of_day",
                    )
            if status == "done" and reminder.get("auto_delete") == "after_done":
                self._auto_delete_locked(data, reminder, occ, "after_done")
            await self._save()
            result = dict(occ)
        self._notify_listeners()
        return result

    async def async_snooze(self, occ_id: str, minutes: int | None = None, user_id=None, is_admin=False, choice: str | None = None) -> dict:
        """Rimanda 10 minuti / 1 ora / domani stessa ora dell'occorrenza.

        ``minutes`` resta per compatibilità servizio; pannello e
        notifica usano ``choice``. Solo destinatario effettivo.
        """
        async with self._lock:
            data = await self._loaded()
            occ = data["occurrences"].get(occ_id)
            if occ is None:
                raise ReminderError("occorrenza non trovata")
            reminder = data["reminders"].get(occ["reminder_id"], {})
            _, catalog_by_id, _ = await self._recipient_catalog(data)
            if not can_confirm(reminder, user_id, catalog_by_id):
                raise ReminderError("solo il destinatario può rimandare questo promemoria")
            if not reminder.get("allow_snooze", True):
                raise ReminderError("rimanda non consentito per questo promemoria")
            if occ.get("status") not in OPEN_STATUSES:
                raise ReminderError("occorrenza già risolta")
            now = dt_util.now()
            if choice:
                scheduled = dt_util.parse_datetime(occ.get("scheduled_at") or "") or now
                until = snooze_until_for(str(choice), scheduled, now)
            else:
                delay = max(5, min(int(minutes or 60), 1440))
                until = now + timedelta(minutes=delay)
            occ["status"] = "snoozed"
            occ["next_retry_at"] = None
            occ["snooze_until"] = until.isoformat()
            self._log(
                data, "snoozed", reminder, occ, user_id,
                snooze_until=occ["snooze_until"], choice=choice,
            )
            await self._save()
            result = dict(occ)
        self._notify_listeners()
        return result

    async def async_phone_target(
        self, identifier: str, user_id: str | None, action: str
    ) -> dict | None:
        """Occorrenza bersaglio di Fatto/Rimanda dal widget telefono.

        ``identifier`` è un ``reminder_id`` (più vecchia occorrenza
        aperta; per Rimanda la più vecchia non già rimandata) oppure
        un ``occurrence_id`` esatto. Solo destinatario effettivo:
        ``PermissionError`` se l'utente non lo è (proprietario, admin
        e Tutti senza bypass, come pannello e notifiche),
        ``ReminderError`` (``ValueError``) se il promemoria non
        esiste. ``None`` = nulla da fare, azione idempotente: già
        risolta, già rimandata, oppure promemoria auto-eliminato dopo
        una conferma dello stesso utente.
        """
        if not user_id:
            raise PermissionError(
                "solo il destinatario può gestire questo promemoria"
            )
        identifier = str(identifier or "").strip()
        if not identifier:
            raise ReminderError("promemoria non trovato")
        async with self._lock:
            data = await self._loaded()
            _, catalog_by_id, _ = await self._recipient_catalog(data)

            def check_recipient(reminder: dict) -> None:
                if not can_confirm(reminder, user_id, catalog_by_id):
                    raise PermissionError(
                        "solo il destinatario può gestire questo promemoria"
                    )

            occ = data["occurrences"].get(identifier)
            if occ is not None:
                reminder = data["reminders"].get(occ.get("reminder_id"))
                if reminder is None:
                    raise ReminderError("promemoria non trovato")
                check_recipient(reminder)
                if occ.get("status") not in OPEN_STATUSES:
                    return None
                if action == "snooze" and occ.get("status") == "snoozed":
                    return None
                return dict(occ)
            reminder = data["reminders"].get(identifier)
            if reminder is None:
                # Auto-eliminato dopo il Fatto dello stesso utente:
                # un retry è un no-op, non un errore. Lo storico di
                # altri utenti non rivela nulla.
                if any(
                    entry.get("reminder_id") == identifier
                    and entry.get("by") == user_id
                    and entry.get("event") in ("done", "auto_deleted_after_done")
                    for entry in data["history"]
                ):
                    return None
                raise ReminderError("promemoria non trovato")
            check_recipient(reminder)
            open_occs = [
                o for o in data["occurrences"].values()
                if o.get("reminder_id") == identifier
                and o.get("status") in OPEN_STATUSES
            ]
            open_occs.sort(key=lambda o: (
                dt_util.parse_datetime(o.get("scheduled_at") or "")
                or dt_util.now(),
                str(o.get("occurrence_id") or ""),
            ))
            if action == "snooze":
                open_occs = [
                    o for o in open_occs if o.get("status") == "pending"
                ]
            return dict(open_occs[0]) if open_occs else None

    async def async_create_personal_reminder(
        self, user_id: str | None, title: Any, message: Any, due_at: Any
    ) -> dict[str, Any]:
        """Promemoria personale una tantum per l'utente (Condividi).

        Destinatario: il telefono (o i telefoni) associati alla
        persona nel catalogo destinatari, mai un gruppo e mai un
        destinatario scelto dal chiamante. Visibilità privata,
        proprietario l'utente stesso. ``due_at`` accetta datetime o
        stringa ISO: con fuso viene convertito nell'ora locale di
        Home Assistant, senza fuso è interpretato come ora locale.
        Deve essere nel futuro; i secondi vengono arrotondati al
        minuto successivo (gli orari promemoria sono HH:MM).
        Errori: ``PermissionError`` senza utente o utente sconosciuto,
        ``ValueError`` per titolo/nota/data non validi o nessun
        telefono associato.
        """
        if not user_id or not isinstance(user_id, str):
            raise PermissionError("utente richiesto per creare il promemoria")
        if not isinstance(title, str) or not title.strip():
            raise ValueError("titolo richiesto")
        if message is None:
            message = ""
        if not isinstance(message, str):
            raise ValueError("nota non valida")
        now = dt_util.now()
        due = due_at
        if isinstance(due, str):
            due = dt_util.parse_datetime(due.strip())
        if not isinstance(due, type(now)):
            raise ValueError("data/ora non valida")
        if due.tzinfo is None:
            due = due.replace(tzinfo=now.tzinfo)
        else:
            due = due.astimezone(now.tzinfo)
        if due.second or due.microsecond:
            due = due.replace(second=0, microsecond=0) + timedelta(minutes=1)
        if due <= now:
            raise ValueError("la data del promemoria deve essere nel futuro")
        async with self._lock:
            data = await self._loaded()
            catalog, _catalog_by_id, people = await self._recipient_catalog(data)
            if user_id not in people:
                raise PermissionError("utente sconosciuto")
            phones = [
                entry["id"] for entry in catalog
                if entry.get("kind") == "phone"
                and not entry.get("advanced")
                and user_id in (entry.get("user_ids") or [])
            ]
            if not phones:
                raise ValueError(
                    "nessun telefono associato a questo utente: "
                    "collega il telefono alla persona in Home Assistant"
                )
            if len(data["reminders"]) >= MAX_REMINDERS:
                raise ValueError(f"massimo {MAX_REMINDERS} promemoria")
            try:
                record = normalize_reminder(
                    {
                        "title": title.strip(),
                        "message": message.strip(),
                        "icon": "🔔",
                        "enabled": True,
                        "times": [due.strftime("%H:%M")],
                        "recurrence": "once",
                        "once_date": due.date().isoformat(),
                        "auto_delete": "none",
                        "recipients": phones,
                        "visibility": "private",
                        "require_confirmation": True,
                        "allow_snooze": True,
                    },
                    user_id=user_id,
                    now_iso=_now_iso(),
                )
            except ReminderError as err:
                raise ValueError(str(err)) from err
            data["reminders"][record["reminder_id"]] = record
            self._log(data, "created", record, None, user_id, via="phone_create")
            await self._save()
        self._notify_listeners()
        return {
            "id": record["reminder_id"],
            "reminder_id": record["reminder_id"],
            "title": record["title"],
            "message": record["message"],
            "due_at": due.isoformat(),
            "recipients": list(record["recipients"]),
            "visibility": record["visibility"],
        }

    async def async_unsnooze(self, occ_id: str, user_id, is_admin) -> dict:
        """Annulla rimando (toast): torna da fare, solo destinatario."""
        async with self._lock:
            data = await self._loaded()
            occ = data["occurrences"].get(occ_id)
            if occ is None:
                raise ReminderError("occorrenza non trovata")
            reminder = data["reminders"].get(occ["reminder_id"], {})
            _, catalog_by_id, _ = await self._recipient_catalog(data)
            if not can_confirm(reminder, user_id, catalog_by_id):
                raise ReminderError("solo il destinatario può annullare il rimando")
            until = dt_util.parse_datetime(occ.get("snooze_until") or "")
            if occ.get("status") != "snoozed" or not until or until <= dt_util.now():
                raise ReminderError("rimando non più annullabile")
            occ["status"] = "pending"
            occ["snooze_until"] = None
            self._log(data, "snooze_undone", reminder, occ, user_id)
            await self._save()
            result = dict(occ)
        self._notify_listeners()
        return result

    async def _recipient_reminder(self, data, reminder_id, user_id, action):
        reminder = data["reminders"].get(reminder_id)
        if reminder is None:
            raise ReminderError("promemoria non trovato")
        _, catalog_by_id, _ = await self._recipient_catalog(data)
        if not can_confirm(reminder, user_id, catalog_by_id):
            raise ReminderError(
                f"solo il destinatario può {action} questo promemoria"
            )
        return reminder

    async def async_skip_next(
        self, reminder_id: str, user_id, is_admin, expected_at: str | None = None
    ) -> dict:
        """Salta la prima occorrenza non risolta (conferma data/ora).

        Effetto condiviso tra destinatari, come Fatto; attribuzione in
        storico. Una tantum escluso: saltarla equivarrebbe a eliminarla.
        """
        async with self._lock:
            data = await self._loaded()
            reminder = await self._recipient_reminder(
                data, reminder_id, user_id, "saltare"
            )
            if reminder.get("recurrence") == "once":
                raise ReminderError(
                    "un promemoria una tantum non si salta: mettilo in pausa o eliminalo"
                )
            now = dt_util.now()
            if is_paused(reminder, now.date()):
                raise ReminderError("promemoria in pausa")
            target = first_unresolved_occurrence(
                reminder, now, data["occurrences"]
            )
            if target is None:
                raise ReminderError("nessuna occorrenza da saltare")
            if expected_at:
                expected = dt_util.parse_datetime(expected_at)
                if expected != target["scheduled_at"]:
                    raise ReminderError(
                        "l'occorrenza da saltare è cambiata: ricontrolla data e ora"
                    )
            occ = data["occurrences"].get(target["occurrence_id"])
            if occ is None:
                when = target["scheduled_at"]
                occ = {
                    "occurrence_id": target["occurrence_id"],
                    "reminder_id": reminder_id,
                    "group_key": group_key(reminder, when),
                    "scheduled_at": when.isoformat(),
                    "status": "pending",
                    "attempts": 0,
                    "delivered_recipients": [],
                    "delivery_retry_count": 0,
                    "next_retry_at": None,
                    "last_delivery_error": None,
                    "last_notified_at": None,
                    "snooze_until": None,
                    "resolved_at": None,
                    "resolved_by": None,
                }
                data["occurrences"][occ["occurrence_id"]] = occ
            occ["status"] = "skipped"
            occ["next_retry_at"] = None
            occ["snooze_until"] = None
            occ["resolved_at"] = _now_iso()
            occ["resolved_by"] = user_id
            self._log(data, "skipped", reminder, occ, user_id)
            await self._save()
            result = dict(occ)
        self._notify_listeners()
        return result

    async def async_unskip(self, occ_id: str, user_id, is_admin) -> dict:
        """Annulla salto finché l'occorrenza è futura (solo destinatario)."""
        async with self._lock:
            data = await self._loaded()
            occ = data["occurrences"].get(occ_id)
            if occ is None:
                raise ReminderError("occorrenza non trovata")
            reminder = data["reminders"].get(occ["reminder_id"], {})
            _, catalog_by_id, _ = await self._recipient_catalog(data)
            if not can_confirm(reminder, user_id, catalog_by_id):
                raise ReminderError("solo il destinatario può annullare il salto")
            when = dt_util.parse_datetime(occ.get("scheduled_at") or "")
            if occ.get("status") != "skipped" or not when or when <= dt_util.now():
                raise ReminderError("salto non più annullabile: l'ora è passata")
            result = dict(occ)
            del data["occurrences"][occ_id]
            self._log(data, "skip_undone", reminder, occ, user_id)
            await self._save()
        self._notify_listeners()
        return result

    async def async_pause(
        self, reminder_id: str, until_value, user_id, is_admin
    ) -> dict:
        """Pausa fino a data inclusa, ripresa automatica il giorno dopo.

        Le occorrenze da fare vengono chiuse come saltate. Vale per
        tutti i destinatari; solo un destinatario può metterla o
        cambiarne il periodo.
        """
        async with self._lock:
            data = await self._loaded()
            reminder = await self._recipient_reminder(
                data, reminder_id, user_id, "mettere in pausa"
            )
            now = dt_util.now()
            until = parse_pause_until(until_value, now.date())
            was_paused = is_paused(reminder, now.date())
            for occ in list(data["occurrences"].values()):
                if occ.get("reminder_id") != reminder_id:
                    continue
                if occ.get("status") not in OPEN_STATUSES:
                    continue
                occ["status"] = "skipped"
                occ["next_retry_at"] = None
                occ["snooze_until"] = None
                occ["resolved_at"] = _now_iso()
                occ["resolved_by"] = user_id
                self._log(data, "skipped", reminder, occ, user_id, via="pause")
            reminder["paused_until"] = until.isoformat()
            reminder["paused_by"] = user_id
            if not was_paused:
                reminder["paused_at"] = _now_iso()
            reminder["pause_resumed_at"] = None
            self._log(
                data, "paused", reminder, None, user_id,
                paused_until=until.isoformat(),
            )
            await self._save()
            result = dict(reminder)
        self._notify_listeners()
        return result

    async def async_resume(self, reminder_id: str, user_id, is_admin) -> dict:
        """Riprendi ora: prossima occorrenza futura, niente recuperi."""
        async with self._lock:
            data = await self._loaded()
            reminder = await self._recipient_reminder(
                data, reminder_id, user_id, "riprendere"
            )
            if not is_paused(reminder, dt_util.now().date()):
                raise ReminderError("promemoria non in pausa")
            reminder["pause_resumed_at"] = _now_iso()
            self._log(data, "resumed", reminder, None, user_id)
            await self._save()
            result = dict(reminder)
        self._notify_listeners()
        return result

    async def async_test(self, reminder_id: str, user_id, is_admin) -> int:
        async with self._lock:
            data = await self._loaded()
            reminder = data["reminders"].get(reminder_id)
            if reminder is None:
                raise ReminderError("promemoria non trovato")
            if not can_edit(reminder, user_id, is_admin):
                raise ReminderError("non autorizzato")
            if not reminder.get("recipients"):
                raise ReminderError("nessun destinatario configurato")
            occ = {
                "occurrence_id": "test",
                "reminder_id": reminder_id,
                "scheduled_at": _now_iso(),
                "status": "pending",
                "attempts": 0,
            }
        return await self._send(reminder, occ, test=True)

    @staticmethod
    def _reset_delivery(occ: dict) -> None:
        """Nuovo giro di notifica: tutti i destinatari da raggiungere."""
        occ["delivered_recipients"] = []
        occ["delivery_retry_count"] = 0
        occ["next_retry_at"] = None
        occ["last_delivery_error"] = None

    # ------------------------------------------------------------ scheduler
    @callback
    def _tick(self, _now) -> None:
        self.hass.async_create_task(self._process_due())

    async def _process_due(self) -> None:
        if not self._started or self._process_lock.locked():
            return
        async with self._process_lock:
            await self._process_due_locked()

    async def _process_due_locked(self) -> None:
        now = dt_util.now()
        start = self._last_tick or (now - timedelta(hours=12))
        self._last_tick = now
        to_send: dict[str, tuple[dict, dict]] = {}
        changed = False
        async with self._lock:
            data = await self._loaded()
            for reminder in list(data["reminders"].values()):
                if not reminder.get("enabled", True):
                    continue
                for when in occurrences_between(reminder, start, now):
                    if pause_suppresses(reminder, when):
                        # In pausa (o periodo in pausa al catch-up):
                        # nessuna occorrenza, nessun recupero dopo.
                        continue
                    if confirm_skips_suppresses(
                        reminder, when, data["occurrences"]
                    ):
                        # Altro orario di oggi già confermato: questo
                        # non arriva (opzione in creazione promemoria).
                        continue
                    occ_id = occurrence_id(reminder, when)
                    existing = data["occurrences"].get(occ_id)
                    if existing:
                        # month_end: stessa occorrenza mensile, se ancora
                        # aperta ri-notifica il giorno successivo.
                        if (
                            existing.get("status") in OPEN_STATUSES
                            and existing.get("scheduled_at") != when.isoformat()
                        ):
                            existing["scheduled_at"] = when.isoformat()
                            existing["attempts"] = 0
                            existing["last_notified_at"] = None
                            self._reset_delivery(existing)
                            if existing["status"] == "snoozed":
                                existing["status"] = "pending"
                                existing["snooze_until"] = None
                            to_send[existing["occurrence_id"]] = (dict(reminder), dict(existing))
                            changed = True
                        continue
                    # Rimanda a domani stessa ora: se coincide con
                    # questa occorrenza resta una sola da fare, quella
                    # rimandata; non crearne una seconda.
                    if any(
                        other.get("reminder_id") == reminder["reminder_id"]
                        and other.get("status") == "snoozed"
                        and dt_util.parse_datetime(
                            other.get("snooze_until") or ""
                        ) == when
                        for other in data["occurrences"].values()
                    ):
                        continue
                    occ = {
                        "occurrence_id": occ_id,
                        "reminder_id": reminder["reminder_id"],
                        "group_key": group_key(reminder, when),
                        "scheduled_at": when.isoformat(),
                        "status": "pending",
                        "attempts": 0,
                        "delivered_recipients": [],
                        "delivery_retry_count": 0,
                        "next_retry_at": None,
                        "last_delivery_error": None,
                        "last_notified_at": None,
                        "snooze_until": None,
                        "resolved_at": None,
                        "resolved_by": None,
                    }
                    data["occurrences"][occ_id] = occ
                    self._log(data, "due", reminder, occ)
                    to_send[occ["occurrence_id"]] = (dict(reminder), dict(occ))
                    changed = True
            # Rimanda scaduti e insistenza.
            for occ in list(data["occurrences"].values()):
                if occ.get("status") not in OPEN_STATUSES:
                    continue
                reminder = data["reminders"].get(occ["reminder_id"])
                if not reminder or not reminder.get("enabled", True):
                    continue
                if is_paused(reminder, now.date()):
                    continue
                if occ["status"] == "pending" and occ.get("next_retry_at"):
                    retry_at = dt_util.parse_datetime(occ["next_retry_at"])
                    if retry_at and retry_at <= now:
                        to_send[occ["occurrence_id"]] = (dict(reminder), dict(occ))
                    continue
                if occ["status"] == "snoozed" and occ.get("snooze_until"):
                    if dt_util.parse_datetime(occ["snooze_until"]) <= now:
                        occ["status"] = "pending"
                        occ["snooze_until"] = None
                        occ["attempts"] = 0
                        self._reset_delivery(occ)
                        to_send[occ["occurrence_id"]] = (dict(reminder), dict(occ))
                        changed = True
                    continue
                if (
                    reminder.get("require_confirmation")
                    and reminder.get("insist_enabled")
                    and occ.get("attempts", 0) >= 1
                    and occ.get("attempts", 0) <= int(reminder.get("insist_max", 3))
                    and occ.get("last_notified_at")
                ):
                    last = dt_util.parse_datetime(occ["last_notified_at"])
                    if last and now >= last + timedelta(
                        minutes=int(reminder.get("insist_every_minutes", 30))
                    ):
                        self._reset_delivery(occ)
                        to_send[occ["occurrence_id"]] = (dict(reminder), dict(occ))
                        changed = True
            # Pulizia occorrenze risolte vecchie (>60 giorni).
            cutoff = now - timedelta(days=60)
            data["occurrences"] = {
                k: v for k, v in data["occurrences"].items()
                if v.get("status") in OPEN_STATUSES
                or (dt_util.parse_datetime(v.get("scheduled_at") or "") or now) > cutoff
            }
            # Manutenzioni: allarme solo quando dovuto (preavviso,
            # scadenza) o soglia superata, una volta per ciclo.
            maint_to_send: list[tuple[dict, str, dict, dict]] = []
            for item in list(data["maintenance"]["items"].values()):
                if not item.get("enabled", True) or item.get("paused"):
                    continue
                reading = self._sensor_reading(item)
                status = maintenance_status(item, now.date(), reading["value"])
                # Riarmo soglia: valore tornato normale dopo Fatto.
                if (
                    item.get("sensor_entity_id")
                    and not item.get("sensor_armed", True)
                    and status["sensor_breached"] is False
                ):
                    item["sensor_armed"] = True
                    changed = True
                key = alert_key(item, status, now.date())
                if not key or key in (item.get("notified_keys") or []):
                    continue
                # Allarmi per data: non prima dell'orario scelto.
                if key.startswith(("lead:", "due:")):
                    hour, minute = str(item.get("notify_time") or "09:00").split(":")
                    if (now.hour, now.minute) < (int(hour), int(minute)):
                        continue
                retry_at = dt_util.parse_datetime(item.get("next_retry_at") or "")
                if retry_at and retry_at > now:
                    continue
                maint_to_send.append((dict(item), key, status, reading))
            if changed:
                await self._save()
        for reminder, occ in to_send.values():
            await self._send(reminder, occ)
        for item, key, status, reading in maint_to_send:
            delivered = await self._send_maintenance(item, key, status, reading)
            async with self._lock:
                data = await self._loaded()
                stored = data["maintenance"]["items"].get(item["maintenance_id"])
                if stored is None:
                    continue
                if delivered:
                    keys = list(stored.get("notified_keys") or [])
                    if key not in keys:
                        keys.append(key)
                    stored["notified_keys"] = keys[-20:]
                    stored["next_retry_at"] = None
                    log_history(stored, "notified", _now_iso(), None, alert=key)
                else:
                    # Consegna incompleta: riprova tra 15 minuti, senza
                    # segnare l'allarme come inviato.
                    stored["next_retry_at"] = (
                        dt_util.now() + timedelta(minutes=15)
                    ).isoformat()
                await self._save()
        if to_send or maint_to_send or changed:
            self._notify_listeners()

    async def _send_maintenance(self, item, key, status, reading) -> bool:
        """Notifica manutenzione con Fatto / Rimanda 1 settimana."""
        recipients = list(item.get("recipients") or [])
        if not recipients:
            _LOGGER.debug(
                "Reminder Hub: manutenzione %s senza destinatari", item.get("name")
            )
            return True
        title = f"{item.get('icon', '🔧')} {item.get('name', 'Manutenzione')}"
        unit = reading.get("unit") or ""
        if key.startswith("sensor:"):
            direction = "sopra" if item.get("sensor_operator") == "above" else "sotto"
            sensor_name = reading.get("name") or item.get("sensor_entity_id")
            value = reading.get("value")
            value_text = f"{value:g}{unit}" if value is not None else "?"
            message = (
                f"{sensor_name}: {value_text}, {direction} la soglia "
                f"{float(item.get('sensor_threshold')):g}{unit}"
            )
        elif key.startswith("lead:"):
            days = status.get("days_left")
            message = (
                f"Scade tra {days} {'giorno' if days == 1 else 'giorni'} "
                f"({item.get('next_due_date')})"
            )
        else:
            days = status.get("days_left") or 0
            message = (
                "Scade oggi" if days == 0
                else f"Scaduta da {-days} {'giorno' if days == -1 else 'giorni'} "
                     f"({item.get('next_due_date')})"
            )
        if item.get("notes"):
            message = f"{message}. {item['notes']}"
        actions = [
            {"action": f"{ACTION_MAINT_DONE_PREFIX}{item['maintenance_id']}",
             "title": "Fatto"},
            {"action": f"{ACTION_MAINT_SNOOZE_PREFIX}{item['maintenance_id']}",
             "title": "Rimanda 1 settimana"},
        ]
        delivered_all = True
        for service in recipients:
            if not self.hass.services.has_service("notify", service):
                _LOGGER.warning(
                    "Reminder Hub: notify.%s non ancora disponibile, "
                    "manutenzione in retry", service,
                )
                delivered_all = False
                continue
            try:
                await asyncio.wait_for(
                    self.hass.services.async_call(
                        "notify", service,
                        {"title": title, "message": message, "data": {
                            "tag": f"reminder_hub_maint_{item['maintenance_id']}",
                            "clickAction": "/reminder-hub",
                            "actions": actions,
                        }},
                        blocking=True,
                    ),
                    timeout=30,
                )
            except Exception:  # noqa: BLE001
                _LOGGER.exception(
                    "Reminder Hub: invio manutenzione a notify.%s fallito", service
                )
                delivered_all = False
        return delivered_all

    async def _send(self, reminder: dict, occ: dict, test: bool = False) -> int:
        occ_id = str(occ.get("occurrence_id") or "")
        if not test:
            if occ_id in self._sending:
                return 0
            self._sending.add(occ_id)
        try:
            return await self._send_inner(reminder, occ, test=test)
        finally:
            if not test:
                self._sending.discard(occ_id)

    async def _send_inner(self, reminder: dict, occ: dict, test: bool = False) -> int:
        recipients = list(reminder.get("recipients") or [])
        if not recipients:
            _LOGGER.debug(
                "Reminder Hub: %s senza destinatari, nessuna notifica",
                reminder.get("title"),
            )
            if not test:
                await self._mark_notified(occ, sent=0, delivered=[])
            return 0
        # Retry: non reinviare a chi ha già ricevuto in questo giro.
        already = [] if test else [
            service for service in (occ.get("delivered_recipients") or [])
            if service in recipients
        ]
        pending = [service for service in recipients if service not in already]
        actions = []
        if reminder.get("require_confirmation") and not test:
            actions.append({
                "action": f"{ACTION_DONE_PREFIX}{occ['occurrence_id']}",
                "title": "Fatto",
            })
        if reminder.get("allow_snooze") and not test:
            actions.append({
                "action": f"{ACTION_SNOOZE_10_PREFIX}{occ['occurrence_id']}",
                "title": "Rimanda 10 min",
            })
            actions.append({
                "action": f"{ACTION_SNOOZE_60_PREFIX}{occ['occurrence_id']}",
                "title": "Rimanda 1 ora",
            })
        title = f"{reminder.get('icon', '🔔')} {reminder.get('title', 'Promemoria')}"
        if test:
            title = f"[Prova] {title}"
        message = reminder.get("message") or reminder.get("title") or "Promemoria"
        delivered = list(already)
        failures: list[str] = []
        sent_now = 0
        for service in pending:
            if not self.hass.services.has_service("notify", service):
                # Tipico allo startup/catch-up: servizio non ancora
                # registrato. Non è una consegna: va in retry.
                _LOGGER.warning(
                    "Reminder Hub: notify.%s non ancora disponibile, retry programmato",
                    service,
                )
                failures.append(f"notify.{service} non disponibile")
                continue
            data: dict[str, Any] = {
                "tag": f"reminder_hub_{occ['occurrence_id']}",
                "clickAction": "/reminder-hub",
            }
            if actions:
                data["actions"] = actions
            try:
                # blocking=True: un errore del servizio notify deve
                # emergere qui, altrimenti sembrerebbe consegnato.
                await asyncio.wait_for(
                    self.hass.services.async_call(
                        "notify", service,
                        {"title": title, "message": message, "data": data},
                        blocking=True,
                    ),
                    timeout=30,
                )
            except Exception as err:  # noqa: BLE001
                _LOGGER.exception("Reminder Hub: invio a notify.%s fallito", service)
                failures.append(f"notify.{service}: {type(err).__name__}")
            else:
                delivered.append(service)
                sent_now += 1
        if test:
            return sent_now
        if failures:
            await self._schedule_delivery_retry(occ, delivered, failures)
            return sent_now
        await self._mark_notified(occ, sent=len(delivered), delivered=delivered)
        return sent_now

    async def _schedule_delivery_retry(
        self, occ: dict, delivered: list[str], failures: list[str]
    ) -> None:
        async with self._lock:
            data = await self._loaded()
            stored = data["occurrences"].get(occ["occurrence_id"])
            if stored is None or stored.get("status") not in OPEN_STATUSES:
                return
            retry_count = int(stored.get("delivery_retry_count", 0)) + 1
            delay = notify_retry_delay_seconds(retry_count)
            stored["delivered_recipients"] = delivered
            stored["delivery_retry_count"] = retry_count
            stored["next_retry_at"] = (
                dt_util.now() + timedelta(seconds=delay)
            ).isoformat()
            stored["last_delivery_error"] = "; ".join(failures)
            # attempts/last_notified_at/status restano invariati: la
            # notifica non è completa, quindi niente done/auto-delete
            # e l'insistenza non parte da un invio mai arrivato.
            reminder = data["reminders"].get(stored["reminder_id"], {})
            self._log(data, "notify_retry_scheduled", reminder, stored)
            await self._save()
        _LOGGER.warning(
            "Reminder Hub: consegna incompleta per %s, retry %s tra %s s",
            occ.get("occurrence_id"), retry_count, delay,
        )
        self._notify_listeners()

    async def _mark_notified(
        self, occ: dict, sent: int, delivered: list[str] | None = None
    ) -> None:
        async with self._lock:
            data = await self._loaded()
            stored = data["occurrences"].get(occ["occurrence_id"])
            if stored is None or stored.get("status") not in OPEN_STATUSES:
                return
            stored["attempts"] = int(stored.get("attempts", 0)) + 1
            stored["delivered_recipients"] = list(delivered or [])
            stored["delivery_retry_count"] = 0
            stored["next_retry_at"] = None
            stored["last_delivery_error"] = None
            stored["last_notified_at"] = _now_iso()
            reminder = data["reminders"].get(stored["reminder_id"], {})
            self._log(data, "notified", reminder, stored)
            if not reminder.get("require_confirmation"):
                stored["status"] = "done"
                stored["resolved_at"] = _now_iso()
                stored["resolved_by"] = None
            if reminder.get("auto_delete") == "after_send" and sent > 0:
                self._auto_delete_locked(data, reminder, stored, "after_send")
            await self._save()

    @callback
    def _on_action(self, event: Event) -> None:
        action = str(event.data.get("action") or "")
        if not action.startswith((
            ACTION_DONE_PREFIX, ACTION_SNOOZE_10_PREFIX,
            ACTION_SNOOZE_60_PREFIX, ACTION_SNOOZE_PREFIX,
            ACTION_MAINT_DONE_PREFIX, ACTION_MAINT_SNOOZE_PREFIX,
        )):
            return
        user_id = event.context.user_id if event.context else None
        device_id = event.data.get("device_id")
        self.hass.async_create_task(self._async_notification_action(action, user_id, device_id))

    async def _async_notification_action(self, action: str, user_id, device_id) -> None:
        # Azione dalla notifica: vale solo se il dispositivo che l'ha
        # premuta appartiene a un destinatario effettivo. Senza user_id
        # si ricava la persona dal telefono; nessun bypass "fidato".
        if not user_id and device_id:
            async with self._lock:
                data = await self._loaded()
                catalog, _, _ = await self._recipient_catalog(data)
            for entry in catalog:
                if entry.get("device_id") == device_id and entry.get("user_ids"):
                    user_id = entry["user_ids"][0]
                    break
        try:
            if action.startswith(ACTION_DONE_PREFIX):
                await self._resolve(action[len(ACTION_DONE_PREFIX):], "done", user_id, False)
            elif action.startswith(ACTION_SNOOZE_10_PREFIX):
                await self.async_snooze(
                    action[len(ACTION_SNOOZE_10_PREFIX):], None, user_id, False,
                    choice="10m",
                )
            elif action.startswith(ACTION_SNOOZE_60_PREFIX):
                await self.async_snooze(
                    action[len(ACTION_SNOOZE_60_PREFIX):], None, user_id, False,
                    choice="1h",
                )
            elif action.startswith(ACTION_MAINT_DONE_PREFIX):
                await self.async_maintenance_done(
                    action[len(ACTION_MAINT_DONE_PREFIX):], user_id, False
                )
            elif action.startswith(ACTION_MAINT_SNOOZE_PREFIX):
                await self.async_maintenance_snooze(
                    action[len(ACTION_MAINT_SNOOZE_PREFIX):], "7d", user_id, False
                )
            else:  # azione legacy da notifica precedente all'aggiornamento
                await self.async_snooze(
                    action[len(ACTION_SNOOZE_PREFIX):], None, user_id, False,
                    choice="1h",
                )
        except ReminderError as err:
            _LOGGER.warning("Reminder Hub: azione notifica rifiutata: %s", err)

    # ------------------------------------------------------------ riepilogo
    async def async_summary(self) -> dict[str, Any]:
        """Riepilogo condiviso: solo conteggi, nessun titolo personale."""
        async with self._lock:
            data = await self._loaded()
            now = dt_util.now()
            due_count = sum(
                1 for o in data["occurrences"].values()
                if o.get("status") in OPEN_STATUSES
                and o.get("reminder_id") in data["reminders"]
                and not is_paused(
                    data["reminders"][o["reminder_id"]], now.date()
                )
            )
            upcoming = [
                nxt for reminder in data["reminders"].values()
                if (nxt := effective_next_occurrence(
                    reminder, now, data["occurrences"]
                )) is not None
                and not is_paused(reminder, now.date())
            ]
            maint_statuses = [
                maintenance_status(
                    item, now.date(), self._sensor_reading(item)["value"]
                )
                for item in data["maintenance"]["items"].values()
            ]
            return {
                "due_count": due_count,
                "next_at": min(upcoming).isoformat() if upcoming else None,
                "reminders_count": len(data["reminders"]),
                # Solo conteggi condivisi, nessun nome attività.
                "maintenance_due_count": sum(
                    1 for s in maint_statuses
                    if s["status"] == "due" and not s["snoozed"]
                ),
                "maintenance_check_count": sum(
                    1 for s in maint_statuses if s["status"] == "check"
                ),
                "maintenance_count": len(data["maintenance"]["items"]),
            }

def get_manager(hass: HomeAssistant) -> ReminderHubManager | None:
    return hass.data.get(DOMAIN, {}).get("manager")
