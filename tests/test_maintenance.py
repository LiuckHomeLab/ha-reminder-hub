"""Test Manutenzioni: logica pura + manager (HA simulato).

Scadenze/intervallo, preavviso, soglia sensore, Fatto/Rimanda/Pausa,
permessi (solo destinatario agisce; privato solo proprietario),
migrazione store vecchio e notifiche solo quando dovute.
"""

import asyncio
import importlib
import sys
import types
from datetime import date, datetime, timezone
from pathlib import Path

ROOT = Path(__file__).parents[1]
PKG_DIR = ROOT / "custom_components" / "reminder_hub"
TODAY = date(2026, 12, 23)


def _module(name):
    mod = types.ModuleType(name)
    sys.modules[name] = mod
    return mod


class _Clock:
    now = datetime(2026, 12, 23, 10, 0, tzinfo=timezone.utc)


def _load():
    if "reminder_hub_pkg.manager" in sys.modules:
        manager = sys.modules["reminder_hub_pkg.manager"]
        maintenance = sys.modules["reminder_hub_pkg.maintenance"]
        return manager, maintenance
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
    dt.now = lambda: _Clock.now
    dt.parse_datetime = lambda value: (
        datetime.fromisoformat(value) if value else None
    )
    util.dt = dt
    ha.core, ha.helpers, ha.util = core, helpers, util
    pkg = types.ModuleType("reminder_hub_pkg")
    pkg.__path__ = [str(PKG_DIR)]
    sys.modules["reminder_hub_pkg"] = pkg
    maintenance = importlib.import_module("reminder_hub_pkg.maintenance")
    manager = importlib.import_module("reminder_hub_pkg.manager")
    return manager, maintenance


manager_mod, maint = _load()
ReminderError = maint.ReminderError


def make(**kw):
    payload = {"name": "Sale", "category": "acqua", "interval_days": 90,
               "last_done_date": "2026-10-01", "recipients": ["famiglia"]}
    payload.update(kw)
    return maint.normalize_maintenance(
        payload, user_id="luca", now_iso="2026-12-23T10:00:00", today=TODAY
    )


# ------------------------------------------------------------ logica pura

def test_interval_derives_next_due():
    item = make()
    assert item["next_due_date"] == "2026-12-30"  # 1 ott + 90 giorni
    assert item["icon"] == "💧"
    status = maint.maintenance_status(item, TODAY)
    assert status["status"] == "ok" and status["days_left"] == 7


def test_upcoming_due_and_lead_alert():
    item = make(lead_days=7)
    status = maint.maintenance_status(item, TODAY)
    assert status["status"] == "upcoming"
    assert maint.alert_key(item, status, TODAY) == "lead:2026-12-30"
    due_day = date(2026, 12, 30)
    status = maint.maintenance_status(item, due_day)
    assert status["status"] == "due" and status["reason"] == "date"
    assert maint.alert_key(item, status, due_day) == "due:2026-12-30"
    late = maint.maintenance_status(item, date(2027, 1, 5))
    assert late["status"] == "due" and late["days_left"] == -6


def test_validation_requires_criterion():
    for payload in (
        {"name": "X"},
        {"name": "X", "interval_days": 30},  # senza ultima/scadenza
        {"name": "X", "sensor_entity_id": "sensor.sale"},  # senza soglia
        {"name": "X", "sensor_entity_id": "non valido", "sensor_threshold": 1},
        {"name": "", "next_due_date": "2027-01-01"},
        {"name": "X", "category": "boh", "next_due_date": "2027-01-01"},
    ):
        try:
            maint.normalize_maintenance(payload, user_id="luca", today=TODAY)
        except ReminderError:
            pass
        else:
            raise AssertionError(f"payload accettato: {payload}")
    # Solo sensore con soglia è valido.
    item = maint.normalize_maintenance(
        {"name": "Batteria", "sensor_entity_id": "sensor.batt",
         "sensor_threshold": 20},
        user_id="luca", today=TODAY,
    )
    assert item["next_due_date"] is None


