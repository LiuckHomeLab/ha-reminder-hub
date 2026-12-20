# Reminder Hub 0.1.13

- **Rimanda a scelta**: 10 minuti / 1 ora / domani alla stessa ora dell'occorrenza, da pannello con orario risultante e conferma con «Annulla». Se domani coincide con la prossima occorrenza resta una sola occorrenza da fare. L'editor non ha più il campo «Rimanda (minuti)»: resta l'interruttore «Consenti rimanda».
- **Notifica**: azioni **Fatto / Rimanda 10 min / Rimanda 1 ora**.
- **Salta prossima**: salta la prima occorrenza non risolta (quella da fare, altrimenti la prossima futura) con conferma data/ora esatta e occorrenza successiva indicata; «Annulla salto» finché l'ora non passa. Nascosto per i promemoria una tantum.
- **Pausa per un periodo**: scelte rapide (fino a domani / 3 giorni / 1 settimana) o data precisa inclusa, ripresa automatica il giorno dopo alla prima occorrenza, nessuna notifica nel periodo e nessun recupero dopo. L'occorrenza già da fare viene chiusa come saltata. In pausa il promemoria esce da Oggi, resta visibile in Prossimi con «Riprendi ora» / «Cambia periodo», e in Gestione ⚙️ in sola lettura.
- **Permessi**: Rimanda, Salta, Pausa e le loro annullazioni sono solo del destinatario effettivo, lato server, senza bypass per proprietario/admin/Tutti. L'effetto è condiviso tra destinatari, come Fatto, e lo storico in Fatti registra chi ha fatto cosa («da Luca» / «da Giulia»).
- **Card Home**: un promemoria in pausa o con prossima occorrenza saltata non risulta «prossimo» né «da fare».
- Servizi nuovi `reminder_hub.skip_next`, `reminder_hub.pause`, `reminder_hub.resume`; `reminder_hub.snooze` accetta `choice` (`10m` / `1h` / `tomorrow`).
