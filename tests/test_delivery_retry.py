"""Test consegna notify: startup gate, retry backoff, niente duplicati.

Home Assistant è simulato con stub minimi: il manager viene importato
senza eseguire l'__init__ dell'integrazione.
"""

import asyncio
import importlib
import sys
import types
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).parents[1]
PKG_DIR = ROOT / "custom_components" / "reminder_hub"
NOW = datetime(2026, 12, 20, 8, 0, tzinfo=timezone.utc)


def _module(name):
    mod = types.ModuleType(name)
    sys.modules[name] = mod
    return mod


def _load_manager_module():
    if "reminder_hub_pkg.manager" in sys.modules:
        return sys.modules["reminder_hub_pkg.manager"]
    ha = _module("homeassistant")
    core = _module("homeassistant.core")
    core.Event = object
    core.HomeAssistant = object
    core.callback = lambda fn: fn
    helpers = _module("homeassistant.helpers")
    event = _module("homeassistant.helpers.event")
    event.async_track_time_interval = lambda hass, cb, interval: (lambda: None)
    start = _module("homeassistant.helpers.start")

    def async_at_started(hass, cb):
        hass.started_cb = cb
        return lambda: setattr(hass, "started_cb", None)

    start.async_at_started = async_at_started
    storage = _module("homeassistant.helpers.storage")

    class Store:
        def __init__(self, hass, version, key):
            self.hass = hass

        async def async_load(self):
            return self.hass.store_data

        async def async_save(self, data):
            self.hass.store_data = data

    storage.Store = Store
    util = _module("homeassistant.util")
    dt = _module("homeassistant.util.dt")
    dt.now = lambda: NOW
    dt.parse_datetime = lambda value: (
        datetime.fromisoformat(value) if value else None
    )
    util.dt = dt
    ha.core = core
    ha.helpers = helpers

    pkg = types.ModuleType("reminder_hub_pkg")
    pkg.__path__ = [str(PKG_DIR)]
    sys.modules["reminder_hub_pkg"] = pkg
    return importlib.import_module("reminder_hub_pkg.manager")


class FakeServices:
    def __init__(self):
        self.available = set()
        self.calls = []

    def has_service(self, domain, service):
        return domain == "notify" and service in self.available

    def async_services(self):
        return {"notify": {name: object() for name in self.available}}

    async def async_call(self, domain, service, data, blocking=False):
        assert blocking is True  # gli errori devono emergere per il retry
        self.calls.append(service)


class FakeBus:
    def async_listen(self, event, cb):
        return lambda: None


class FakeHass:
    def __init__(self):
        self.services = FakeServices()
        self.bus = FakeBus()
        self.store_data = None
        self.started_cb = None
        self.tasks = []

    def async_create_task(self, coro):
        task = asyncio.create_task(coro)
        self.tasks.append(task)
        return task


def _reminder():
    return {
        "reminder_id": "r1",
        "title": "Medicine mattina",
        "message": "Medicine",
        "icon": "💊",
        "enabled": True,
        "visibility": "all",
        "recipients": ["famiglia", "mobile_app_telefono"],
        "require_confirmation": False,
        "allow_snooze": False,
        "auto_delete": "after_send",
        "recurrence": "once",
        "time": "07:30",
    }


def _occurrence():
    return {
        "occurrence_id": "r1@2026-12-20",
        "reminder_id": "r1",
        "scheduled_at": "2026-12-20T07:30:00+00:00",
        "status": "pending",
        "attempts": 0,
        "delivered_recipients": [],
        "delivery_retry_count": 0,
        "next_retry_at": None,
        "last_delivery_error": None,
        "last_notified_at": None,
        "snooze_until": None,
    }


def test_retry_until_complete_without_duplicates_or_early_close():
    manager_mod = _load_manager_module()

    async def scenario():
        hass = FakeHass()
        manager = manager_mod.ReminderHubManager(hass, {})
        reminder = _reminder()
        occ = _occurrence()
        manager._data = {
            "reminders": {"r1": reminder},
            "occurrences": {occ["occurrence_id"]: occ},
            "history": [],
        }

        # Startup/catch-up: nessun servizio notify ancora registrato.
        assert await manager._send(reminder, dict(occ)) == 0
        stored = manager._data["occurrences"][occ["occurrence_id"]]
        assert stored["status"] == "pending"  # non done
        assert stored["attempts"] == 0  # non notificata
        assert stored["last_notified_at"] is None
        assert stored["delivery_retry_count"] == 1
        assert stored["next_retry_at"] == (NOW + timedelta(seconds=30)).isoformat()
        assert "r1" in manager._data["reminders"]  # niente auto-delete
        assert hass.services.calls == []

        # Retry parziale: arriva solo il primo destinatario.
        hass.services.available.add("famiglia")
        assert await manager._send(reminder, dict(stored)) == 1
        stored = manager._data["occurrences"][occ["occurrence_id"]]
        assert stored["delivered_recipients"] == ["famiglia"]
        assert stored["delivery_retry_count"] == 2
        assert stored["next_retry_at"] == (NOW + timedelta(seconds=60)).isoformat()
        assert stored["status"] == "pending" and stored["attempts"] == 0
        assert "r1" in manager._data["reminders"]

        # Retry finale: solo il destinatario mancante, niente duplicato.
        hass.services.available.add("mobile_app_telefono")
        assert await manager._send(reminder, dict(stored)) == 1
        assert hass.services.calls == ["famiglia", "mobile_app_telefono"]
        # Consegna completa: auto-delete dopo invio, storico conservato.
        assert "r1" not in manager._data["reminders"]
        events = [h["event"] for h in manager._data["history"]]
        assert events == [
            "notify_retry_scheduled",
            "notify_retry_scheduled",
            "notified",
            "auto_deleted_after_send",
        ]

    asyncio.run(scenario())


