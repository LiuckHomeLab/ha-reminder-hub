# Reminder Hub 0.1.11

- **Membri Famiglia letti dalla configurazione esistente**: se un gruppo notify è già configurato in Home Assistant con lo schema noto `notify_group_*`, Reminder Hub ne legge i servizi destinatari in-process e ricava le persone dai telefoni. Nessuna associazione manuale duplicata e nessuna dipendenza obbligatoria da Jarvis API o da un'altra specifica integrazione.
- In Gestione ⚙️ → Destinatari la card del gruppo mostra «Membri del gruppo» in modo evidente; per i gruppi letti dalla configurazione sono in sola lettura e si aggiornano modificando il gruppo dove è configurato. Per gli altri gruppi resta la selezione manuale dei nomi.
- Include le correzioni 0.1.9/0.1.10: telefoni con lo stesso modello non confusi, Doorbell Companion nascosto di default in creazione e selezione membri evidente.
