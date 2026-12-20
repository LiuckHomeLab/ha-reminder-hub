# Reminder Hub 0.1.9

- **Riconoscimento telefoni corretto**: il servizio `notify.mobile_app_*` viene associato al dispositivo solo tramite nome dispositivo o nome scelto dall'utente, mai tramite modello. Telefoni diversi con lo stesso modello non vengono più confusi: il telefono di Giulia non compare più come telefono di Luca.
- Se il nome dispositivo è ambiguo, Reminder Hub non indovina la persona.
- **Doorbell Companion nascosto di default** nella tendina destinatari di creazione; resta riattivabile da Gestione ⚙️ → Destinatari con «Visibile in creazione».
