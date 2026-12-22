<p align="center">
  <img src="custom_components/reminder_hub/brand/logo.png" alt="Reminder Hub" width="520">
</p>

# Reminder Hub

Promemoria configurabili da interfaccia per Home Assistant, senza automazioni sparse e senza YAML.

![Pannello Reminder Hub](docs/reminder-hub-panel.png)

## Funzioni

- **Pannello** in barra laterale: Oggi / Prossimi / Fatti **personali** (solo promemoria destinati a te, anche se creati da altri), **Gestione ⚙️ separata** con Promemoria e Destinatari, editor completo in modale, pulsante hamburger su mobile.
- **Card** `custom:reminder-hub-card`: prossimo promemoria e da fare **per l'utente corrente**, pulsante Fatto, tocco apre il pannello. In pausa o con prossima saltata non risulta prossimo né da fare.
- **Card Notifiche** `custom:reminder-hub-notifications-card`: plancia semplice con solo le notifiche dell'utente corrente, Da gestire con ✓ Fatto e Rimanda (10 minuti / 1 ora / domani), poi Prossime oggi.
- **Più orari** nello stesso promemoria (fino a 8): ogni orario è un'occorrenza separata con conferma Fatto/Rimanda separata (es. vitamina D mattina e sera in un unico promemoria). Opzione in creazione/modifica **«Se confermo un orario, salta gli altri di oggi»** (spenta di default): confermando il primo, gli altri dello stesso giorno non arrivano. I promemoria esistenti con un solo orario restano validi senza migrazione.
- **Ricorrenze**: ogni giorno, giorni scelti, settimanale, mensile, ultimi N giorni del mese (un solo «Fatto» copre il mese), ogni N giorni, una tantum; inizio e scadenza/fine opzionali.
- **Una tantum con auto-eliminazione**: elimina dopo invio, elimina dopo conferma Fatto, oppure conserva in Fatti.
- **Visibilità in Gestione**: solo **Privato** (solo il proprietario; nemmeno un admin) oppure **Tutti** (ogni utente autenticato lo vede in Gestione; modifica proprietario, admin escluso dai privati altrui). La visibilità non decide Oggi/Fatti né la conferma.
- **Destinatari notifica** a menu a tendina con nomi leggibili. I **telefoni** seguono automaticamente la persona collegata al dispositivo, senza associazione manuale. I **gruppi** già configurati in Home Assistant con schema noto (`notify_group_*`) vengono letti automaticamente, senza dipendenza da una specifica integrazione; gli altri si associano alle persone in **Gestione ⚙️ → Destinatari**; servizi tecnici e Doorbell Companion stanno solo in «Servizi avanzati e non personali». **Fatto/Rimanda/Salta/Pausa solo al destinatario effettivo**, lato server, senza bypass per proprietario/admin/Tutti. **Nessun default personale**: senza destinatari (o senza persone associate) il promemoria resta in Gestione, non compare in Oggi e non invia notifiche confermabili.
- **Visibile in creazione**: interruttore per ogni destinatario in Gestione → Destinatari. Telefoni e gruppi visibili di default, servizi tecnici nascosti; Doorbell Companion resta sempre nascosto in creazione, anche se una versione precedente lo aveva salvato visibile. La tendina dell'editor mostra solo i visibili più quelli già selezionati nel promemoria.
- **Rimanda a scelta**: 10 minuti / 1 ora / domani alla stessa ora dell'occorrenza, da pannello (con «Annulla» nella conferma) e da notifica (**Fatto / Rimanda 10 min / Rimanda 1 ora**, Home Assistant Companion). Nessuna durata impostata nell'editor: resta solo l'interruttore «Consenti rimanda». Conferma richiesta opzionale, insistenza se non confermato (ogni N minuti, massimo M volte).
- **Salta prossima**: salta la prima occorrenza non risolta con conferma data/ora, annullabile finché l'ora non passa; nascosto per gli una tantum. Le occorrenze successive restano regolari.
- **Pausa per un periodo**: fino a domani / 3 giorni / 1 settimana o data precisa inclusa, ripresa automatica il giorno dopo, nessuna notifica e nessun recupero; l'occorrenza da fare si chiude come saltata. Fuori da Oggi, visibile in Prossimi («Riprendi ora» / «Cambia periodo») e in Gestione in sola lettura. Effetto condiviso tra destinatari, come Fatto, con «da chi» nello storico.
- **Storico** eventi in Fatti con chi li ha fatti (fatto, saltato, rimandato, pausa, ripresa, auto-eliminato).
- **Entità riepilogo** `sensor.reminder_hub_prossimo` e `binary_sensor.reminder_hub_da_fare`: soli conteggi condivisi, nessun titolo personale.
- **Servizi** `reminder_hub.done`, `reminder_hub.skip`, `reminder_hub.snooze` (`choice`: `10m`/`1h`/`tomorrow`), `reminder_hub.skip_next`, `reminder_hub.pause`, `reminder_hub.resume` (solo destinatario effettivo) e `reminder_hub.import_reminders` (solo amministratori): crea/importa in blocco con risposta, validazione atomica e deduplica idempotente tramite `import_key` o `source_automation`+nome+orario; `update_existing` aggiorna invece di saltare.
- **Recupero dopo riavvio**: occorrenze perse nelle ultime ore configurabili (default 12) vengono notificate solo ad avvio completo di Home Assistant; se un servizio `notify.*` non è ancora registrato o un invio fallisce, retry con backoff (30 s → 15 min) solo verso i destinatari non raggiunti, senza segnare l'occorrenza come fatta finché la consegna non è completa. Le più vecchie non generano tempeste di notifiche.

## Migrazione manuale da automazioni

Crea i promemoria dal pannello scegliendo destinatari e visibilità, verifica con «Invia prova», poi disattiva la vecchia automazione.

Per migrazioni ripetibili un amministratore può chiamare `reminder_hub.import_reminders` con `reminders` (stessi campi dell'editor) e, facoltativamente, `update_existing: true`. La risposta riporta creati, aggiornati e saltati. Le vecchie automazioni non vengono toccate dal servizio: disattivale solo dopo aver verificato i promemoria importati.

## Installazione

Marketplace/HACS: aggiungi questo repository come integrazione personalizzata, installa, riavvia e aggiungi **Reminder Hub** da Impostazioni → Dispositivi e servizi. Scaricare non basta: va aggiunta come integrazione.

Manuale: copia `custom_components/reminder_hub` in `config/custom_components/`, riavvia e aggiungi l'integrazione.

## Limiti dichiarati

- Le azioni Fatto/Rimanda in notifica richiedono l'app Companion; senza, si conferma da pannello/card. Domani, Salta e Pausa si fanno dal pannello.
- I destinatari sono servizi `notify.*`: se i membri di un gruppo non sono leggibili dalla sua configurazione, va associato una volta alle persone in Gestione → Destinatari, altrimenti i suoi promemoria non compaiono nelle viste personali.
- L'auto-eliminazione «dopo invio» scatta solo a consegna completa verso tutti i destinatari configurati.
