# Reminder Hub 0.1.7

- Corretta la cache del pannello: il tag dell'elemento pannello è ora versionato (`reminder-hub-panel-<versione>`), così una sessione frontend già aperta non resta bloccata sulla classe JavaScript della versione precedente nonostante il `?v=` aggiornato.
- La registrazione del pannello viene sostituita a ogni setup (rimozione + nuova registrazione), così reload dell'integrazione e aggiornamenti non lasciano `module_url`/tag vecchi.
- Nessuna modifica a promemoria, dati o notifiche.
