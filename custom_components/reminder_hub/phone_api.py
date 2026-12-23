"""API interna Reminder Hub per Habix Home (widget telefono).

Nessun servizio HA né comando websocket nuovo: l'oggetto viene
registrato da ``async_setup_entry`` in ``hass.data[DOMAIN]["phone_api"]``
e usato solo da altre integrazioni Habix nello stesso processo.
Reminder Hub resta proprietaria dei promemoria personali: qui si
riusano ``manager.async_list`` (stessa vista personale del pannello e
della card Notifiche: solo destinatario effettivo, niente bypass per
proprietario/admin/Tutti) e le azioni esistenti del manager
(``async_done``/``async_snooze`` su occorrenza), così multi-orario,
«salta gli altri di oggi», pausa e rimanda restano quelli di sempre.

Contratto (tutti i metodi sono coroutine):

- ``async_summary(user_id)`` ->
  ``{available, pending_count, today_count, items, next_today}`` dove
  ogni elemento è ``{id, title, due_label, due_at, state, can_done,
  can_snooze}``. ``id`` è il ``reminder_id``; ``items`` sono le
  occorrenze da gestire del destinatario (pending/snoozed, ordinate
  per orario programmato, max ``MAX_ITEMS``; un promemoria multi-orario
  con due occorrenze aperte compare due volte, ``due_at`` le distingue),
  ``next_today`` le prossime di oggi non ancora dovute (una per
  promemoria, come «Prossime oggi» della card, max ``MAX_NEXT_TODAY``,
  ``state="upcoming"``, azioni non disponibili). ``pending_count`` e
  ``today_count`` sono i totali prima del taglio delle liste.
  ``due_at`` è l'istante in cui l'occorrenza è (di nuovo) da gestire:
  ``snooze_until`` se rimandata, altrimenti l'orario programmato;
  ``due_label`` è la stessa informazione in italiano («alle 07:00»,
  «ieri 18:30», «rimandata alle 09:00»). Senza ``user_id`` non c'è
  vista personale: ``available=False`` e liste vuote.
- ``async_done(user_id, reminder_id)`` / ``async_snooze(user_id,
  reminder_id, minutes=60)`` -> summary aggiornato. Agiscono sulla
  più vecchia occorrenza aperta del promemoria (per Rimanda: la più
  vecchia non già rimandata); ``reminder_id`` accetta anche un
  ``occurrence_id`` esatto, se il chiamante lo conosce. Solo il
  destinatario effettivo può agire, verificato lato server dal
  manager: utente non destinatario -> ``PermissionError``;
  promemoria inesistente -> ``ValueError``; rimanda non consentito o
  minuti non validi -> ``ValueError`` (i minuti sono limitati dal
  manager a 5..1440). Idempotenti: se non c'è più nulla da gestire
  (già fatto, anche con auto-eliminazione dopo conferma, o già
  rimandata) ritornano il summary senza modificare nulla.
- ``async_create(user_id, title, message, due_at)`` -> dict
  ``{id, reminder_id, title, message, due_at, recipients,
  visibility}``: crea un promemoria personale **una tantum** per
  quell'utente (funzione Condividi di Habix Home), proprietario e
  unico destinatario tramite il suo telefono associato alla persona
  (mai gruppi, mai destinatari scelti dal chiamante), visibilità
  privata, conferma e rimanda attivi. ``due_at`` è un ``datetime``
  o una stringa ISO 8601: con fuso viene convertito nell'ora locale
  di Home Assistant, senza fuso è ora locale; deve essere nel
  futuro e i secondi sono arrotondati al minuto successivo.
  Validazione lato server nel manager: senza utente o utente
  sconosciuto -> ``PermissionError``; titolo vuoto/troppo lungo,
  nota troppo lunga, data non valida/passata o nessun telefono
  associato all'utente -> ``ValueError``.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

MAX_ITEMS = 20
MAX_NEXT_TODAY = 10
OPEN_STATUSES = ("pending", "snoozed")
_MONTHS_IT = (
    "gen", "feb", "mar", "apr", "mag", "giu",
    "lug", "ago", "set", "ott", "nov", "dic",
)


def _parse(value: Any) -> datetime | None:
    try:
        return datetime.fromisoformat(str(value)) if value else None
    except ValueError:
        return None


def due_label(when: datetime, now: datetime, snoozed: bool = False) -> str:
    """Etichetta italiana dell'istante dovuto, rispetto a oggi."""
    time = when.strftime("%H:%M")
    if when.date() == now.date():
        label = f"alle {time}"
    elif when.date() == now.date() + timedelta(days=1):
        label = f"domani {time}"
    elif when.date() == now.date() - timedelta(days=1):
        label = f"ieri {time}"
    else:
        label = f"{when.day} {_MONTHS_IT[when.month - 1]}"
        if when.year != now.year:
            label += f" {when.year}"
        label += f" {time}"
    return f"rimandata {label}" if snoozed else label


