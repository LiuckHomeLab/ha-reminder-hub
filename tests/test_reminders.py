"""Test logica pura Reminder Hub (senza Home Assistant)."""

import sys
from datetime import datetime, timezone
from pathlib import Path

import importlib.util

_spec = importlib.util.spec_from_file_location(
    "reminders",
    Path(__file__).parents[1] / "custom_components" / "reminder_hub" / "reminders.py",
)
_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_mod)
ReminderError = _mod.ReminderError
can_confirm, can_delete, can_edit, can_view = (
    _mod.can_confirm, _mod.can_delete, _mod.can_edit, _mod.can_view)
can_manage_view, is_recipient = _mod.can_manage_view, _mod.is_recipient
recipient_kind = _mod.recipient_kind
is_doorbell_companion = _mod.is_doorbell_companion
recipient_is_advanced = _mod.recipient_is_advanced
normalize_recipient_users = _mod.normalize_recipient_users
normalize_recipient_visibility = _mod.normalize_recipient_visibility
recipient_visible_in_creation = _mod.recipient_visible_in_creation
mobile_app_device_id = _mod.mobile_app_device_id
known_notify_groups = _mod.known_notify_groups
person_user_id_for_phone = _mod.person_user_id_for_phone
effective_recipient_user_ids = _mod.effective_recipient_user_ids
group_key, occurrence_id = _mod.group_key, _mod.occurrence_id
recipient_label, reminder_times = _mod.recipient_label, _mod.reminder_times
next_occurrence, occurrences_between = _mod.next_occurrence, _mod.occurrences_between
normalize_recipients, normalize_reminder = _mod.normalize_recipients, _mod.normalize_reminder
notify_retry_delay_seconds = _mod.notify_retry_delay_seconds
snooze_until_for = _mod.snooze_until_for
parse_pause_until = _mod.parse_pause_until
is_paused, pause_suppresses = _mod.is_paused, _mod.pause_suppresses
effective_next_occurrence = _mod.effective_next_occurrence
first_unresolved_occurrence = _mod.first_unresolved_occurrence
future_skipped_occurrence = _mod.future_skipped_occurrence

TZ = timezone.utc


def make(**kw):
    payload = {"title": "Test", "time": "20:00", "recurrence": "daily"}
    payload.update(kw)
    return normalize_reminder(payload, user_id="owner", now_iso="2026-12-20T08:00:00")


def test_daily_next():
    r = make()
    nxt = next_occurrence(r, datetime(2026, 12, 20, 19, 0, tzinfo=TZ))
    assert nxt == datetime(2026, 12, 20, 20, 0, tzinfo=TZ)
    nxt = next_occurrence(r, datetime(2026, 12, 20, 20, 0, tzinfo=TZ))
    assert nxt == datetime(2026, 12, 21, 20, 0, tzinfo=TZ)


def test_weekdays():
    r = make(recurrence="weekdays", days=[0, 2, 4], time="19:00")
    # 2026-12-20 è domenica; prossimo lunedì 21.
    nxt = next_occurrence(r, datetime(2026, 12, 20, 12, 0, tzinfo=TZ))
    assert nxt == datetime(2026, 12, 21, 19, 0, tzinfo=TZ)


def test_month_end_group():
    r = make(recurrence="month_end", last_days=3, time="18:30")
    occ = occurrences_between(
        r, datetime(2026, 12, 1, tzinfo=TZ), datetime(2027, 1, 1, tzinfo=TZ)
    )
    assert [o.day for o in occ] == [29, 30, 31]
    assert len({group_key(r, o) for o in occ}) == 1  # un Fatto copre il mese


def test_monthly_clamp_and_interval_and_once():
    r = make(recurrence="monthly", month_day=31, time="09:00")
    nxt = next_occurrence(r, datetime(2026, 2, 1, tzinfo=TZ))
    assert nxt.day == 28
    r = make(recurrence="interval", interval_days=3, start_date="2026-12-20", time="09:00")
    nxt = next_occurrence(r, datetime(2026, 12, 20, 10, 0, tzinfo=TZ))
    assert nxt.day == 23
    r = make(recurrence="once", once_date="2026-12-25", time="10:00")
    assert next_occurrence(r, datetime(2026, 12, 26, tzinfo=TZ)) is None


