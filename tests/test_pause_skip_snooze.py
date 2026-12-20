"""Test Pausa / Salta prossima / Rimanda a scelta (manager, HA simulato).

Permessi: solo destinatario effettivo, proprietario/admin/Tutti senza
bypass. Effetto condiviso tra destinatari con attribuzione in storico.
"""

import asyncio
import importlib
import sys
import types
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).parents[1]
PKG_DIR = ROOT / "custom_components" / "reminder_hub"
NOW = datetime(2026, 12, 20, 8, 0, tzinfo=timezone.utc)  # domenica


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
    start.async_at_started = lambda hass, cb: (lambda: None)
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
        self.available = {"famiglia", "mobile_app_telefono_giulia"}
        self.calls = []
        self.payloads = []

    def has_service(self, domain, service):
        return domain == "notify" and service in self.available

    def async_services(self):
        return {"notify": {name: object() for name in self.available}}

    async def async_call(self, domain, service, data, blocking=False):
        assert blocking is True
        self.calls.append(service)
        self.payloads.append(data)


class FakeBus:
    def async_listen(self, event, cb):
        return lambda: None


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


class ConfigEntries:
    def async_entries(self):
        return []


class FakeHass:
    def __init__(self):
        self.services = FakeServices()
        self.bus = FakeBus()
        self.auth = Auth()
        self.states = States()
        self.config_entries = ConfigEntries()
        self.store_data = None

    def async_create_task(self, coro):
        return asyncio.create_task(coro)


def _reminder(**kw):
    reminder = {
        "reminder_id": "r1",
        "title": "Vitamina D",
        "message": "Dare la vitamina D",
        "icon": "💊",
        "enabled": True,
        "visibility": "all",
        "owner_id": "luca",
        "recipients": ["mobile_app_telefono_giulia"],
        "require_confirmation": True,
        "allow_snooze": True,
        "auto_delete": "none",
        "recurrence": "daily",
        "times": ["07:00", "18:30"],
        "time": "07:00",
        "days": [],
        "paused_until": None,
        "paused_by": None,
        "paused_at": None,
        "pause_resumed_at": None,
    }
    reminder.update(kw)
    return reminder


def _occ(occ_id, scheduled, status="pending", **kw):
    occ = {
        "occurrence_id": occ_id,
        "reminder_id": "r1",
        "scheduled_at": scheduled,
        "status": status,
        "attempts": 1,
        "delivered_recipients": [],
        "delivery_retry_count": 0,
        "next_retry_at": None,
        "last_delivery_error": None,
        "last_notified_at": "2026-12-20T07:00:00+00:00",
        "snooze_until": None,
        "resolved_at": None,
        "resolved_by": None,
    }
    occ.update(kw)
    return occ


class Clock:
    """Orologio mutabile sullo stub dt_util condiviso; ripristina dopo."""

    def __init__(self, manager_mod):
        self.mod = manager_mod
        self.original = manager_mod.dt_util.now
        self.now = NOW
        manager_mod.dt_util.now = lambda: self.now

    def set(self, when):
        self.now = when

    def restore(self):
        self.mod.dt_util.now = self.original


def _manager(manager_mod, reminder, occurrences=None, recipient_users=None):
    hass = FakeHass()
    manager = manager_mod.ReminderHubManager(hass, {})
    manager._data = {
        "reminders": {reminder["reminder_id"]: reminder},
        "occurrences": occurrences or {},
        "history": [],
        "recipient_users": recipient_users or {},
        "recipient_visibility": {},
    }
    manager._started = True
    manager._last_tick = NOW - timedelta(minutes=5)
    return hass, manager


async def _assert_rejected(coro, fragment="solo il destinatario"):
    try:
        await coro
    except Exception as err:  # ReminderError
        assert fragment in str(err), err
    else:
        raise AssertionError("doveva essere rifiutata")


