"""Test phone_api Reminder Hub (widget Habix Home, HA simulato).

Contratto summary/azioni, filtro personale (solo destinatario
effettivo, proprietario/admin/Tutti senza bypass), idempotenza di
Fatto/Rimanda, multi-orario e «salta gli altri di oggi» riusati dal
manager esistente.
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


def _load_modules():
    if "reminder_hub_pkg.manager" not in sys.modules:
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
    manager_mod = importlib.import_module("reminder_hub_pkg.manager")
    phone_mod = importlib.import_module("reminder_hub_pkg.phone_api")
    return manager_mod, phone_mod


class FakeServices:
    def __init__(self):
        self.available = {
            "famiglia",
            "mobile_app_telefono_giulia",
            "mobile_app_telefono_luca",
        }

    def has_service(self, domain, service):
        return domain == "notify" and service in self.available

    def async_services(self):
        return {"notify": {name: object() for name in self.available}}

    async def async_call(self, domain, service, data, blocking=False):
        return None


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
        self.data = {}

    def async_create_task(self, coro):
        return asyncio.create_task(coro)


class Clock:
    """Orologio mutabile sullo stub dt_util condiviso; ripristina dopo."""

    def __init__(self, manager_mod):
        self.mod = manager_mod
        self.original = manager_mod.dt_util.now
        manager_mod.dt_util.now = lambda: NOW

    def restore(self):
        self.mod.dt_util.now = self.original


def _reminder(reminder_id="r1", **kw):
    reminder = {
        "reminder_id": reminder_id,
        "title": "Vitamina D",
        "message": "",
        "icon": "💊",
        "enabled": True,
        "visibility": "all",
        "owner_id": "luca",
        "recipients": ["mobile_app_telefono_giulia"],
        "require_confirmation": True,
        "allow_snooze": True,
        "confirm_skips_rest_of_day": False,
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


def _occ(occ_id, reminder_id, scheduled, status="pending", **kw):
    occ = {
        "occurrence_id": occ_id,
        "reminder_id": reminder_id,
        "scheduled_at": scheduled,
        "status": status,
        "attempts": 1,
        "delivered_recipients": [],
        "delivery_retry_count": 0,
        "next_retry_at": None,
        "last_delivery_error": None,
        "last_notified_at": scheduled,
        "snooze_until": None,
        "resolved_at": None,
        "resolved_by": None,
    }
    occ.update(kw)
    return occ


def _api(manager_mod, phone_mod, reminders, occurrences=None):
    hass = FakeHass()
    manager = manager_mod.ReminderHubManager(hass, {})
    manager._data = {
        "reminders": {r["reminder_id"]: r for r in reminders},
        "occurrences": occurrences or {},
        "history": [],
        "recipient_users": {},
        "recipient_visibility": {},
    }
    manager._started = True
    return hass, manager, phone_mod.ReminderHubPhoneApi(manager)


async def _assert_raises(coro, exc_type, fragment=""):
    try:
        await coro
    except exc_type as err:
        assert fragment in str(err), err
    else:
        raise AssertionError(f"doveva sollevare {exc_type.__name__}")


def test_summary_personal_filter_and_contract():
    manager_mod, phone_mod = _load_modules()
    clock = Clock(manager_mod)

    async def scenario():
        reminders = [
            _reminder("r1"),
            _reminder("r2", title="Di Luca", times=["09:00"], time="09:00",
                      recipients=["mobile_app_telefono_luca"]),
            _reminder("r3", title="Pranzo", times=["12:00"], time="12:00"),
            _reminder("r4", title="In pausa", times=["10:00"], time="10:00",
                      paused_until="2026-12-27", paused_by="giulia"),
            _reminder("r5", title="Disattivato", times=["10:30"],
                      time="10:30", enabled=False),
            _reminder("r6", title="Rimandato", times=["06:00"], time="06:00"),
            _reminder("r7", title="Senza rimanda", times=["07:15"],
                      time="07:15", allow_snooze=False),
        ]
        occurrences = {
            "o1": _occ("o1", "r1", "2026-12-20T07:00:00+00:00"),
            "o2": _occ("o2", "r2", "2026-12-20T07:30:00+00:00"),
            "o4": _occ("o4", "r4", "2026-12-20T07:45:00+00:00"),
            "o5": _occ("o5", "r5", "2026-12-20T07:50:00+00:00"),
            "o6": _occ("o6", "r6", "2026-12-20T06:00:00+00:00",
                       status="snoozed",
                       snooze_until="2026-12-20T08:45:00+00:00"),
            "o7": _occ("o7", "r7", "2026-12-20T07:15:00+00:00"),
        }
        _, _, api = _api(manager_mod, phone_mod, reminders, occurrences)

        summary = await api.async_summary("giulia")
        assert summary["available"] is True
        # Solo propri da gestire, ordinati per orario programmato;
        # pausa/disattivato e il promemoria di Luca esclusi.
        assert [i["id"] for i in summary["items"]] == ["r6", "r1", "r7"]
        assert summary["pending_count"] == 3
        snoozed, pending, no_snooze = summary["items"]
        assert snoozed == {
            "id": "r6", "title": "Rimandato",
            "due_label": "rimandata alle 08:45",
            "due_at": "2026-12-20T08:45:00+00:00",
            "state": "snoozed", "can_done": True, "can_snooze": False,
        }
        assert pending["due_label"] == "alle 07:00"
        assert pending["state"] == "pending"
        assert pending["can_done"] is True and pending["can_snooze"] is True
        assert no_snooze["can_snooze"] is False
        # Prossime oggi proprie: 12:00 e il secondo orario 18:30.
        assert [(i["id"], i["due_label"], i["state"])
                for i in summary["next_today"]] == [
            ("r3", "alle 12:00", "upcoming"),
            ("r1", "alle 18:30", "upcoming"),
        ]
        assert summary["today_count"] == 2
        assert all(not i["can_done"] and not i["can_snooze"]
                   for i in summary["next_today"])

        # Luca: proprietario + admin + Tutti, ma destinatario solo di r2.
        luca = await api.async_summary("luca")
        assert [i["id"] for i in luca["items"]] == ["r2"]
        assert luca["pending_count"] == 1
        assert [(i["id"], i["due_label"]) for i in luca["next_today"]] == [
            ("r2", "alle 09:00")
        ]

        # Senza utente nessuna vista personale.
        anon = await api.async_summary(None)
        assert anon == {"available": False, "pending_count": 0,
                        "today_count": 0, "items": [], "next_today": []}

    try:
        asyncio.run(scenario())
    finally:
        clock.restore()


def test_permissions_only_effective_recipient():
    manager_mod, phone_mod = _load_modules()
    clock = Clock(manager_mod)

    async def scenario():
        reminders = [
            _reminder("r1"),
            _reminder("r2", title="Di Luca",
                      recipients=["mobile_app_telefono_luca"]),
        ]
        occurrences = {
            "o1": _occ("o1", "r1", "2026-12-20T07:00:00+00:00"),
            "o2": _occ("o2", "r2", "2026-12-20T07:00:00+00:00"),
        }
        _, manager, api = _api(manager_mod, phone_mod, reminders, occurrences)
        # Non destinatario: PermissionError, anche proprietario/admin.
        await _assert_raises(api.async_done("luca", "r1"),
                             PermissionError, "solo il destinatario")
        await _assert_raises(api.async_snooze("luca", "r1"),
                             PermissionError, "solo il destinatario")
        await _assert_raises(api.async_done("giulia", "r2"),
                             PermissionError, "solo il destinatario")
        await _assert_raises(api.async_done(None, "r1"), PermissionError)
        # Anche con occurrence_id esatto altrui.
        await _assert_raises(api.async_done("luca", "o1"), PermissionError)
        # Inesistente: ValueError dichiarato.
        await _assert_raises(api.async_done("giulia", "nope"),
                             ValueError, "non trovato")
        await _assert_raises(api.async_snooze("giulia", ""),
                             ValueError, "non trovato")
        # Nulla è cambiato.
        assert manager._data["occurrences"]["o1"]["status"] == "pending"
        assert manager._data["history"] == []

    try:
        asyncio.run(scenario())
    finally:
        clock.restore()


def test_done_multi_time_idempotent_and_confirm_skips():
    manager_mod, phone_mod = _load_modules()
    clock = Clock(manager_mod)

    async def scenario():
        # Multi-orario senza skip: un Fatto per occorrenza, la più
        # vecchia prima; a esaurimento retry = no-op con summary.
        reminder = _reminder("r1")
        occurrences = {
            "o1": _occ("o1", "r1", "2026-12-20T07:00:00+00:00"),
            "o2": _occ("o2", "r1", "2026-12-19T18:30:00+00:00"),
        }
        _, manager, api = _api(manager_mod, phone_mod, [reminder], occurrences)
        summary = await api.async_done("giulia", "r1")
        assert manager._data["occurrences"]["o2"]["status"] == "done"
        assert [i["due_label"] for i in summary["items"]] == ["alle 07:00"]
        summary = await api.async_done("giulia", "r1")
        assert summary["pending_count"] == 0 and summary["items"] == []
        summary = await api.async_done("giulia", "r1")  # retry idempotente
        assert summary["pending_count"] == 0
        done_logs = [h for h in manager._data["history"]
                     if h["event"] == "done"]
        assert len(done_logs) == 2
        assert all(h["by"] == "giulia" for h in done_logs)

        # «Se confermo un orario, salta gli altri di oggi»: riusato.
        reminder = _reminder("r1", confirm_skips_rest_of_day=True)
        occurrences = {
            "o1": _occ("o1", "r1", "2026-12-20T07:00:00+00:00"),
            "o2": _occ("o2", "r1", "2026-12-20T07:30:00+00:00"),
        }
        _, manager, api = _api(manager_mod, phone_mod, [reminder], occurrences)
        summary = await api.async_done("giulia", "r1")
        assert summary["pending_count"] == 0
        assert manager._data["occurrences"]["o2"]["status"] == "skipped"
        # E il secondo orario di oggi non risulta prossimo.
        assert summary["next_today"] == []

        # Una tantum auto-eliminata dopo conferma: retry no-op per chi
        # l'ha confermata, ValueError per altri (niente leak).
        reminder = _reminder(
            "r1", recurrence="once", once_date="2026-12-20",
            times=["07:00"], time="07:00", auto_delete="after_done",
        )
        occurrences = {"o1": _occ("o1", "r1", "2026-12-20T07:00:00+00:00")}
        _, manager, api = _api(manager_mod, phone_mod, [reminder], occurrences)
        summary = await api.async_done("giulia", "r1")
        assert summary["pending_count"] == 0
        assert "r1" not in manager._data["reminders"]
        summary = await api.async_done("giulia", "r1")
        assert summary["available"] is True
        await _assert_raises(api.async_done("luca", "r1"),
                             ValueError, "non trovato")

    try:
        asyncio.run(scenario())
    finally:
        clock.restore()


def test_snooze_default_idempotent_and_validation():
    manager_mod, phone_mod = _load_modules()
    clock = Clock(manager_mod)

    async def scenario():
        reminders = [
            _reminder("r1"),
            _reminder("r7", title="Senza rimanda", allow_snooze=False),
        ]
        occurrences = {
            "o1": _occ("o1", "r1", "2026-12-20T07:00:00+00:00"),
            "o7": _occ("o7", "r7", "2026-12-20T07:15:00+00:00"),
        }
        _, manager, api = _api(manager_mod, phone_mod, reminders, occurrences)

        summary = await api.async_snooze("giulia", "r1")  # default 60
        occ = manager._data["occurrences"]["o1"]
        assert occ["status"] == "snoozed"
        assert occ["snooze_until"] == (NOW + timedelta(minutes=60)).isoformat()
        item = next(i for i in summary["items"] if i["id"] == "r1")
        assert item["state"] == "snoozed"
        assert item["due_label"] == "rimandata alle 09:00"
        assert item["can_snooze"] is False and item["can_done"] is True

        # Retry: non estende e non duplica il log.
        summary = await api.async_snooze("giulia", "r1", minutes=60)
        assert occ["snooze_until"] == (NOW + timedelta(minutes=60)).isoformat()
        assert len([h for h in manager._data["history"]
                    if h["event"] == "snoozed"]) == 1

        # Fatto da rimandata, anche con occurrence_id esatto.
        summary = await api.async_done("giulia", "o1")
        assert occ["status"] == "done"
        assert all(i["id"] != "r1" for i in summary["items"])
        summary = await api.async_done("giulia", "o1")  # idempotente
        assert summary["available"] is True

        # Validazioni dichiarate.
        await _assert_raises(api.async_snooze("giulia", "r7"),
                             ValueError, "non consentito")
        await _assert_raises(api.async_snooze("giulia", "r1", minutes="60"),
                             ValueError, "minuti")
        await _assert_raises(api.async_snooze("giulia", "r1", minutes=True),
                             ValueError, "minuti")

    try:
        asyncio.run(scenario())
    finally:
        clock.restore()


def test_summary_caps_keep_total_counts():
    manager_mod, phone_mod = _load_modules()
    clock = Clock(manager_mod)

    async def scenario():
        reminders, occurrences = [], {}
        for n in range(25):
            rid = f"r{n:02d}"
            reminders.append(_reminder(
                rid, title=f"Promemoria {n}", times=["07:00"], time="07:00"))
            occurrences[f"o{n:02d}"] = _occ(
                f"o{n:02d}", rid, "2026-12-20T07:00:00+00:00")
        for n in range(12):
            reminders.append(_reminder(
                f"u{n:02d}", title=f"Prossimo {n}",
                times=["12:00"], time="12:00"))
        _, _, api = _api(manager_mod, phone_mod, reminders, occurrences)
        summary = await api.async_summary("giulia")
        assert summary["pending_count"] == 25
        assert len(summary["items"]) == phone_mod.MAX_ITEMS == 20
        assert summary["today_count"] == 12
        assert len(summary["next_today"]) == phone_mod.MAX_NEXT_TODAY == 10

    try:
        asyncio.run(scenario())
    finally:
        clock.restore()


def test_due_label_italian():
    _, phone_mod = _load_modules()
    label = phone_mod.due_label
    assert label(NOW, NOW) == "alle 08:00"
    assert label(NOW + timedelta(days=1), NOW) == "domani 08:00"
    assert label(NOW - timedelta(days=1), NOW) == "ieri 08:00"
    assert label(datetime(2026, 12, 25, 9, 30, tzinfo=timezone.utc),
                 NOW) == "25 dic 09:30"
    assert label(datetime(2027, 1, 2, 9, 30, tzinfo=timezone.utc),
                 NOW) == "2 gen 2027 09:30"
    assert label(NOW + timedelta(hours=1), NOW,
                 snoozed=True) == "rimandata alle 09:00"


def test_phone_api_registered_with_multi_entry_cleanup():
    init = (PKG_DIR / "__init__.py").read_text(encoding="utf-8")
    assert 'data["phone_api"] = data["_phone_apis"][entry.entry_id]' in init
    assert "ReminderHubPhoneApi(manager)" in init
    assert 'phone_apis.pop(entry.entry_id, None)' in init
    assert 'data.pop("phone_api", None)' in init
    # Con altre entry rimaste phone_api resta, ripuntata all'ultima.
    assert "next(reversed(phone_apis.values()))" in init


def test_create_personal_once_for_user_phone():
    manager_mod, phone_mod = _load_modules()
    clock = Clock(manager_mod)

    async def scenario():
        _, manager, api = _api(manager_mod, phone_mod, [])
        created = await api.async_create(
            "giulia", "  Comprare il latte  ", "Condividi da app",
            "2026-12-20T18:30:00+00:00",
        )
        assert created["id"] == created["reminder_id"]
        assert created["title"] == "Comprare il latte"
        assert created["message"] == "Condividi da app"
        assert created["due_at"] == "2026-12-20T18:30:00+00:00"
        assert created["recipients"] == ["mobile_app_telefono_giulia"]
        assert created["visibility"] == "private"
        record = manager._data["reminders"][created["id"]]
        assert record["recurrence"] == "once"
        assert record["once_date"] == "2026-12-20"
        assert record["times"] == ["18:30"]
        assert record["owner_id"] == "giulia"
        assert record["require_confirmation"] is True
        assert record["allow_snooze"] is True
        # Compare nelle prossime di oggi solo per Giulia.
        summary = await api.async_summary("giulia")
        assert [i["id"] for i in summary["next_today"]] == [created["id"]]
        assert (await api.async_summary("luca"))["next_today"] == []
        # Datetime con fuso diverso: convertito in ora locale (UTC qui),
        # secondi arrotondati al minuto successivo.
        from datetime import timezone as _tz, timedelta as _td
        rome = _tz(_td(hours=1))
        created2 = await api.async_create(
            "luca", "Chiamare", None,
            datetime(2026, 12, 21, 9, 0, 30, tzinfo=rome),
        )
        assert created2["due_at"] == "2026-12-21T08:01:00+00:00"
        assert created2["recipients"] == ["mobile_app_telefono_luca"]
        assert created2["message"] == ""
        # Senza fuso: interpretato come ora locale.
        created3 = await api.async_create(
            "luca", "Senza fuso", "", datetime(2026, 12, 22, 7, 15)
        )
        assert created3["due_at"] == "2026-12-22T07:15:00+00:00"

    try:
        asyncio.run(scenario())
    finally:
        clock.restore()


def test_create_validation_and_permissions():
    manager_mod, phone_mod = _load_modules()
    clock = Clock(manager_mod)

    async def scenario():
        hass, manager, api = _api(manager_mod, phone_mod, [])
        future = "2026-12-21T09:00:00+00:00"
        await _assert_raises(
            api.async_create(None, "X", "", future), PermissionError)
        await _assert_raises(
            api.async_create("sconosciuto", "X", "", future), PermissionError,
            "sconosciuto")
        await _assert_raises(
            api.async_create("luca", "  ", "", future), ValueError, "titolo")
        await _assert_raises(
            api.async_create("luca", "x" * 81, "", future), ValueError)
        await _assert_raises(
            api.async_create("luca", "X", "y" * 301, future), ValueError)
        await _assert_raises(
            api.async_create("luca", "X", 42, future), ValueError, "nota")
        await _assert_raises(
            api.async_create("luca", "X", "", "non una data"), ValueError)
        await _assert_raises(
            api.async_create("luca", "X", "", None), ValueError)
        # Passato e presente: rifiutati.
        await _assert_raises(
            api.async_create("luca", "X", "", "2026-12-20T07:59:00+00:00"),
            ValueError, "futuro")
        await _assert_raises(
            api.async_create("luca", "X", "", NOW), ValueError, "futuro")
        assert manager._data["reminders"] == {}  # niente creato
        # Utente senza telefono associato: errore chiaro, niente creato.
        hass.services.available = {"famiglia"}
        await _assert_raises(
            api.async_create("luca", "X", "", future), ValueError, "telefono")
        assert manager._data["reminders"] == {}

    try:
        asyncio.run(scenario())
    finally:
        clock.restore()