def test_sensor_threshold_and_check():
    item = make(interval_days=None, last_done_date=None, next_due_date=None,
                sensor_entity_id="sensor.sale", sensor_threshold=20)
    assert maint.maintenance_status(item, TODAY, 50.0)["status"] == "ok"
    breached = maint.maintenance_status(item, TODAY, 10.0)
    assert breached["status"] == "due" and breached["reason"] == "sensor"
    assert maint.alert_key(item, breached, TODAY) == "sensor:start"
    unknown = maint.maintenance_status(item, TODAY, None)
    assert unknown["status"] == "check" and unknown["sensor_warning"]
    assert maint.alert_key(item, unknown, TODAY) is None
    # Sopra soglia.
    item2 = make(interval_days=None, last_done_date=None, next_due_date=None,
                 sensor_entity_id="sensor.temp", sensor_operator="above",
                 sensor_threshold=30)
    assert maint.maintenance_status(item2, TODAY, 31.0)["status"] == "due"
    assert maint.maintenance_status(item2, TODAY, 30.0)["status"] == "ok"
    assert maint.parse_sensor_value("unavailable") is None
    assert maint.parse_sensor_value("12,5") == 12.5


def test_done_snooze_pause_pure():
    item = make(next_due_date="2026-12-23", lead_days=0)
    done = maint.apply_done(item, TODAY, "2026-12-23T10:00:00", "giulia")
    assert done["last_done_date"] == "2026-12-23"
    assert done["next_due_date"] == "2027-03-23"  # oggi + 90
    assert done["notified_keys"] == [] and done["snooze_until"] is None
    # Data fissa senza intervallo: completata.
    fixed = make(interval_days=None, last_done_date=None,
                 next_due_date="2026-12-23")
    done_fixed = maint.apply_done(fixed, TODAY, "x", "luca")
    assert done_fixed["next_due_date"] is None
    assert maint.maintenance_status(done_fixed, TODAY)["completed"]
    # Rimanda: allarme sospeso, scadenza invariata.
    snoozed = maint.apply_snooze(item, "7d", TODAY, "luca")
    assert snoozed["snooze_until"] == "2026-12-30"
    status = maint.maintenance_status(snoozed, TODAY)
    assert status["snoozed"] and maint.alert_key(snoozed, status, TODAY) is None
    after = maint.maintenance_status(snoozed, date(2026, 12, 30))
    assert not after["snoozed"]
    assert maint.alert_key(snoozed, after, date(2026, 12, 30)) == "due:2026-12-23"
    # Pausa: niente allarmi finché non riprende.
    paused = maint.apply_pause(item, "x", "luca")
    status = maint.maintenance_status(paused, TODAY)
    assert status["status"] == "paused"
    assert maint.alert_key(paused, status, TODAY) is None
    resumed = maint.apply_resume(paused)
    assert maint.maintenance_status(resumed, TODAY)["status"] == "due"


def test_done_disarms_sensor_until_recovery():
    item = make(interval_days=None, last_done_date=None, next_due_date=None,
                sensor_entity_id="sensor.sale", sensor_threshold=20)
    done = maint.apply_done(item, TODAY, "x", "luca")
    assert done["sensor_armed"] is False
    status = maint.maintenance_status(done, TODAY, 10.0)
    assert status["status"] == "due"  # visibile, ma niente nuovo allarme
    assert maint.alert_key(done, status, TODAY) is None


def test_permissions_pure():
    catalog = {"famiglia": {"user_ids": ["luca", "giulia"]}}
    private = make(visibility="private")
    assert maint.maintenance_can_manage_view(private, "luca")
    assert not maint.maintenance_can_manage_view(private, "giulia")
    assert not maint.maintenance_can_edit(private, "giulia", True)  # admin no
    public = make(visibility="all")
    assert maint.maintenance_can_manage_view(public, "giulia")
    assert maint.maintenance_can_edit(public, "giulia", True)
    assert not maint.maintenance_can_edit(public, "giulia", False)
    # Agisce solo il destinatario effettivo.
    assert maint.maintenance_can_act(public, "giulia", catalog)
    assert not maint.maintenance_can_act(public, "estraneo", catalog)
    assert not maint.maintenance_can_act(public, None, catalog)


def test_store_migration_safe():
    assert maint.migrate_maintenance_store(None) == {"schema": 1, "items": {}}
    assert maint.migrate_maintenance_store("corrotto")["items"] == {}
    future = {"schema": 99, "items": {"a": {"maintenance_id": "a", "name": "X"}}}
    assert maint.migrate_maintenance_store(future)["items"] == {}
    mixed = {"schema": 1, "items": {
        "a": {"maintenance_id": "a", "name": "Sale"},
        "b": "rotto",
        "c": {"name": "senza id"},
    }}
    migrated = maint.migrate_maintenance_store(mixed)
    assert list(migrated["items"]) == ["a"]


# ------------------------------------------------------------ manager

class FakeServices:
    def __init__(self):
        self.available = {"famiglia"}
        self.calls = []

    def has_service(self, domain, service):
        return domain == "notify" and service in self.available

    def async_services(self):
        return {"notify": {name: object() for name in self.available}}

    async def async_call(self, domain, service, data, blocking=False):
        assert blocking is True
        self.calls.append((service, data))


