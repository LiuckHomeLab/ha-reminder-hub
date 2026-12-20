# Reminder Hub 0.1.6

- Editor promemoria in **modale** a foglio dal basso, con Annulla/Salva sempre visibili; niente più editor sotto l'elenco.
- **Destinatari a menu a tendina** con selezione multipla e nomi leggibili (es. Telefono Luca, Famiglia); il servizio `notify.*` resta come dettaglio secondario.
- **Più orari nello stesso promemoria** (fino a 8): ogni orario crea un'occorrenza separata, con conferma Fatto/Rimanda separata. Esempio: Vitamina D alle 07:00 e alle 18:30 in un unico promemoria.
- Compatibilità: i promemoria esistenti con un solo orario continuano a funzionare senza migrazione; il campo `time` resta come primo orario. Per «ultimi giorni del mese» con più orari, un Fatto copre il mese per quella fascia oraria.
- Nessuna migrazione automatica dei promemoria esistenti: unire mattina/sera resta una scelta manuale dall'editor.
