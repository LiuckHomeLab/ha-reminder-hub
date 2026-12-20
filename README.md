# Reminder Hub

Promemoria configurabili da interfaccia per Home Assistant, senza automazioni sparse e senza YAML.

![Pannello Reminder Hub](docs/reminder-hub-panel.png)

## Funzioni

- **Pannello** in barra laterale: Oggi / Prossimi / Tutti / Fatti, editor completo in modale, pulsante hamburger su mobile per aprire la barra laterale di Home Assistant.
- **Card** `custom:reminder-hub-card`: prossimo promemoria e da fare, pulsante Fatto, tocco apre il pannello.
- **Più orari** nello stesso promemoria (fino a 8): ogni orario è un'occorrenza separata con conferma Fatto/Rimanda separata (es. vitamina D mattina e sera in un unico promemoria). I promemoria esistenti con un solo orario restano validi senza migrazione.
- **Ricorrenze**: ogni giorno, giorni scelti, settimanale, mensile, ultimi N giorni del mese (un solo «Fatto» copre il mese), ogni N giorni, una tantum; inizio e scadenza/fine opzionali.
- **Una tantum con auto-eliminazione**: elimina dopo invio, elimina dopo conferma Fatto, oppure conserva in Fatti.
- **Visibilità**: solo **Privato** (solo il proprietario vede, modifica e conferma; nemmeno un admin) oppure **Tutti** (ogni utente autenticato vede e conferma; modifica solo proprietario, admin escluso dai privati altrui). Permessi applicati lato server su elenco, modifica, conferma e servizi.
- **Destinatari notifica** a menu a tendina con nomi leggibili, configurabili tra i servizi `notify.*` esistenti (il servizio tecnico è mostrato come dettaglio). **Nessun default personale**: senza destinatari il promemoria resta visibile in pannello/card ma non invia notifiche (segnalato in elenco).
- **Notifiche** con azioni **Fatto** e **Rimanda** (Home Assistant Companion), conferma richiesta opzionale, insistenza se non confermato (ogni N minuti, massimo M volte).
- **Storico** eventi (creato, dovuto, notificato, fatto, rimandato, saltato, auto-eliminato).
- **Entità riepilogo** `sensor.reminder_hub_prossimo` e `binary_sensor.reminder_hub_da_fare`: solo promemoria visibili a **Tutti** (i privati non compaiono in entità condivise).
- **Servizi** `reminder_hub.done`, `reminder_hub.skip`, `reminder_hub.snooze` e `reminder_hub.import_reminders` (solo amministratori): crea/importa in blocco con risposta, validazione atomica e deduplica idempotente tramite `import_key` o `source_automation`+nome+orario; `update_existing` aggiorna invece di saltare.
- **Recupero dopo riavvio**: occorrenze perse nelle ultime ore configurabili (default 12) vengono notificate solo ad avvio completo di Home Assistant; se un servizio `notify.*` non è ancora registrato o un invio fallisce, retry con backoff (30 s → 15 min) solo verso i destinatari non raggiunti, senza segnare l'occorrenza come fatta finché la consegna non è completa. Le più vecchie non generano tempeste di notifiche.

## Migrazione manuale da automazioni

Crea i promemoria dal pannello scegliendo destinatari e visibilità, verifica con «Invia prova», poi disattiva la vecchia automazione.

Per migrazioni ripetibili un amministratore può chiamare `reminder_hub.import_reminders` con `reminders` (stessi campi dell'editor) e, facoltativamente, `update_existing: true`. La risposta riporta creati, aggiornati e saltati. Le vecchie automazioni non vengono toccate dal servizio: disattivale solo dopo aver verificato i promemoria importati.

## Installazione

Marketplace/HACS: aggiungi questo repository come integrazione personalizzata, installa, riavvia e aggiungi **Reminder Hub** da Impostazioni → Dispositivi e servizi. Scaricare non basta: va aggiunta come integrazione.

Manuale: copia `custom_components/reminder_hub` in `config/custom_components/`, riavvia e aggiungi l'integrazione.

## Limiti dichiarati

- Le azioni Fatto/Rimanda in notifica richiedono l'app Companion; senza, si conferma da pannello/card.
- I destinatari sono servizi `notify.*`: scegli i telefoni coerenti con la visibilità (per un privato, il telefono del proprietario).
- L'auto-eliminazione «dopo invio» scatta solo a consegna completa verso tutti i destinatari configurati.