class FakeBus:
    def async_listen(self, event, cb):
        return lambda: None


class User:
    def __init__(self, user_id, name, admin=False):
        self.id, self.name, self.is_admin = user_id, name, admin
        self.is_active, self.system_generated = True, False


class Auth:
    async def async_get_users(self):
        return [User("luca", "Luca", True), User("giulia", "Giulia")]


class FakeState:
    def __init__(self, entity_id, state, attrs=None):
        self.entity_id, self.state = entity_id, state
        self.attributes = attrs or {}


class States:
    def __init__(self):
        self.by_id = {}

    def async_all(self, domain):
        return []

    def get(self, entity_id):
        return self.by_id.get(entity_id)


class ConfigEntries:
    def async_entries(self):
        return []


class FakeHass:
    def __init__(self, store_data=None):
        self.services = FakeServices()
        self.bus = FakeBus()
        self.auth = Auth()
        self.states = States()
        self.config_entries = ConfigEntries()
        self.store_data = store_data

    def async_create_task(self, coro):
        return asyncio.create_task(coro)


def _manager(hass):
    manager = manager_mod.ReminderHubManager(hass, {})
    manager._started = True
    return manager


def _seed_store():
    # Store vecchio senza sezione manutenzioni + associazione famiglia.
    return {
        "reminders": {}, "occurrences": {}, "history": [],
        "recipient_users": {"famiglia": ["luca", "giulia"]},
        "recipient_visibility": {},
    }



def _run_with_clock(coro_fn):
    """Manager condiviso con altri test: orologio nostro, poi ripristino."""
    original = manager_mod.dt_util.now
    manager_mod.dt_util.now = lambda: _Clock.now
    try:
        asyncio.run(coro_fn())
    finally:
        manager_mod.dt_util.now = original

def test_manager_crud_permissions_and_done():
    async def run():
        _Clock.now = datetime(2026, 12, 23, 10, 0, tzinfo=timezone.utc)
        hass = FakeHass(_seed_store())
        manager = _manager(hass)
        record = await manager.async_maintenance_save(
            {"name": "Sale addolcitore", "category": "acqua",
             "interval_days": 90, "last_done_date": "2026-09-24",
             "lead_days": 7, "recipients": ["famiglia"],
             "visibility": "all", "notes": "Sacco in cantina"},
            "luca", True,
        )
        item_id = record["maintenance_id"]
        assert record["next_due_date"] == "2026-12-23"  # scaduta oggi
        # Giulia (destinataria) la vede e può segnarla fatta.
        listing = await manager.async_list("giulia", False)
        assert len(listing["maintenance"]) == 1
        entry = listing["maintenance"][0]
        assert entry["status"] == "due" and entry["can_act"]
        assert entry["recipient_people"]
        # Estraneo non destinatario: niente Fatto.
        try:
            await manager.async_maintenance_done(item_id, "estraneo", False)
        except ReminderError:
            pass
        else:
            raise AssertionError("estraneo ha segnato fatto")
        done = await manager.async_maintenance_done(item_id, "giulia", False)
        assert done["last_done_date"] == "2026-12-23"
        assert done["next_due_date"] == "2027-03-23"
        assert [h["event"] for h in done["history"]] == ["created", "done"]
        # Privata: Giulia non la vede in elenco, Luca sì.
        private = await manager.async_maintenance_save(
            {"name": "Privata", "next_due_date": "2027-01-01",
             "recipients": ["famiglia"], "visibility": "private"},
            "luca", True,
        )
        giulia_list = await manager.async_list("giulia", False)
        privata = [m for m in giulia_list["maintenance"] if m["name"] == "Privata"]
        # Come i promemoria: la destinataria la vede per agire, ma non
        # la gestisce/modifica (privata del proprietario).
        assert len(privata) == 1
        assert privata[0]["can_act"] and not privata[0]["can_manage"]
        assert not privata[0]["can_edit"]
        luca_list = await manager.async_list("luca", True)
        assert "Privata" in [m["name"] for m in luca_list["maintenance"]]
        # Modifica privata altrui vietata anche ad admin non proprietario.
        try:
            await manager.async_maintenance_save(
                {"maintenance_id": private["maintenance_id"], "name": "X",
                 "next_due_date": "2027-01-01"},
                "giulia", True,
            )
        except ReminderError:
            pass
        else:
            raise AssertionError("admin ha modificato privata altrui")
        # Rimanda e pausa da destinatario.
        snoozed = await manager.async_maintenance_snooze(item_id, "7d", "luca", True)
        assert snoozed["snooze_until"] == "2026-12-30"
        paused = await manager.async_maintenance_pause(item_id, "luca", True)
        assert paused["paused"]
        resumed = await manager.async_maintenance_resume(item_id, "giulia", False)
        assert not resumed["paused"]
        # Eliminazione da proprietario.
        assert await manager.async_maintenance_delete(item_id, "luca", True)
        # Store salvato con sezione versionata, promemoria intatti.
        assert hass.store_data["maintenance"]["schema"] == 1
        assert hass.store_data["reminders"] == {}
    _run_with_clock(run)