def test_end_date():
    r = make(end_date="2026-12-21")
    assert next_occurrence(r, datetime(2026, 12, 21, 21, 0, tzinfo=TZ)) is None


def test_visibility_private_all_only():
    catalog = {
        "mobile_app_telefono_owner": {"user_ids": ["owner"]},
        "mobile_app_telefono_other": {"user_ids": ["other"]},
        "famiglia": {"user_ids": ["owner", "other"]},
    }
    private = make(visibility="private", recipients=["mobile_app_telefono_other"])
    # Gestione: privato solo proprietario, nemmeno admin.
    assert can_manage_view(private, "owner") and can_view(private, "owner")
    assert not can_manage_view(private, "other")
    assert not can_edit(private, "other", is_admin=True)
    assert not can_delete(private, "other", is_admin=True)
    # Personale/conferma: solo destinatario, anche se creato da altri.
    assert is_recipient(private, "other", catalog)
    assert can_confirm(private, "other", catalog)
    assert not can_confirm(private, "owner", catalog)  # proprietario non destinatario
    everyone = make(visibility="all", recipients=["mobile_app_telefono_owner"])
    assert can_manage_view(everyone, "other")
    assert not can_confirm(everyone, "other", catalog)  # Tutti non basta
    assert can_confirm(everyone, "owner", catalog)
    assert not can_edit(everyone, "other", is_admin=False)
    assert can_edit(everyone, "other", is_admin=True)
    assert can_edit(everyone, "owner", is_admin=False)
    group = make(visibility="all", recipients=["famiglia"])
    assert effective_recipient_user_ids(group, catalog) == ["owner", "other"]
    assert can_confirm(group, "other", catalog)
    unassociated = make(visibility="all", recipients=["famiglia"])
    assert not can_confirm(unassociated, "owner", {"famiglia": {"user_ids": []}})
    for bad in ("family", "selected", "personal"):
        # legacy mappati, mai esposti come opzioni
        mapped = make(visibility=bad)
        assert mapped["visibility"] in ("private", "all")


def test_auto_delete_once_only():
    for mode in ("after_send", "after_done", "none"):
        r = make(recurrence="once", once_date="2026-12-25", auto_delete=mode)
        assert r["auto_delete"] == mode
    try:
        make(recurrence="daily", auto_delete="after_done")
        raise AssertionError("auto-delete su ricorrente doveva fallire")
    except ReminderError:
        pass


def test_recipients_no_defaults():
    assert make()["recipients"] == []
    assert normalize_recipients(["notify.mobile_app_x", "famiglia", "famiglia"]) == [
        "mobile_app_x", "famiglia",
    ]
    try:
        normalize_recipients(["notify.bad-name!"])
        raise AssertionError("destinatario invalido doveva fallire")
    except ReminderError:
        pass


def test_import_key_preserved():
    r = make(import_key="automation.esempio|Test|20:00")
    assert r["import_key"] == "automation.esempio|Test|20:00"
    assert make()["import_key"] is None


def test_validation():
    for payload in (
        {"title": "", "time": "20:00"},
        {"title": "x", "time": "25:00"},
        {"title": "x", "time": "20:00", "recurrence": "weekdays", "days": []},
        {"title": "x", "time": "20:00", "recurrence": "once"},
        {"title": "x", "time": "20:00", "visibility": "bogus"},
    ):
        try:
            normalize_reminder(payload, user_id="u")
            raise AssertionError(f"doveva fallire: {payload}")
        except ReminderError:
            pass


def test_notify_retry_backoff_capped():
    assert [notify_retry_delay_seconds(n) for n in range(1, 9)] == [
        30, 60, 120, 300, 600, 900, 900, 900,
    ]


