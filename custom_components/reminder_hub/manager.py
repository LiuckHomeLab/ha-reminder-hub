"""Manager Reminder Hub: store, scheduler, notifiche, azioni Fatto/Rimanda.

Regole:
- nessun destinatario di default: senza destinatari il promemoria resta
  visibile in pannello/card ma non invia notifiche (stato dichiarato);
- catch-up dopo spegnimento HA: solo occorrenze delle ultime
  ``catch_up_hours`` (default 12), le più vecchie finiscono in storico
  come "missed" senza tempesta di notifiche;
- month_end: un "Fatto" copre tutto il mese (group_key);
- insistenza solo se conferma richiesta e non confermato.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import timedelta
from typing import Any, Callable

from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import (
    ACTION_DONE_PREFIX,
    ACTION_SNOOZE_PREFIX,
    DOMAIN,
    STORAGE_KEY,
    STORAGE_VERSION,
)
from .reminders import (
    MAX_HISTORY,
    MAX_REMINDERS,
    ReminderError,
    can_confirm,
    can_delete,
    can_edit,
    can_view,
    examples,
    group_key,
    next_occurrence,
    normalize_reminder,
    occurrence_id,
    occurrences_between,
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
        self._last_tick = None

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
        await self._process_due()

    async def async_stop(self) -> None:
        if self._unsub_tick:
            self._unsub_tick()
            self._unsub_tick = None
        if self._unsub_action:
            self._unsub_action()
            self._unsub_action = None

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
        if self._data is None:
            raw = await self._store.async_load()
            data = raw if isinstance(raw, dict) else {}
            self._data = {
                "reminders": data.get("reminders") if isinstance(data.get("reminders"), dict) else {},
                "occurrences": data.get("occurrences") if isinstance(data.get("occurrences"), dict) else {},
                "history": data.get("history") if isinstance(data.get("history"), list) else [],
            }
        return self._data

    async def _save(self) -> None:
        assert self._data is not None
        self._data["history"] = self._data["history"][-MAX_HISTORY:]
        await self._store.async_save(self._data)

    def _log(self, data: dict, event: str, reminder: dict, occ: dict | None, user_id=None) -> None:
        data["history"].append({
            "at": _now_iso(),
            "event": event,
            "reminder_id": reminder.get("reminder_id"),
            "title": reminder.get("title"),
            "occurrence_id": (occ or {}).get("occurrence_id"),
            "scheduled_at": (occ or {}).get("scheduled_at"),
            "by": user_id,
        })

    # ------------------------------------------------------------ CRUD
    async def async_list(self, user_id: str | None, is_admin: bool) -> dict[str, Any]:
        async with self._lock:
            data = await self._loaded()
            now = dt_util.now()
            reminders = []
            for reminder in data["reminders"].values():
                if not can_view(reminder, user_id):
                    continue
                item = dict(reminder)
                nxt = next_occurrence(reminder, now)
                item["next_at"] = nxt.isoformat() if nxt else None
                item["can_edit"] = can_edit(reminder, user_id, is_admin)
                item["can_confirm"] = can_confirm(reminder, user_id)
                item["can_delete"] = can_delete(reminder, user_id, is_admin)
                reminders.append(item)
            visible_ids = {r["reminder_id"] for r in reminders}
            occurrences = [
                dict(o) for o in data["occurrences"].values()
                if o.get("reminder_id") in visible_ids
            ]
            occurrences.sort(key=lambda o: o.get("scheduled_at") or "")
            history = [
                h for h in data["history"] if h.get("reminder_id") in visible_ids
            ][-100:]
            return {
                "reminders": sorted(reminders, key=lambda r: (r.get("time") or "", r.get("title") or "")),
                "occurrences": occurrences,
                "history": list(reversed(history)),
                "notify_services": self.notify_services(),
                "examples": examples(),
                "now": now.isoformat(),
            }

    def notify_services(self) -> list[str]:
        services = self.hass.services.async_services().get("notify", {})
        return sorted(services.keys())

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

    async def async_import_example(self, key: str, user_id: str | None) -> dict:
        for example in examples():
            if example["key"] == key:
                payload = {k: v for k, v in example.items() if k != "key"}
                payload["recipients"] = []  # da scegliere: nessun default
                return await self.async_save(payload, user_id, False)
        raise ReminderError("esempio non trovato")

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
            if reminder and not trusted_action and not can_confirm(reminder, user_id):
                raise ReminderError("non autorizzato a confermare questo promemoria")
            occ["status"] = status
            occ["resolved_at"] = _now_iso()
            occ["resolved_by"] = user_id
            self._log(data, status, reminder, occ, user_id)
            if status == "done" and reminder.get("auto_delete") == "after_done":
                self._auto_delete_locked(data, reminder, occ, "after_done")
            await self._save()
            result = dict(occ)
        self._notify_listeners()
        return result

    async def async_snooze(self, occ_id: str, minutes: int | None, user_id, is_admin, trusted_action: bool = False) -> dict:
        async with self._lock:
            data = await self._loaded()
            occ = data["occurrences"].get(occ_id)
            if occ is None:
                raise ReminderError("occorrenza non trovata")
            reminder = data["reminders"].get(occ["reminder_id"], {})
            if reminder and not trusted_action and not can_confirm(reminder, user_id):
                raise ReminderError("non autorizzato a confermare questo promemoria")
            if not reminder.get("allow_snooze", True):
                raise ReminderError("rimanda non consentito per questo promemoria")
            delay = int(minutes or reminder.get("snooze_minutes", 60))
            delay = max(5, min(delay, 1440))
            occ["status"] = "snoozed"
            occ["snooze_until"] = (dt_util.now() + timedelta(minutes=delay)).isoformat()
            self._log(data, "snoozed", reminder, occ, user_id)
            await self._save()
            result = dict(occ)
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

    # ------------------------------------------------------------ scheduler
    @callback
    def _tick(self, _now) -> None:
        self.hass.async_create_task(self._process_due())

    async def _process_due(self) -> None:
        now = dt_util.now()
        start = self._last_tick or (now - timedelta(hours=12))
        self._last_tick = now
        to_send: list[tuple[dict, dict]] = []
        changed = False
        async with self._lock:
            data = await self._loaded()
            for reminder in list(data["reminders"].values()):
                if not reminder.get("enabled", True):
                    continue
                for when in occurrences_between(reminder, start, now):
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
                            if existing["status"] == "snoozed":
                                existing["status"] = "pending"
                                existing["snooze_until"] = None
                            to_send.append((dict(reminder), dict(existing)))
                            changed = True
                        continue
                    occ = {
                        "occurrence_id": occ_id,
                        "reminder_id": reminder["reminder_id"],
                        "group_key": group_key(reminder, when),
                        "scheduled_at": when.isoformat(),
                        "status": "pending",
                        "attempts": 0,
                        "last_notified_at": None,
                        "snooze_until": None,
                        "resolved_at": None,
                        "resolved_by": None,
                    }
                    data["occurrences"][occ_id] = occ
                    self._log(data, "due", reminder, occ)
                    to_send.append((dict(reminder), dict(occ)))
                    changed = True
            # Rimanda scaduti e insistenza.
            for occ in list(data["occurrences"].values()):
                if occ.get("status") not in OPEN_STATUSES:
                    continue
                reminder = data["reminders"].get(occ["reminder_id"])
                if not reminder or not reminder.get("enabled", True):
                    continue
                if occ["status"] == "snoozed" and occ.get("snooze_until"):
                    if dt_util.parse_datetime(occ["snooze_until"]) <= now:
                        occ["status"] = "pending"
                        occ["snooze_until"] = None
                        occ["attempts"] = 0
                        to_send.append((dict(reminder), dict(occ)))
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
                        to_send.append((dict(reminder), dict(occ)))
                        changed = True
            # Pulizia occorrenze risolte vecchie (>60 giorni).
            cutoff = now - timedelta(days=60)
            data["occurrences"] = {
                k: v for k, v in data["occurrences"].items()
                if v.get("status") in OPEN_STATUSES
                or (dt_util.parse_datetime(v.get("scheduled_at") or "") or now) > cutoff
            }
            if changed:
                await self._save()
        for reminder, occ in to_send:
            await self._send(reminder, occ)
        if to_send or changed:
            self._notify_listeners()

    async def _send(self, reminder: dict, occ: dict, test: bool = False) -> int:
        recipients = reminder.get("recipients") or []
        if not recipients:
            _LOGGER.debug(
                "Reminder Hub: %s senza destinatari, nessuna notifica",
                reminder.get("title"),
            )
            if not test:
                await self._mark_notified(occ, sent=0)
            return 0
        actions = []
        if reminder.get("require_confirmation") and not test:
            actions.append({
                "action": f"{ACTION_DONE_PREFIX}{occ['occurrence_id']}",
                "title": "Fatto",
            })
        if reminder.get("allow_snooze") and not test:
            actions.append({
                "action": f"{ACTION_SNOOZE_PREFIX}{occ['occurrence_id']}",
                "title": f"Rimanda {reminder.get('snooze_minutes', 60)} min",
            })
        title = f"{reminder.get('icon', '🔔')} {reminder.get('title', 'Promemoria')}"
        if test:
            title = f"[Prova] {title}"
        message = reminder.get("message") or reminder.get("title") or "Promemoria"
        sent = 0
        for service in recipients:
            if not self.hass.services.has_service("notify", service):
                _LOGGER.warning("Reminder Hub: notify.%s non esiste", service)
                continue
            data: dict[str, Any] = {
                "tag": f"reminder_hub_{occ['occurrence_id']}",
                "clickAction": "/reminder-hub",
            }
            if actions:
                data["actions"] = actions
            try:
                await self.hass.services.async_call(
                    "notify", service,
                    {"title": title, "message": message, "data": data},
                    blocking=False,
                )
                sent += 1
            except Exception:  # noqa: BLE001
                _LOGGER.exception("Reminder Hub: invio a notify.%s fallito", service)
        if not test:
            await self._mark_notified(occ, sent=sent)
        return sent

    async def _mark_notified(self, occ: dict, sent: int) -> None:
        async with self._lock:
            data = await self._loaded()
            stored = data["occurrences"].get(occ["occurrence_id"])
            if stored is None:
                return
            stored["attempts"] = int(stored.get("attempts", 0)) + 1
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
        user_id = event.context.user_id if event.context else None
        # Senza user_id l'azione arriva dal dispositivo che ha ricevuto la
        # notifica (destinatario scelto): fidata. Con user_id si applicano
        # i permessi di conferma (privato/tutti).
        trusted = user_id is None
        if action.startswith(ACTION_DONE_PREFIX):
            occ_id = action[len(ACTION_DONE_PREFIX):]
            self.hass.async_create_task(
                self._resolve(occ_id, "done", user_id, False, trusted_action=trusted)
            )
        elif action.startswith(ACTION_SNOOZE_PREFIX):
            occ_id = action[len(ACTION_SNOOZE_PREFIX):]
            self.hass.async_create_task(
                self.async_snooze(occ_id, None, user_id, False, trusted_action=trusted)
            )

    # ------------------------------------------------------------ riepilogo
    async def async_summary(self) -> dict[str, Any]:
        async with self._lock:
            data = await self._loaded()
            now = dt_util.now()
            open_occs = [
                o for o in data["occurrences"].values()
                if o.get("status") in OPEN_STATUSES
            ]
            upcoming = []
            for reminder in data["reminders"].values():
                if reminder.get("visibility") != "all":
                    continue  # entità condivise: solo visibilità "tutti"
                nxt = next_occurrence(reminder, now)
                if nxt:
                    upcoming.append((nxt, reminder))
            upcoming.sort(key=lambda pair: pair[0])
            next_item = None
            if upcoming:
                when, reminder = upcoming[0]
                next_item = {
                    "title": reminder["title"],
                    "icon": reminder.get("icon"),
                    "at": when.isoformat(),
                    "reminder_id": reminder["reminder_id"],
                }
            due = []
            for occ in open_occs:
                reminder = data["reminders"].get(occ["reminder_id"], {})
                if reminder.get("visibility") != "all":
                    continue
                due.append({
                    "occurrence_id": occ["occurrence_id"],
                    "title": reminder.get("title"),
                    "icon": reminder.get("icon"),
                    "scheduled_at": occ.get("scheduled_at"),
                    "status": occ.get("status"),
                })
            return {
                "due_count": len(due),
                "due": sorted(due, key=lambda d: d.get("scheduled_at") or ""),
                "next": next_item,
                "reminders_count": len(data["reminders"]),
            }


def get_manager(hass: HomeAssistant) -> ReminderHubManager | None:
    return hass.data.get(DOMAIN, {}).get("manager")
