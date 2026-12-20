# Reminder Hub 0.1.1

- Nuovo servizio amministratore `reminder_hub.import_reminders`: importazione/creazione in blocco con risposta, validazione atomica e deduplica idempotente tramite `import_key` oppure `source_automation`+nome+orario.
- `update_existing` aggiorna i promemoria già importati invece di saltarli; senza, le chiavi già presenti vengono saltate.
- Pannello: pulsante hamburger per aprire la barra laterale di Home Assistant su mobile e ritorno **⌂ Home** sempre visibile.
- Le vecchie automazioni non vengono modificate dal servizio di importazione.