def test_permissions_only_effective_recipient():
    manager_mod = _load_manager_module()
    clock = Clock(manager_mod)

    async def scenario():
        reminder = _reminder()
        occ = _occ("o1", "2026-12-20T07:00:00+00:00")
        hass, manager = _manager(manager_mod, reminder, {"o1": occ})
        # Luca: proprietario + admin + Tutti, ma non destinatario.
        await _assert_rejected(manager.async_snooze("o1", None, "luca", True, choice="10m"))
        await _assert_rejected(manager.async_skip_next("r1", "luca", True))
        await _assert_rejected(manager.async_pause("r1", "2026-12-27", "luca", True))
        await _assert_rejected(manager.async_resume("r1", "luca", True))
        # Giulia destinataria: rimanda a scelta + annulla dal toast.
        snoozed = await manager.async_snooze("o1", None, "giulia", False, choice="10m")
        assert snoozed["snooze_until"] == (NOW + timedelta(minutes=10)).isoformat()
        undone = await manager.async_unsnooze("o1", "giulia", False)
        assert undone["status"] == "pending" and undone["snooze_until"] is None
        snoozed = await manager.async_snooze("o1", None, "giulia", False, choice="1h")
        assert snoozed["snooze_until"] == (NOW + timedelta(hours=1)).isoformat()
        # Salta prossima: prima non risolta = quella da fare 07:00.
        listed = await manager.async_list("giulia", False)
        target = listed["reminders"][0]["skip_target"]
        assert target["scheduled_at"] == "2026-12-20T07:00:00+00:00"
        assert target["following_at"] == "2026-12-20T18:30:00+00:00"
        # Conferma con data diversa: rifiutata, niente salto a sorpresa.
        await _assert_rejected(
            manager.async_skip_next(
                "r1", "giulia", False,
                expected_at="2026-12-20T18:30:00+00:00",
            ),
            "è cambiata",
        )
        skipped = await manager.async_skip_next(
            "r1", "giulia", False, expected_at=target["scheduled_at"]
        )
        assert skipped["status"] == "skipped" and skipped["resolved_by"] == "giulia"
        # Ora passata: salto non annullabile.
        await _assert_rejected(
            manager.async_unskip("o1", "giulia", False), "non più annullabile"
        )
        history = (await manager.async_list("giulia", False))["history"]
        assert history[0]["event"] == "skipped"
        assert history[0]["by_name"] == "Giulia"

    try:
        asyncio.run(scenario())
    finally:
        clock.restore()


def test_skip_future_unskip_and_scheduler_never_sends_skipped():
    manager_mod = _load_manager_module()
    clock = Clock(manager_mod)

    async def scenario():
        reminder = _reminder(times=["09:00"], time="09:00")
        hass, manager = _manager(manager_mod, reminder)
        # Nessuna da fare: salta la prossima futura (oggi 09:00).
        skipped = await manager.async_skip_next("r1", "giulia", False)
        assert skipped["scheduled_at"] == "2026-12-20T09:00:00+00:00"
        listed = await manager.async_list("giulia", False)
        item = listed["reminders"][0]
        assert item["next_at"] == "2026-12-21T09:00:00+00:00"  # non la saltata
        assert item["skipped_next"]["scheduled_at"] == skipped["scheduled_at"]
        assert item["skipped_next"]["by_name"] == "Giulia"
        assert item["skip_target"] is None  # niente salti impilati
        # Gestione (Luca non destinatario): sola lettura, nessun id azione.
        manage_item = (await manager.async_list("luca", True))["reminders"][0]
        assert manage_item["skipped_next"]["occurrence_id"] is None
        assert manage_item["skip_target"] is None
        # Annulla salto finché futura: l'occorrenza torna regolare.
        await manager.async_unskip(skipped["occurrence_id"], "giulia", False)
        assert manager._data["occurrences"] == {}
        # Salta di nuovo e lascia passare l'ora: nessuna notifica.
        skipped = await manager.async_skip_next("r1", "giulia", False)
        clock.set(datetime(2026, 12, 20, 9, 1, tzinfo=timezone.utc))
        manager._last_tick = datetime(2026, 12, 20, 8, 55, tzinfo=timezone.utc)
        await manager._process_due()
        assert hass.services.calls == []
        stored = manager._data["occurrences"][skipped["occurrence_id"]]
        assert stored["status"] == "skipped"

    try:
        asyncio.run(scenario())
    finally:
        clock.restore()


def test_pause_closes_due_shared_effect_and_auto_resume():
    manager_mod = _load_manager_module()
    clock = Clock(manager_mod)

    async def scenario():
        # Destinatari condivisi via gruppo associato a entrambi.
        reminder = _reminder(recipients=["famiglia"])
        occ = _occ("o1", "2026-12-20T07:00:00+00:00")
        hass, manager = _manager(
            manager_mod, reminder, {"o1": occ},
            recipient_users={"famiglia": ["luca", "giulia"]},
        )
        await manager.async_pause("r1", "2026-12-27", "giulia", False)
        stored_occ = manager._data["occurrences"]["o1"]
        assert stored_occ["status"] == "skipped"  # da fare chiusa saltata
        assert stored_occ["resolved_by"] == "giulia"
        for user_id, is_admin in (("luca", True), ("giulia", False)):
            item = (await manager.async_list(user_id, is_admin))["reminders"][0]
            assert item["is_paused"] is True
            assert item["paused_until"] == "2026-12-27"
            assert item["paused_by_name"] == "Giulia"
            assert item["resume_at"] == "2026-12-28T07:00:00+00:00"
            assert item["next_at"] == item["resume_at"]
            assert item["skip_target"] is None
        summary = await manager.async_summary()
        assert summary["due_count"] == 0
        assert summary["next_at"] is None  # in pausa: non "prossimo" in Home
        # Durante la pausa lo scheduler non crea né invia occorrenze.
        clock.set(datetime(2026, 12, 21, 7, 1, tzinfo=timezone.utc))
        manager._last_tick = datetime(2026, 12, 21, 6, 55, tzinfo=timezone.utc)
        await manager._process_due()
        assert hass.services.calls == []
        assert set(manager._data["occurrences"]) == {"o1"}
        # Cambia periodo (altro destinatario) e poi Riprendi ora.
        await manager.async_pause("r1", "2026-12-23", "luca", True)
        item = (await manager.async_list("luca", True))["reminders"][0]
        assert item["paused_until"] == "2026-12-23"
        assert item["resume_at"] == "2026-12-24T07:00:00+00:00"
        await manager.async_resume("r1", "luca", True)
        item = (await manager.async_list("luca", True))["reminders"][0]
        assert item["is_paused"] is False
        # Occorrenze del periodo in pausa non recuperate al catch-up:
        # finestra che copre il 21/12 07:00 già passato in pausa.
        clock.set(datetime(2026, 12, 21, 8, 0, tzinfo=timezone.utc))
        manager._last_tick = datetime(2026, 12, 20, 18, 0, tzinfo=timezone.utc)
        await manager._process_due()
        assert hass.services.calls == []
        events = [h["event"] for h in manager._data["history"]]
        assert events == ["skipped", "paused", "paused", "resumed"]

    try:
        asyncio.run(scenario())
    finally:
        clock.restore()