def test_multiple_times_separate_occurrences():
    r = make(times=["18:30", "07:00", "07:00"])
    assert r["times"] == ["07:00", "18:30"]
    assert r["time"] == "07:00"  # compatibilità legacy
    occ = occurrences_between(
        r, datetime(2026, 12, 20, tzinfo=TZ), datetime(2026, 12, 21, tzinfo=TZ)
    )
    assert [o.strftime("%H:%M") for o in occ] == ["07:00", "18:30"]
    assert occurrence_id(r, occ[0]) != occurrence_id(r, occ[1])
    assert next_occurrence(r, datetime(2026, 12, 20, 8, 0, tzinfo=TZ)).hour == 18


def test_legacy_single_time_unchanged():
    r = make(time="07:00")
    assert r["times"] == ["07:00"] and reminder_times({"time": "18:30"}) == ["18:30"]
    legacy = {"reminder_id": "x", "recurrence": "month_end", "time": "18:30"}
    when = datetime(2026, 12, 29, 18, 30, tzinfo=TZ)
    assert group_key(legacy, when) == "x|2026-12"


def test_month_end_multiple_times_confirm_per_slot():
    r = make(recurrence="month_end", last_days=3, times=["07:00", "18:30"])
    morning = datetime(2026, 12, 29, 7, 0, tzinfo=TZ)
    evening = datetime(2026, 12, 29, 18, 30, tzinfo=TZ)
    next_morning = datetime(2026, 12, 30, 7, 0, tzinfo=TZ)
    assert group_key(r, morning) != group_key(r, evening)
    assert group_key(r, morning) == group_key(r, next_morning)


def test_recipient_labels_readable():
    assert recipient_label("mobile_app_telefono_luca") == "Telefono Luca"
    assert recipient_label("mobile_app_23090ra98g", "Telefono Giulia") == "Telefono Giulia"
    assert recipient_label("mobile_app_23090ra98g") == "Telefono (23090RA98G)"
    assert recipient_label("famiglia") == "Famiglia"
    assert recipient_label("persistent_notification") == "Notifica persistente"


def test_mobile_app_device_matching_never_uses_shared_model():
    # Regressione reale: telefoni diversi, stesso modello. Il servizio
    # con suffisso modello appartiene al dispositivo chiamato così,
    # non al primo dispositivo con quel modello.
    devices = [
        {"id": "luca-device", "name": "telefono luca", "name_by_user": None,
         "model": "23090RA98G"},
        {"id": "giulia-device", "name": "23090RA98G",
         "name_by_user": "Telefono Giulia", "model": "23090RA98G"},
        {"id": "doorbell-device", "name": "Doorbell Companion Android abc123",
         "name_by_user": None, "model": "23090RA98G"},
    ]
    assert mobile_app_device_id("mobile_app_telefono_luca", devices) == "luca-device"
    assert mobile_app_device_id("mobile_app_23090ra98g", devices) == "giulia-device"
    assert mobile_app_device_id(
        "mobile_app_doorbell_companion_android_abc123", devices
    ) == "doorbell-device"
    # Solo modello in comune, nessun nome corrispondente: nessuna
    # assegnazione indovinata.
    assert mobile_app_device_id("mobile_app_altro", devices) is None
    # Nome duplicato: ambiguo, nessuna assegnazione.
    devices.append({"id": "altro", "name": "telefono luca", "name_by_user": None})
    assert mobile_app_device_id("mobile_app_telefono_luca", devices) is None
    people = {
        "luca": {"name": "Luca Nance"},
        "giulia": {"name": "Giulia Faccioli"},
    }
    assert person_user_id_for_phone(
        "Telefono Giulia", "mobile_app_23090ra98g", people
    ) == "giulia"
    assert person_user_id_for_phone(
        "Telefono Luca Giulia", "mobile_app_telefono", people
    ) is None


