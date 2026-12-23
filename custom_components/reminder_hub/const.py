"""Costanti per Reminder Hub."""

DOMAIN = "reminder_hub"
VERSION = "0.1.25"
FRONTEND_URL = "/reminder_hub"
PANEL_URL_PATH = "reminder-hub"
PANEL_ELEMENT = f"reminder-hub-panel-{VERSION.replace('.', '-')}"  # tag versionato: bypassa la classe vecchia già registrata nella sessione frontend
PANEL_TITLE = "Reminder Hub"
PANEL_ICON = "mdi:bell-ring-outline"
CARD_URL = "/reminder_hub/reminder-hub-card.js"
PANEL_URL = "/reminder_hub/reminder-hub-panel.js"
STORAGE_KEY = "reminder_hub.data"
STORAGE_VERSION = 1
PLATFORMS = ["sensor", "binary_sensor"]
ACTION_DONE_PREFIX = "REMINDER_HUB_DONE_"
ACTION_SNOOZE_PREFIX = "REMINDER_HUB_SNOOZE_"  # legacy: vecchie notifiche
ACTION_SNOOZE_10_PREFIX = "REMINDER_HUB_SNOOZE10_"
ACTION_SNOOZE_60_PREFIX = "REMINDER_HUB_SNOOZE60_"
ACTION_MAINT_DONE_PREFIX = "REMINDER_HUB_MAINT_DONE_"
ACTION_MAINT_SNOOZE_PREFIX = "REMINDER_HUB_MAINT_SNOOZE_"  # rimanda 1 settimana