def _empty_summary() -> dict[str, Any]:
    return {
        "available": False,
        "pending_count": 0,
        "today_count": 0,
        "items": [],
        "next_today": [],
    }


class ReminderHubPhoneApi:
    """Riassunto personale e azioni Fatto/Rimanda per il widget."""

    def __init__(self, manager: Any) -> None:
        self._manager = manager

    async def async_summary(self, user_id: str | None) -> dict[str, Any]:
        if not user_id:
            return _empty_summary()
        # is_admin=False di proposito: la vista personale dipende solo
        # dall'essere destinatario effettivo, mai dal ruolo.
        data = await self._manager.async_list(user_id, False)
        now = _parse(data.get("now")) or datetime.now().astimezone()
        reminders = {
            r["reminder_id"]: r
            for r in data.get("reminders") or []
            if r.get("is_recipient") and r.get("enabled")
            and not r.get("is_paused")
        }
        open_occs = [
            o for o in data.get("occurrences") or []
            if o.get("status") in OPEN_STATUSES
            and o.get("reminder_id") in reminders
        ]
        open_occs.sort(key=lambda o: (
            _parse(o.get("scheduled_at")) or now,
            str(o.get("occurrence_id") or ""),
        ))
        items = []
        for occ in open_occs[:MAX_ITEMS]:
            reminder = reminders[occ["reminder_id"]]
            snoozed = occ.get("status") == "snoozed"
            due_at = (
                _parse(occ.get("snooze_until")) if snoozed else None
            ) or _parse(occ.get("scheduled_at")) or now
            items.append({
                "id": occ["reminder_id"],
                "title": str(reminder.get("title") or "Promemoria"),
                "due_label": due_label(due_at, now, snoozed=snoozed),
                "due_at": due_at.isoformat(),
                "state": occ["status"],
                "can_done": True,
                "can_snooze": bool(reminder.get("allow_snooze", True))
                and not snoozed,
            })
        # Prossime oggi: stessa regola della card Notifiche (next_at
        # lato server salta già pausa, saltate e «salta gli altri»),
        # senza duplicare un'occorrenza già da gestire.
        open_keys = {
            (o["reminder_id"], _parse(o.get("scheduled_at")))
            for o in open_occs
        }
        upcoming = []
        for reminder in reminders.values():
            next_at = _parse(reminder.get("next_at"))
            if next_at is None or next_at <= now:
                continue
            if next_at.date() != now.date():
                continue
            if (reminder["reminder_id"], next_at) in open_keys:
                continue
            upcoming.append((next_at, reminder))
        upcoming.sort(key=lambda pair: (
            pair[0], str(pair[1].get("title") or ""),
        ))
        next_today = [{
            "id": reminder["reminder_id"],
            "title": str(reminder.get("title") or "Promemoria"),
            "due_label": due_label(next_at, now),
            "due_at": next_at.isoformat(),
            "state": "upcoming",
            "can_done": False,
            "can_snooze": False,
        } for next_at, reminder in upcoming[:MAX_NEXT_TODAY]]
        return {
            "available": True,
            "pending_count": len(open_occs),
            "today_count": len(upcoming),
            "items": items,
            "next_today": next_today,
        }

    async def async_create(
        self,
        user_id: str | None,
        title: str,
        message: str | None,
        due_at: Any,
    ) -> dict[str, Any]:
        """Crea un promemoria personale una tantum per l'utente.

        Contratto Condividi: vedi docstring del modulo. La
        validazione (utente, telefono destinatario, titolo/nota,
        data futura e fuso) è lato server nel manager.
        """
        return await self._manager.async_create_personal_reminder(
            user_id, title, message, due_at
        )

    async def async_done(
        self, user_id: str | None, reminder_id: str
    ) -> dict[str, Any]:
        """Fatto sulla più vecchia occorrenza aperta; summary aggiornato."""
        target = await self._manager.async_phone_target(
            reminder_id, user_id, "done"
        )
        if target is not None:
            await self._manager.async_done(
                target["occurrence_id"], user_id, False
            )
        return await self.async_summary(user_id)

    async def async_snooze(
        self, user_id: str | None, reminder_id: str, minutes: int = 60
    ) -> dict[str, Any]:
        """Rimanda di ``minutes`` (default 60); summary aggiornato."""
        if isinstance(minutes, bool) or not isinstance(minutes, int):
            raise ValueError("minuti di rimanda non validi")
        target = await self._manager.async_phone_target(
            reminder_id, user_id, "snooze"
        )
        if target is not None:
            await self._manager.async_snooze(
                target["occurrence_id"], minutes, user_id, False
            )
        return await self.async_summary(user_id)