def test_known_notify_groups_optional_schema():
    entries = [
        {"options": {
            "notify_group_enabled": True,
            "notify_group_name": "famiglia",
            "notify_group_services": [
                "notify.mobile_app_telefono_luca",
                "mobile_app_23090ra98g",
                "mobile_app_telefono_luca",
            ],
            "unrelated_secret": "non letto",
        }},
        {"options": {
            "notify_group_enabled": False,
            "notify_group_name": "spento",
            "notify_group_services": ["mobile_app_telefono_luca"],
        }},
        {"options": {"something_else": True}},
    ]
    assert known_notify_groups(entries) == {
        "famiglia": ["mobile_app_telefono_luca", "mobile_app_23090ra98g"]
    }
    assert known_notify_groups([]) == {}
    # Gruppo spento nell'integrazione ma attivo come servizio (YAML):
    # i membri dichiarati restano leggibili.
    assert known_notify_groups(entries, {"spento", "famiglia"}) == {
        "famiglia": ["mobile_app_telefono_luca", "mobile_app_23090ra98g"],
        "spento": ["mobile_app_telefono_luca"],
    }


def test_recipient_kinds_and_associations():
    assert recipient_kind("mobile_app_telefono") == "phone"
    assert recipient_kind("famiglia") == "group"
    assert recipient_kind("persistent_notification") == "other"
    assert normalize_recipient_users({
        "notify.famiglia": ["a", "b", "a"],
        "mobile_app_telefono": ["a"],  # telefoni mai associati a mano
        "bad-name!": ["a"],
        "vuoto": [],
    }) == {"famiglia": ["a", "b"]}


def test_recipient_visible_in_creation_defaults_and_overrides():
    assert recipient_visible_in_creation("mobile_app_telefono") is True
    assert recipient_visible_in_creation("famiglia") is True
    assert recipient_visible_in_creation("persistent_notification") is False
    assert recipient_visible_in_creation("notify") is False
    doorbell = "mobile_app_doorbell_companion_android_abc123"
    assert is_doorbell_companion(doorbell) is True
    assert recipient_is_advanced(doorbell) is True
    assert recipient_is_advanced("mobile_app_telefono") is False
    assert recipient_is_advanced("persistent_notification") is True
    assert recipient_visible_in_creation(doorbell) is False
    # Regressione: un vecchio override salvato non lo riattiva.
    assert recipient_visible_in_creation(doorbell, {doorbell: True}) is False
    overrides = {
        "famiglia": False,
        "persistent_notification": True,
        doorbell: True,
        "x": "yes",
    }
    assert normalize_recipient_visibility(overrides) == {
        "famiglia": False, "persistent_notification": True,
    }
    assert recipient_visible_in_creation("famiglia", overrides) is False
    assert recipient_visible_in_creation("persistent_notification", overrides) is True


def test_snooze_choices():
    now = datetime(2026, 12, 20, 21, 38, tzinfo=TZ)
    scheduled = datetime(2026, 12, 20, 18, 30, tzinfo=TZ)
    assert snooze_until_for("10m", scheduled, now) == datetime(2026, 12, 20, 21, 48, tzinfo=TZ)
    assert snooze_until_for("1h", scheduled, now) == datetime(2026, 12, 20, 22, 38, tzinfo=TZ)
    # Domani stessa ora dell'occorrenza.
    assert snooze_until_for("tomorrow", scheduled, now) == datetime(2026, 12, 21, 18, 30, tzinfo=TZ)
    try:
        snooze_until_for("bogus", scheduled, now)
        raise AssertionError("scelta invalida doveva fallire")
    except ReminderError:
        pass


