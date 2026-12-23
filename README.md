<p align="center">
  <img src="custom_components/reminder_hub/brand/logo.png" alt="Reminder Hub" width="520">
</p>

# Reminder Hub

Promemoria configurabili da interfaccia per Home Assistant, senza automazioni
sparse e senza YAML. Ogni promemoria ha destinatari, ricorrenza e conferma
personale: in **Oggi** vedi solo quelli destinati a te, anche se creati da
altri, e solo il destinatario effettivo può premere **Fatto**, **Rimanda**,
**Salta** o **Pausa**.

![Pannello Reminder Hub](docs/reminder-hub-panel.png)

*Screenshot con dati di esempio.*

## Funzioni

- **Pannello in barra laterale**: schede **Oggi / Prossimi / Fatti** personali,
  **🔧 Manutenzioni** e **Gestione ⚙️** separata (Promemoria e Destinatari),
  con editor completo in modale e pulsante hamburger su mobile.
- **Più orari nello stesso promemoria** (fino a 8): ogni orario è
  un'occorrenza separata con conferma propria (es. vitamina mattina e sera).
  Opzione facoltativa **«Se confermo un orario, salta gli altri di oggi»**,
  spenta di default.
- **Ricorrenze**: ogni giorno, giorni scelti, settimanale, mensile, ultimi N
  giorni del mese (un solo «Fatto» copre il mese), ogni N giorni, una tantum;
  inizio e fine opzionali. Le una tantum possono eliminarsi dopo l'invio o
  dopo la conferma, oppure restare in Fatti.
- **Azioni del destinatario**: Fatto; Rimanda di 10 minuti, 1 ora o a domani
  alla stessa ora; Salta prossima (annullabile finché l'ora non passa); Pausa
  per un periodo con ripresa automatica. Conferma richiesta e insistenza
  (ripeti ogni N minuti, massimo M volte) sono opzionali per promemoria.
- **Destinatari a menu a tendina** con nomi leggibili. I telefoni seguono
  automaticamente la persona collegata al dispositivo; i gruppi già
  configurati in Home Assistant con schema noto vengono letti da soli, gli
  altri si associano alle persone in **Gestione ⚙️ → Destinatari**. Servizi
  tecnici e Doorbell Companion stanno in «Servizi avanzati e non personali» e
  non compaiono in creazione. Nessun destinatario di default: senza
  destinatari (o senza persone associate) il promemoria resta in Gestione e
  non invia notifiche confermabili.
- **Visibilità in Gestione**: **Privato** (solo il proprietario, nemmeno un
  amministratore) oppure **Tutti** (ogni utente autenticato). La visibilità
  non decide chi lo vede in Oggi né chi può confermarlo: quello dipende solo
  dai destinatari.
- **Storico** in Fatti con chi ha fatto cosa (fatto, saltato, rimandato,
  pausa, ripresa, auto-eliminato).
- **Recupero dopo riavvio**: le occorrenze perse nelle ultime ore
  configurabili (default 12) vengono notificate solo ad avvio completo, con
  retry verso i destinatari non raggiunti; quelle più vecchie non generano
  tempeste di notifiche.
- **Entità riepilogo** `sensor.reminder_hub_prossimo` e
  `binary_sensor.reminder_hub_da_fare`: soli conteggi condivisi, nessun
  titolo personale.

## Manutenzioni

Nella scheda **🔧 Manutenzioni** gestisci le attività ricorrenti di casa
(batterie, filtri, sale, brillantante, scadenze), senza automazioni sparse:

- Ogni attività ha nome, categoria e icona preset, **intervallo in giorni**
  e/o **data di scadenza**, ultima esecuzione, **preavviso** in giorni,
  orario notifica, note, destinatari e visibilità Privato/Tutti con le
  stesse regole dei promemoria. Nessuna attività e nessun destinatario di
  default: configuri tutto tu.
- **Sensore soglia opzionale**: scegli un sensore cercandolo per nome e
  imposta l'allarme sotto/sopra una soglia (es. livello sale o batteria
  bassi). In elenco vedi valore attuale e unità.
- **Stati**: ✓ Ok, In arrivo (entro il preavviso), ⚠️ Scaduta,
  ❓ Da controllare (sensore non leggibile), più pausa e disattivata.
- **Notifica solo quando dovuto**: all'ingresso nel preavviso, alla
  scadenza o al superamento della soglia, una volta per ciclo, con
  pulsanti **Fatto** e **Rimanda 1 settimana**.
