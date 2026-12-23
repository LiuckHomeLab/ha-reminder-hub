# Reminder Hub 0.1.24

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
  Home Assistant, allarme sotto/sopra una soglia (es. batteria o
  livello bassi), con valore e unità mostrati in elenco.
- **Stati**: ✓ Ok, In arrivo (entro il preavviso), ⚠️ Scaduta,
  ❓ Da controllare (sensore non leggibile), più pausa e
  disattivata. Elenco ordinato per urgenza, con storico minimo
  per attività (fatto, rimandato, pausa, notifiche, con chi).
- **Notifica solo quando dovuto**: all'ingresso nel preavviso, alla
  scadenza o al superamento della soglia, una volta per ciclo, con
  pulsanti **Fatto** e **Rimanda 1 settimana**. Dopo Fatto la
  soglia si riarma solo quando il sensore torna normale, così non
  riallerta subito. Consegna fallita: retry dopo 15 minuti.
- **Azioni solo del destinatario effettivo**, come i promemoria:
  Fatto (aggiorna ultima esecuzione e prossima scadenza da
  intervallo; a data fissa completa l'attività), Rimanda
  1 giorno / 1 settimana / 1 mese, Pausa/Riprendi. Modifica del
  proprietario (admin solo su Tutti), privato mai modificabile da
  altri.
- **Servizi** `reminder_hub.maintenance_done`,
  `maintenance_snooze`, `maintenance_pause`, `maintenance_resume`
  per automazioni, con gli stessi permessi.
- **Store**: sezione manutenzioni versionata dentro lo store
  esistente; gli store precedenti migrano in modo sicuro senza
  toccare promemoria, occorrenze e storico. Nessun cambiamento al
  comportamento dei promemoria.
- Sensore riepilogo: nuovi attributi conteggio
  `maintenance_due_count`, `maintenance_check_count`,
  `maintenance_count` (solo numeri, nessun nome). Il badge
  personale include le manutenzioni scadute del destinatario.
