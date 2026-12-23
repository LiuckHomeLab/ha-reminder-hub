# Reminder Hub 0.1.25

Include tutto il contenuto della 0.1.24 (sezione Manutenzioni) più
il contratto di creazione per la funzione **Condividi** di Habix
Home. Installare direttamente questa versione.

## Condividi: creazione promemoria personale

`phone_api.async_create(user_id, title, message, due_at)` crea un
promemoria personale **una tantum** per quell'utente e ritorna
`{id, reminder_id, title, message, due_at, recipients,
visibility}`:

- proprietario e unico destinatario l'utente stesso, tramite il
  suo telefono associato alla persona (mai gruppi, mai destinatari
  scelti dal chiamante), visibilità privata, conferma e rimanda
  attivi;
- `due_at` datetime o stringa ISO 8601: con fuso convertito in ora
  locale di Home Assistant, senza fuso interpretato come ora
  locale; deve essere nel futuro, secondi arrotondati al minuto
  successivo;
- validazione lato server: senza utente o utente sconosciuto
  `PermissionError`; titolo vuoto/troppo lungo, nota troppo lunga,
  data non valida/passata o nessun telefono associato all'utente
  `ValueError`, senza creare nulla.

## Manutenzioni (dalla 0.1.24)

Nuova sezione **🔧 Manutenzioni** nel pannello: attività ricorrenti
generiche di casa (batterie, filtri, sale, brillantante, scadenze)
configurabili da interfaccia, senza nuova integrazione e senza
default personali.

- **Attività configurabili**: nome, categoria e icona preset,
  intervallo in giorni e/o data di scadenza, ultima esecuzione
  (la prossima scadenza si calcola dall'intervallo), preavviso in
  giorni, orario notifica, note, destinatari e visibilità
  Privato/Tutti con le stesse regole dei promemoria.
- **Sensore soglia opzionale**: sensore cercabile dall'elenco di
  Home Assistant, allarme sotto/sopra una soglia, valore e unità
  mostrati in elenco.
- **Stati**: ✓ Ok, In arrivo (entro il preavviso), ⚠️ Scaduta,
  ❓ Da controllare (sensore non leggibile), più pausa e
  disattivata; storico minimo per attività.
- **Notifica solo quando dovuto**: preavviso, scadenza o soglia,
  una volta per ciclo, pulsanti **Fatto** e **Rimanda
  1 settimana**; dopo Fatto la soglia si riarma quando il sensore
  torna normale; retry consegna dopo 15 minuti.
- **Azioni solo del destinatario effettivo**: Fatto (aggiorna
  ultima esecuzione e prossima scadenza), Rimanda
  1 giorno / 1 settimana / 1 mese, Pausa/Riprendi. Servizi
  `reminder_hub.maintenance_done/snooze/pause/resume`.
- **Store**: sezione manutenzioni versionata nello store
  esistente, migrazione sicura senza toccare promemoria,
  occorrenze e storico. Sensore riepilogo con conteggi
  manutenzioni; badge personale include le scadute del
  destinatario.