- **Fatto** aggiorna ultima esecuzione e prossima scadenza (oggi +
  intervallo); a data fissa senza intervallo completa l'attività; con
  sensore, la soglia si riarma quando il valore torna normale.
  **Rimanda** 1 giorno / 1 settimana / 1 mese e **Pausa/Riprendi** sono
  solo del destinatario effettivo, come per i promemoria. Ogni attività
  conserva uno storico minimo (fatto, rimandato, pausa, notifiche, con chi).

## Card per le plance

![Card Notifiche Reminder Hub](docs/reminder-hub-notifications-card.png)

- `custom:reminder-hub-card`: prossimo promemoria e da fare per l'utente
  corrente, con pulsante Fatto; il tocco apre il pannello.
- `custom:reminder-hub-notifications-card`: plancia semplice con solo le tue
  notifiche, **Da gestire** con Fatto/Rimanda e poi **Prossime oggi**.

```yaml
type: custom:reminder-hub-notifications-card
title: Notifiche
```

## Installazione

**Marketplace / HACS** (repository personalizzato):

1. Aggiungi `LiuckHomeLab/ha-reminder-hub` come repository personalizzato,
   categoria **Integrazione**, e installa **Reminder Hub**.
2. Riavvia Home Assistant.
3. **Impostazioni → Dispositivi e servizi → Aggiungi integrazione →
   Reminder Hub**. Scaricare non basta: va aggiunta come integrazione.

**Manuale**: copia `custom_components/reminder_hub` in
`config/custom_components/`, riavvia e aggiungi l'integrazione come sopra.

Poi crea i promemoria dal pannello in barra laterale, scegliendo destinatari
e visibilità, e verifica con «Invia prova» prima di disattivare eventuali
vecchie automazioni.

## Servizi

`reminder_hub.done`, `reminder_hub.skip`, `reminder_hub.snooze`
(`choice`: `10m`/`1h`/`tomorrow`), `reminder_hub.skip_next`,
`reminder_hub.pause`, `reminder_hub.resume` — solo per il destinatario
effettivo. Per le manutenzioni: `reminder_hub.maintenance_done`,
`reminder_hub.maintenance_snooze` (`choice`: `1d`/`7d`/`30d`),
`reminder_hub.maintenance_pause`, `reminder_hub.maintenance_resume`,
stessi permessi. `reminder_hub.import_reminders` (solo amministratori) crea o
importa promemoria in blocco con risposta, validazione atomica e deduplica
tramite `import_key` o `source_automation`+nome+orario; `update_existing`
aggiorna invece di saltare. Le vecchie automazioni non vengono toccate:
disattivale solo dopo aver verificato i promemoria importati.

## Widget telefono (Habix Home)

Per il widget Habix Home l'integrazione espone in processo
`hass.data["reminder_hub"]["phone_api"]` (nessun servizio o comando
websocket nuovo): `async_summary(user_id)` con promemoria da gestire e
prossime di oggi **solo del destinatario effettivo**, e
`async_done(user_id, reminder_id)` /
`async_snooze(user_id, reminder_id, minutes=60)` idempotenti, che
ritornano il summary aggiornato. Permessi lato server come pannello e
notifiche: proprietario, admin e visibilità Tutti non danno bypass.
`async_create(user_id, title, message, due_at)` (funzione Condividi) crea
un promemoria personale una tantum per quell'utente, destinatario il suo
telefono associato alla persona, visibilità privata, e ritorna
`{id, reminder_id, title, message, due_at, recipients, visibility}`;
`due_at` datetime o ISO 8601 (con fuso convertito in ora locale, senza
fuso ora locale) deve essere nel futuro. Utente mancante/sconosciuto:
`PermissionError`; titolo/nota/data non validi o nessun telefono
associato: `ValueError`.

## Limiti

- Le azioni Fatto/Rimanda nelle notifiche richiedono l'app Home Assistant
  Companion; senza, si conferma da pannello o card. Rimanda a domani, Salta e
  Pausa si fanno dal pannello.
- Se i membri di un gruppo `notify.*` non sono leggibili dalla sua
  configurazione, il gruppo va associato una volta alle persone in
  Gestione → Destinatari, altrimenti i suoi promemoria non compaiono nelle
  viste personali.
- L'auto-eliminazione «dopo invio» scatta solo a consegna completa verso
  tutti i destinatari configurati.