def test_pause_dates_and_suppression():
    from datetime import date
    today = date(2026, 12, 20)
    assert parse_pause_until("2026-12-27", today) == date(2026, 12, 27)
    for bad in ("2026-12-19", "2028-01-01", "", None):
        try:
            parse_pause_until(bad, today)
            raise AssertionError(f"pausa invalida doveva fallire: {bad}")
        except ReminderError:
            pass
    r = make(times=["07:00", "18:30"])
    r.update({"paused_until": "2026-12-27", "paused_by": "giulia",
              "paused_at": "2026-12-20T21:40:00+00:00",
              "pause_resumed_at": None})
    assert is_paused(r, date(2026, 12, 27))  # data inclusa
    assert not is_paused(r, date(2026, 12, 28))  # ripresa giorno dopo
    assert pause_suppresses(r, datetime(2026, 12, 27, 18, 30, tzinfo=TZ))
    assert not pause_suppresses(r, datetime(2026, 12, 28, 7, 0, tzinfo=TZ))
    nxt = effective_next_occurrence(r, datetime(2026, 12, 20, 21, 38, tzinfo=TZ), {})
    assert nxt == datetime(2026, 12, 28, 7, 0, tzinfo=TZ)
    # Ripresa manuale: soppresse solo le occorrenze prima della ripresa.
    r["pause_resumed_at"] = "2026-12-22T10:00:00+00:00"
    assert not is_paused(r, date(2026, 12, 22))
    assert pause_suppresses(r, datetime(2026, 12, 22, 7, 0, tzinfo=TZ))
    assert not pause_suppresses(r, datetime(2026, 12, 22, 18, 30, tzinfo=TZ))


def test_first_unresolved_and_effective_next_skip():
    r = make(times=["07:00", "18:30"])
    now = datetime(2026, 12, 20, 21, 38, tzinfo=TZ)
    # Da fare presente: è lei il bersaglio, anche se rimandata.
    open_occ = {"occurrence_id": "o1", "reminder_id": r["reminder_id"],
                "scheduled_at": "2026-12-20T18:30:00+00:00",
                "status": "snoozed"}
    target = first_unresolved_occurrence(r, now, {"o1": open_occ})
    assert target["occurrence_id"] == "o1" and target["is_open"]
    # Nessuna da fare: prossima futura.
    target = first_unresolved_occurrence(r, now, {})
    assert target["scheduled_at"] == datetime(2026, 12, 21, 7, 0, tzinfo=TZ)
    assert not target["is_open"]
    # Prossima già saltata: niente secondo salto, next salta oltre.
    skipped_id = target["occurrence_id"]
    records = {skipped_id: {
        "occurrence_id": skipped_id, "reminder_id": r["reminder_id"],
        "scheduled_at": "2026-12-21T07:00:00+00:00", "status": "skipped",
        "resolved_by": "giulia",
    }}
    assert future_skipped_occurrence(r, now, records)["occurrence_id"] == skipped_id
    assert first_unresolved_occurrence(r, now, records) is None
    assert effective_next_occurrence(r, now, records) == datetime(
        2026, 12, 21, 18, 30, tzinfo=TZ)
    # Una tantum e pausa: nessun bersaglio.
    once = make(recurrence="once", once_date="2026-12-25")
    assert first_unresolved_occurrence(once, now, {}) is None
    r["paused_until"] = "2026-12-27"
    assert first_unresolved_occurrence(r, now, {}) is None


def test_normalize_drops_snooze_minutes_and_preserves_pause():
    existing = make()
    existing.update({"paused_until": "2026-12-27", "paused_by": "giulia",
                     "paused_at": "2026-12-20T21:40:00+00:00",
                     "pause_resumed_at": None, "snooze_minutes": 45})
    edited = normalize_reminder(
        {"title": "Test", "time": "20:00", "recurrence": "daily",
         "snooze_minutes": 15, "paused_until": "2027-01-01"},
        user_id="owner", existing=existing,
        now_iso="2026-12-21T08:00:00",
    )
    assert "snooze_minutes" not in edited  # editor senza minuti
    # La pausa si conserva in modifica e non si imposta dal payload.
    assert edited["paused_until"] == "2026-12-27"
    assert edited["paused_by"] == "giulia"
    fresh = make(snooze_minutes=15, paused_until="2026-12-27")
    assert "snooze_minutes" not in fresh and fresh["paused_until"] is None
