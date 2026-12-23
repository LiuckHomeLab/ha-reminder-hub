# Reminder Hub 0.1.23

Backend per il widget telefono Habix Home: Reminder Hub resta
proprietaria dei promemoria personali ed espone in processo
`hass.data["reminder_hub"]["phone_api"]`, senza nuovi servizi o
comandi websocket.

- `async_summary(user_id)`: `{available, pending_count, today_count,
  items, next_today}` con elementi `{id, title, due_label, due_at,
  state, can_done, can_snooze}`. `items` sono le occorrenze da
  gestire del destinatario effettivo (max 20, ordinate per orario),
  `next_today` le prossime di oggi (max 10, una per promemoria come
  «Prossime oggi» della card); i conteggi sono i totali prima del
  taglio. Stessa vista personale di pannello e card Notifiche: pausa
  e disattivati esclusi, etichette orario in italiano.
- `async_done(user_id, reminder_id)` e
  `async_snooze(user_id, reminder_id, minutes=60)`: agiscono sulla
  più vecchia occorrenza aperta riusando manager, multi-orario,
  «salta gli altri di oggi» e rimanda esistenti; ritornano il summary
  aggiornato. Idempotenti: già fatto (anche con auto-eliminazione
  dopo conferma) o già rimandata = nessun cambiamento, nessun errore.
- Permessi lato server: solo il destinatario effettivo può agire,
  proprietario/admin/Tutti senza bypass. Non destinatario:
  `PermissionError`; promemoria inesistente o rimanda non consentito:
  `ValueError`.
- Cleanup all'unload per entry: `phone_api` viene rimossa solo con
  l'ultima entry, altrimenti ripunta a quella rimasta.
- Nessun cambiamento a pannello, card, notifiche, servizi o
  configurazione esistenti.
