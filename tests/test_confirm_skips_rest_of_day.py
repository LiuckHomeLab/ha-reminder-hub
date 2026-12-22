"""Multi-orario: conferma un orario -> gli altri di oggi non arrivano."""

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
confirm_skips_suppresses = _mod.confirm_skips_suppresses
effective_next_occurrence = _mod.effective_next_occurrence
normalize_reminder = _mod.normalize_reminder
occurrence_id = _mod.occurrence_id

TZ = timezone.utc


def _reminder(**extra):
    payload = {
        "title": "Vitamina D", "times": ["07:00", "18:30"],
        "recurrence": "daily", "recipients": ["famiglia"],
        "confirm_skips_rest_of_day": True,
    }
    payload.update(extra)
    return normalize_reminder(payload, user_id="u1")


def test_flag_default_off_and_saved():
    assert _reminder()["confirm_skips_rest_of_day"] is True
    payload = {"title": "X", "times": ["07:00", "18:30"]}
    assert normalize_reminder(payload, user_id="u1")[
        "confirm_skips_rest_of_day"] is False


def test_done_morning_suppresses_evening_same_day():
    reminder = _reminder()
    morning = datetime(2026, 12, 22, 7, 0, tzinfo=TZ)
    evening = datetime(2026, 12, 22, 18, 30, tzinfo=TZ)
    records = {occurrence_id(reminder, morning): {
        "reminder_id": reminder["reminder_id"], "status": "done",
        "scheduled_at": morning.isoformat(),
    }}
    assert confirm_skips_suppresses(reminder, evening, records)
    # Prossima reale: domani mattina, non stasera.
    nxt = effective_next_occurrence(
        reminder, datetime(2026, 12, 22, 8, 0, tzinfo=TZ), records)
    assert nxt == datetime(2026, 12, 23, 7, 0, tzinfo=TZ)


def test_without_flag_evening_still_arrives():
    reminder = _reminder(confirm_skips_rest_of_day=False)
    morning = datetime(2026, 12, 22, 7, 0, tzinfo=TZ)
    evening = datetime(2026, 12, 22, 18, 30, tzinfo=TZ)
    records = {occurrence_id(reminder, morning): {
        "reminder_id": reminder["reminder_id"], "status": "done",
        "scheduled_at": morning.isoformat(),
    }}
    assert not confirm_skips_suppresses(reminder, evening, records)
    nxt = effective_next_occurrence(
        reminder, datetime(2026, 12, 22, 8, 0, tzinfo=TZ), records)
    assert nxt == evening