def test_catch_up_waits_for_home_assistant_started():
    manager_mod = _load_manager_module()

    async def scenario():
        hass = FakeHass()
        hass.services.available.update({"famiglia", "mobile_app_telefono"})
        reminder = _reminder()
        reminder["recurrence"] = "daily"
        reminder["auto_delete"] = "none"
        reminder["require_confirmation"] = True
        hass.store_data = {
            "reminders": {"r1": reminder},
            "occurrences": {},
            "history": [],
        }
        manager = manager_mod.ReminderHubManager(hass, {"catch_up_hours": 12})
        await manager.async_start()
        # Prima di "started" il catch-up non deve partire (tick inclusi).
        await manager._process_due()
        assert manager._data["occurrences"] == {}
        assert hass.services.calls == []
        # Avvio completo: ora il catch-up processa l'occorrenza persa.
        assert hass.started_cb is not None
        hass.started_cb(hass)
        await asyncio.gather(*hass.tasks)
        assert len(manager._data["occurrences"]) == 1
        assert hass.services.calls == ["famiglia", "mobile_app_telefono"]
        await manager.async_stop()

    asyncio.run(scenario())


def test_recipient_catalog_group_visibility_and_confirm_only_recipient():
    manager_mod = _load_manager_module()

    class User:
        def __init__(self, user_id, name, admin=False):
            self.id = user_id
            self.name = name
            self.is_admin = admin
            self.is_active = True
            self.system_generated = False

    class Auth:
        async def async_get_users(self):
            return [User("luca", "Luca", True), User("giulia", "Giulia")]

    class States:
        def async_all(self, domain):
            return []

    async def scenario():
        hass = FakeHass()
        hass.auth = Auth()
        hass.states = States()

        class Entry:
            options = {
                "notify_group_enabled": True,
                "notify_group_name": "famiglia",
                "notify_group_services": [
                    "mobile_app_telefono_luca",
                    "mobile_app_telefono_giulia",
                ],
            }

        class ConfigEntries:
            def async_entries(self):
                return [Entry()]

        hass.config_entries = ConfigEntries()
        doorbell = "mobile_app_doorbell_companion_android_abc123"
        hass.services.available.update({
            "mobile_app_telefono_luca", "mobile_app_telefono_giulia",
            "famiglia", "persistent_notification", doorbell,
        })
        manager = manager_mod.ReminderHubManager(hass, {})
        reminder = _reminder()
        reminder.update({
            "owner_id": "luca",
            "recipients": ["mobile_app_telefono_giulia"],
            "require_confirmation": True,
            "allow_snooze": True,
            "auto_delete": "none",
            "recurrence": "daily",
        })
        occ = _occurrence()
        manager._data = {
            "reminders": {"r1": reminder},
            "occurrences": {occ["occurrence_id"]: occ},
            "history": [],
            "recipient_users": {},
            # Vecchio override: non deve riattivare Doorbell Companion.
            "recipient_visibility": {doorbell: True},
        }
        # Telefono Giulia riconosciuto dal nome persona; Luca proprietario
        # e admin ma non destinatario: niente conferma.
        listed = await manager.async_list("luca", True)
        item = listed["reminders"][0]
        assert item["can_manage"] is True and item["is_recipient"] is False
        assert item["can_confirm"] is False
        assert listed["occurrences"] == []  # storico/occorrenze personali
        catalog = {c["id"]: c for c in listed["notify_services"]}
        assert catalog["mobile_app_telefono_giulia"]["user_ids"] == ["giulia"]
        assert catalog["mobile_app_telefono_giulia"]["visible_in_creation"] is True
        assert catalog["famiglia"]["visible_in_creation"] is True
        # Membri Famiglia letti dalla configurazione esistente.
        assert catalog["famiglia"]["user_ids"] == ["luca", "giulia"]
        assert catalog["famiglia"]["member_source"] == "configured"
        assert catalog["persistent_notification"]["visible_in_creation"] is False
        assert catalog[doorbell]["advanced"] is True
        assert catalog[doorbell]["visible_in_creation"] is False
        assert catalog["mobile_app_telefono_giulia"]["advanced"] is False
        try:
            await manager.async_done(occ["occurrence_id"], "luca", True)
            raise AssertionError("proprietario non destinatario doveva fallire")
        except Exception as err:
            assert "solo il destinatario" in str(err)
        # Associazione gruppo + visibilità creazione da admin.
        await manager.async_set_recipient_users(
            "famiglia", ["luca", "giulia"], "luca", True
        )
        await manager.async_set_recipient_visibility(
            "famiglia", False, "luca", True
        )
        doorbell_result = await manager.async_set_recipient_visibility(
            doorbell, True, "luca", True
        )
        assert doorbell_result["recipient"]["advanced"] is True
        assert doorbell_result["recipient"]["visible_in_creation"] is False
        assert doorbell not in manager._data["recipient_visibility"]
        listed = await manager.async_list("giulia", False)
        catalog = {c["id"]: c for c in listed["notify_services"]}
        assert catalog["famiglia"]["user_ids"] == ["luca", "giulia"]
        assert catalog["famiglia"]["visible_in_creation"] is False
        assert listed["reminders"][0]["is_recipient"] is True
        assert len(listed["occurrences"]) == 1
        done = await manager.async_done(occ["occurrence_id"], "giulia", False)
        assert done["status"] == "done" and done["resolved_by"] == "giulia"

    asyncio.run(scenario())
