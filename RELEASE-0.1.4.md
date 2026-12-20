# Reminder Hub 0.1.4

- Corretto il catch-up dopo riavvio: le occorrenze perse vengono processate solo ad avvio completo di Home Assistant, quando i servizi `notify.*` possono essere registrati.
- Se un servizio notify non è ancora disponibile o l'invio fallisce, la consegna viene riprovata con backoff (30 s, 1, 2, 5, 10, poi ogni 15 minuti) solo verso i destinatari non ancora raggiunti, senza duplicati verso chi ha già ricevuto.
- Un'occorrenza non viene più segnata come notificata/fatta e un promemoria una tantum non viene auto-eliminato finché la consegna a tutti i destinatari non è completa.
