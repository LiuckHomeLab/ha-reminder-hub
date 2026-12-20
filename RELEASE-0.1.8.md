# Reminder Hub 0.1.8

- **Oggi / Prossimi / Fatti personali**: compaiono solo i promemoria in cui l'utente corrente è destinatario effettivo, anche se creati da altri e anche se visibili a Tutti in Gestione.
- **Fatto / Rimanda / Salta solo al destinatario**, applicato lato server su pannello, card, servizi e azioni dalla notifica (dispositivo riconosciuto). Proprietario, amministratore e visibilità Tutti non danno bypass.
- **Gestione ⚙️ separata** dal monitor personale: Promemoria (modifica/eliminazione secondo Privato/Tutti e proprietà) e Destinatari.
- **Telefoni**: persona riconosciuta automaticamente dal dispositivo, nessuna associazione manuale.
- **Gruppi** (es. Famiglia): persone associate in Reminder Hub da Gestione → Destinatari. Finché un gruppo non ha persone, i suoi promemoria non compaiono in Oggi e nessuno può confermarli dal pannello.
- **Altri servizi non personali** in sezione avanzata, con associazione persone facoltativa.
- **Visibile in creazione** per ogni destinatario in Gestione → Destinatari: telefoni e gruppi visibili di default, servizi tecnici nascosti; la tendina dell'editor mostra solo i visibili più quelli già selezionati.
- Card personale via websocket; entità riepilogo condivise con soli conteggi, senza titoli destinati ad altri.
- Include il fix cache pannello della 0.1.7 (tag elemento versionato e registrazione sostituita a ogni setup).

Dopo l'aggiornamento: associare una volta le persone al gruppo Famiglia in Gestione ⚙️ → Destinatari.