def test_manager_notifications_only_when_due():
    async def run():
        _Clock.now = datetime(2026, 12, 23, 10, 0, tzinfo=timezone.utc)
        hass = FakeHass(_seed_store())
        manager = _manager(hass)
        # Non ancora dovuta, fuori preavviso: nessuna notifica.
        await manager.async_maintenance_save(
            {"name": "Filtro", "interval_days": 180,
             "last_done_date": "2026-12-01", "lead_days": 7,
             "recipients": ["famiglia"]},
            "luca", True,
        )
        await manager._process_due_locked()
        assert hass.services.calls == []
        # Scaduta: una notifica con Fatto/Rimanda, poi silenzio.
        due = await manager.async_maintenance_save(
            {"name": "Batterie sensori", "category": "batterie",
             "next_due_date": "2026-12-23", "recipients": ["famiglia"]},
            "luca", True,
        )
        await manager._process_due_locked()
        assert len(hass.services.calls) == 1
        _service, payload = hass.services.calls[0]
        assert "Batterie sensori" in payload["title"]
        actions = [a["action"] for a in payload["data"]["actions"]]
        assert any(a.startswith("REMINDER_HUB_MAINT_DONE_") for a in actions)
        await manager._process_due_locked()
        assert len(hass.services.calls) == 1  # una volta per ciclo
        # Rimanda: silenzio; Fatto da notifica aggiorna scadenza.
        await manager.async_maintenance_snooze(
            due["maintenance_id"], "7d", "luca", True
        )
        await manager._process_due_locked()
        assert len(hass.services.calls) == 1
        # Preavviso: notifica all'ingresso nella finestra.
        await manager.async_maintenance_save(
            {"name": "Brillantante", "next_due_date": "2026-12-28",
             "lead_days": 7, "recipients": ["famiglia"]},
            "luca", True,
        )
        await manager._process_due_locked()
        assert len(hass.services.calls) == 2
        assert "Scade tra 5 giorni" in hass.services.calls[1][1]["message"]
    _run_with_clock(run)


def test_manager_sensor_threshold_alert_and_rearm():
    async def run():
        _Clock.now = datetime(2026, 12, 23, 10, 0, tzinfo=timezone.utc)
        hass = FakeHass(_seed_store())
        hass.states.by_id["sensor.sale"] = FakeState(
            "sensor.sale", "10",
            {"friendly_name": "Livello sale", "unit_of_measurement": "%"},
        )
        manager = _manager(hass)
        item = await manager.async_maintenance_save(
            {"name": "Sale", "sensor_entity_id": "sensor.sale",
             "sensor_operator": "below", "sensor_threshold": 20,
             "recipients": ["famiglia"]},
            "luca", True,
        )
        await manager._process_due_locked()
        assert len(hass.services.calls) == 1
        assert "Livello sale: 10%" in hass.services.calls[0][1]["message"]
        await manager._process_due_locked()
        assert len(hass.services.calls) == 1
        # Fatto mentre è ancora sotto soglia: niente nuovo allarme.
        await manager.async_maintenance_done(item["maintenance_id"], "luca", True)
        await manager._process_due_locked()
        assert len(hass.services.calls) == 1
        # Sensore torna normale (riarmo), poi ricade: nuovo allarme.
        hass.states.by_id["sensor.sale"].state = "80"
        await manager._process_due_locked()
        listing = await manager.async_list("luca", True)
        assert listing["maintenance"][0]["status"] == "ok"
        hass.states.by_id["sensor.sale"].state = "5"
        await manager._process_due_locked()
        assert len(hass.services.calls) == 2
        # Sensore non leggibile: da controllare, nessuna notifica.
        hass.states.by_id["sensor.sale"].state = "unavailable"
        listing = await manager.async_list("luca", True)
        assert listing["maintenance"][0]["status"] == "check"
        await manager._process_due_locked()
        assert len(hass.services.calls) == 2
        summary = await manager.async_summary()
        assert summary["maintenance_check_count"] == 1
    _run_with_clock(run)