def test_pause_auto_resume_day_after_included_date():
    manager_mod = _load_manager_module()
    clock = Clock(manager_mod)

    async def scenario():
        reminder = _reminder(times=["09:00"], time="09:00")
        hass, manager = _manager(manager_mod, reminder)
        await manager.async_pause("r1", "2026-12-21", "giulia", False)
        # 22/12: ripresa automatica, occorrenza regolare notificata;
        # quella del 21 (in pausa) non viene recuperata.
        clock.set(datetime(2026, 12, 22, 9, 1, tzinfo=timezone.utc))
        manager._last_tick = datetime(2026, 12, 21, 8, 0, tzinfo=timezone.utc)
        await manager._process_due()
        assert hass.services.calls == ["mobile_app_telefono_giulia"]
        scheduled = sorted(
            o["scheduled_at"] for o in manager._data["occurrences"].values()
        )
        assert scheduled == ["2026-12-22T09:00:00+00:00"]
        item = (await manager.async_list("giulia", False))["reminders"][0]
        assert item["is_paused"] is False

    try:
        asyncio.run(scenario())
    finally:
        clock.restore()


def test_snooze_tomorrow_merges_with_next_occurrence():
    manager_mod = _load_manager_module()
    clock = Clock(manager_mod)

    async def scenario():
        reminder = _reminder(times=["07:30"], time="07:30")
        occ = _occ("o1", "2026-12-20T07:30:00+00:00")
        hass, manager = _manager(manager_mod, reminder, {"o1": occ})
        snoozed = await manager.async_snooze(
            "o1", None, "giulia", False, choice="tomorrow"
        )
        assert snoozed["snooze_until"] == "2026-12-21T07:30:00+00:00"
        # Domani alla stessa ora: una sola occorrenza da fare, una
        # sola notifica con azioni Fatto / +10 / +1 ora.
        clock.set(datetime(2026, 12, 21, 7, 31, tzinfo=timezone.utc))
        manager._last_tick = datetime(2026, 12, 21, 7, 0, tzinfo=timezone.utc)
        await manager._process_due()
        assert set(manager._data["occurrences"]) == {"o1"}
        assert manager._data["occurrences"]["o1"]["status"] == "pending"
        assert hass.services.calls == ["mobile_app_telefono_giulia"]
        actions = hass.services.payloads[-1]["data"]["actions"]
        assert [a["title"] for a in actions] == [
            "Fatto", "Rimanda 10 min", "Rimanda 1 ora",
        ]

    try:
        asyncio.run(scenario())
    finally:
        clock.restore()


def test_once_cannot_skip_but_can_pause():
    manager_mod = _load_manager_module()
    clock = Clock(manager_mod)

    async def scenario():
        reminder = _reminder(
            recurrence="once", once_date="2026-12-25",
            times=["10:00"], time="10:00",
        )
        hass, manager = _manager(manager_mod, reminder)
        item = (await manager.async_list("giulia", False))["reminders"][0]
        assert item["skip_target"] is None  # nascosto una tantum
        await _assert_rejected(
            manager.async_skip_next("r1", "giulia", False), "una tantum"
        )
        await manager.async_pause("r1", "2026-12-27", "giulia", False)
        item = (await manager.async_list("giulia", False))["reminders"][0]
        assert item["is_paused"] is True
        assert item["resume_at"] is None  # data una tantum dentro la pausa

    try:
        asyncio.run(scenario())
    finally:
        clock.restore()
