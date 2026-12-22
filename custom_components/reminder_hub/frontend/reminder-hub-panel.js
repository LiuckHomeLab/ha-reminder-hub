// Reminder Hub Panel v0.1.20
// Editor in modale, destinatari a tendina con nomi leggibili, più orari
// nello stesso promemoria con conferma separata per occorrenza.
// Oggi/Prossimi/Fatti solo destinatario; Gestione ⚙️ separata.
// Rimanda 10 min/1 ora/domani, Salta prossima, Pausa per un periodo:
// azioni del destinatario in Oggi/Prossimi, sola lettura in Gestione.
// Telefoni: persona automatica. Gruppi: persone associate qui.
const ICONS = ["🔔","💊","☀️","💧","🐱","🐶","🗑️","🧺","🛒","📅","🏠","🚗","🌱","💡","📞","✉️","🎂","🏋️","📚","🧹"];
const DAYS = ["L","M","M","G","V","S","D"];
const RECURRENCES = [
  ["daily","Ogni giorno"],["weekdays","Giorni scelti"],["weekly","Ogni settimana"],
  ["monthly","Ogni mese"],["month_end","Ultimi giorni del mese"],
  ["interval","Ogni N giorni"],["once","Una tantum"],
];
const esc = (v) => String(v ?? "").replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;").replace(/"/g,"&quot;");
const fmtWhen = (iso) => {
  if (!iso) return "—";
  const d = new Date(iso), now = new Date();
  const sameDay = d.toDateString() === now.toDateString();
  const tomorrow = new Date(now); tomorrow.setDate(now.getDate()+1);
  const time = d.toLocaleTimeString("it-IT",{hour:"2-digit",minute:"2-digit"});
  if (sameDay) return `oggi ${time}`;
  if (d.toDateString() === tomorrow.toDateString()) return `domani ${time}`;
  return `${d.toLocaleDateString("it-IT",{weekday:"short",day:"numeric",month:"short"})} ${time}`;
};
const fmtDay = (isoDate) => {
  if (!isoDate) return "—";
  const d = new Date(`${String(isoDate).slice(0,10)}T12:00:00`);
  const now = new Date();
  if (d.toDateString() === now.toDateString()) return "oggi";
  const tomorrow = new Date(now); tomorrow.setDate(now.getDate()+1);
  if (d.toDateString() === tomorrow.toDateString()) return "domani";
  return d.toLocaleDateString("it-IT",{weekday:"short",day:"numeric",month:"short"});
};
const isoDateOf = (d) => `${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,"0")}-${String(d.getDate()).padStart(2,"0")}`;
// Prossima occorrenza dopo `after` (specchio della logica server, solo
// per anteprime: conferma pausa/salta mostra date già calcolate).
const nextOccurrenceAfter = (r, after) => {
  if (!r || r.enabled === false) return null;
  const times = reminderTimes(r);
  const matches = (day) => {
    const iso = isoDateOf(day);
    if (r.start_date && iso < r.start_date) return false;
    if (r.end_date && iso > r.end_date) return false;
    const dow = (day.getDay()+6)%7; // lunedì=0 come lato server
    switch (r.recurrence) {
      case "once": return r.once_date === iso;
      case "daily": return true;
      case "weekdays": case "weekly": return (r.days||[]).includes(dow);
      case "monthly": {
        const last = new Date(day.getFullYear(), day.getMonth()+1, 0).getDate();
        return day.getDate() === Math.min(Number(r.month_day||1), last);
      }
      case "month_end": {
        const last = new Date(day.getFullYear(), day.getMonth()+1, 0).getDate();
        return day.getDate() > last - Number(r.last_days||3);
      }
      case "interval": {
        if (!r.start_date) return true;
        const start = new Date(`${r.start_date}T12:00:00`);
        const diff = Math.round((new Date(iso+"T12:00:00") - start)/86400000);
        return diff >= 0 && diff % Number(r.interval_days||2) === 0;
      }
      default: return false;
    }
  };
  for (let offset = -1; offset <= 400; offset++) {
    const day = new Date(after); day.setDate(after.getDate()+offset);
    if (!matches(day)) continue;
    for (const hhmm of times) {
      const [h,m] = hhmm.split(":").map(Number);
      const when = new Date(day); when.setHours(h,m,0,0);
      if (when > after) return when;
    }
  }
  return null;
};
const pauseResumeAt = (r, untilIso) => {
  if (!untilIso) return null;
  const end = new Date(`${String(untilIso).slice(0,10)}T23:59:59`);
  return nextOccurrenceAfter(r, end);
};
const snoozeWhen = (choice, occ, now = new Date()) => {
  if (choice === "10m") return new Date(now.getTime()+10*60000);
  if (choice === "1h") return new Date(now.getTime()+60*60000);
  const scheduled = new Date(occ?.scheduled_at || now);
  const base = scheduled > now ? scheduled : now;
  const when = new Date(base); when.setDate(base.getDate()+1);
  when.setHours(scheduled.getHours(), scheduled.getMinutes(), 0, 0);
  return when;
};
const reminderTimes = (r) => {
  const raw = Array.isArray(r?.times) && r.times.length ? r.times : [r?.time || "09:00"];
  return [...new Set(raw.filter(Boolean))].sort();
};
const recurrenceLabel = (r) => ({
  daily:"Ogni giorno", weekdays:(r.days||[]).map(d=>DAYS[d]).join(" · ")||"Giorni scelti",
  weekly:"Ogni settimana", monthly:`Ogni mese il ${r.month_day}`,
  month_end:`Ultimi ${r.last_days} giorni del mese`, interval:`Ogni ${r.interval_days} giorni`,
  once:`Una tantum ${r.once_date||""}`,
}[r.recurrence] || r.recurrence);
const isDoorbellCompanion = (service) => String(service||"").replace(/^notify\./,"").includes("doorbell_companion");
const recipientFallbackName = (service) => {
  const name = String(service||"").replace(/^notify\./,"");
  const known = {famiglia:"Famiglia",google_assistant_sdk_custom:"Google Assistant",
    notify:"Notifica",persistent_notification:"Notifica persistente",send_message:"Invia messaggio"};
  if (known[name]) return known[name];
  if (name.startsWith("mobile_app_")) {
    const words = name.slice("mobile_app_".length).split("_").filter(Boolean);
    if (words.length===1 && /\d/.test(words[0])) return `Telefono (${words[0].toUpperCase()})`;
    return words.map(w=>w.charAt(0).toUpperCase()+w.slice(1)).join(" ") || "Telefono";
  }
  return name.split("_").filter(Boolean).map(w=>w.charAt(0).toUpperCase()+w.slice(1)).join(" ") || "Destinatario";
};

class ReminderHubPanel extends HTMLElement {
  constructor(){
    super(); this.attachShadow({mode:"open"});
    this._tab="today"; this._view="monitor"; this._manageTab="reminders";
    this._data=null; this._edit=null; this._error="";
    this._sheet=null; this._toast=null; this._toastTimer=null;
    this._recipientsOpen=false; this._focusEditor=false;
    this._onKeydown=(ev)=>{
      if(ev.key!=="Escape") return;
      if(this._sheet){ this._sheet=null; this._error=""; this._render(); return; }
      if(!this._edit) return;
      if(this._recipientsOpen){ this._syncDraft(); this._recipientsOpen=false; this._render(); }
      else { this._edit=null; this._error=""; this._render(); }
    };
  }
  connectedCallback(){ document.addEventListener("keydown",this._onKeydown); }
  disconnectedCallback(){ document.removeEventListener("keydown",this._onKeydown); if(this._toastTimer) clearTimeout(this._toastTimer); }
  set hass(hass){ this._hass=hass; this._syncMenu(); if(!this._data) this._load(); }
  set panel(panel){ this._panel=panel; }
  set narrow(narrow){ this._narrow=narrow; this._syncMenu(); }
  _isNarrow(){
    if(this._narrow!==undefined && this._narrow!==null) return Boolean(this._narrow);
    return window.matchMedia("(max-width: 870px)").matches;
  }
  _syncMenu(){
    const btn=this.shadowRoot?.querySelector("ha-menu-button");
    if(btn){ btn.hass=this._hass; btn.narrow=this._isNarrow(); }
    const bar=this.shadowRoot?.querySelector(".topbar");
    if(bar) bar.classList.toggle("visibile",this._isNarrow());
    const fallback=this.shadowRoot?.querySelector(".menu-fallback");
    if(fallback) fallback.style.display=customElements.get("ha-menu-button")?"none":"";
  }
  async _load(){
    try{ this._data = await this._hass.callWS({type:"reminder_hub/list"}); this._error=""; }
    catch(e){ this._error = e?.message || "Errore di caricamento"; }
    this._render();
  }
  _openOccurrences(){ return (this._data?.occurrences||[]).filter(o=>["pending","snoozed"].includes(o.status)); }
  _reminder(id){ return (this._data?.reminders||[]).find(r=>r.reminder_id===id); }
  _recipientOptions(){
    const raw=this._data?.notify_services||[];
    const options=raw.map(item=>{
      if(typeof item==="string"){
        const doorbell=isDoorbellCompanion(item);
        return {id:item,name:recipientFallbackName(item),service:`notify.${item}`,
          kind:item.startsWith("mobile_app_")?"phone":"group",people:[],user_ids:[],
          advanced:doorbell,visible_in_creation:!doorbell};
      }
      const doorbell=isDoorbellCompanion(item.id);
      return {id:item.id,name:item.name||recipientFallbackName(item.id),service:item.service||`notify.${item.id}`,
         kind:item.kind||(item.id.startsWith("mobile_app_")?"phone":"group"),
         people:item.people||[],user_ids:item.user_ids||[],automatic:Boolean(item.automatic),member_source:item.member_source||"manual",available:item.available!==false,
         advanced:Boolean(item.advanced)||item.kind==="other"||doorbell,
         // Un vecchio valore salvato non riattiva Doorbell Companion.
         visible_in_creation:doorbell?false:(item.visible_in_creation!==undefined?Boolean(item.visible_in_creation):item.kind!=="other")};
    });
    // Destinatari già salvati ma servizio temporaneamente assente: restano visibili.
    for(const id of this._edit?.recipients||[]){
      if(!options.some(o=>o.id===id)){
        const doorbell=isDoorbellCompanion(id);
        options.push({id,name:recipientFallbackName(id),service:`notify.${id}`,
          kind:id.startsWith("mobile_app_")?"phone":"group",people:[],user_ids:[],
          advanced:doorbell,visible_in_creation:false});
      }
    }
    const order={phone:0,group:1,other:2};
    return options.sort((a,b)=>Number(Boolean(a.advanced))-Number(Boolean(b.advanced))||(order[a.kind]??3)-(order[b.kind]??3)||a.name.localeCompare(b.name,"it")||a.id.localeCompare(b.id));
  }
  _blank(){
    return {title:"",message:"",icon:"🔔",enabled:true,time:"09:00",times:["09:00"],recurrence:"daily",days:[0,1,2,3,4,5,6],
      once_date:new Date().toISOString().slice(0,10),auto_delete:"none",month_day:1,last_days:3,interval_days:2,
      start_date:"",end_date:"",recipients:[],visibility:"all",require_confirmation:true,
      allow_snooze:true,confirm_skips_rest_of_day:false,insist_enabled:false,insist_every_minutes:30,insist_max:3};
  }
  _recipientNames(r){
    const options=new Map(this._recipientOptions().map(o=>[o.id,o.name]));
    return (r.recipients||[]).map(id=>options.get(id)||recipientFallbackName(id));
  }
  _peopleChips(people,current=true){
    return (people||[]).length
      ? people.map(person=>`<span class="tag">👤 ${esc(person.name)}${current&&person.id===this._data?.current_user_id?" · tu":""}</span>`).join(" ")
      : `<span class="tag">Nessuna persona</span>`;
  }
  _targetHtml(option){
    const people=this._data?.people||[];
    const selected=new Set(option.user_ids||[]);
    const canManage=Boolean(this._data?.can_manage_recipients);
    const doorbell=isDoorbellCompanion(option.id);
    const icon=doorbell?"🔔":option.kind==="phone"?"📱":option.kind==="group"?"👥":"⚠️";
    let note="", controls="";
    if(doorbell){
      note="Servizio del citofono: non è un telefono destinatario dei promemoria.";
    } else if(option.kind==="phone"){
      note=option.people?.length
        ? "Persona riconosciuta automaticamente dal telefono."
        : "Persona non riconosciuta: collega il telefono alla persona in Home Assistant.";
    } else if(option.kind==="group"){
      note=option.member_source==="configured"
        ? "Membri letti dalla configurazione del gruppo già presente in Home Assistant."
        : selected.size
          ? "Persone associate in Reminder Hub."
          : "⚠️ Associa le persone: finché è vuoto, nessuno lo vede in Oggi né può confermarlo.";
    } else {
      note=selected.size
        ? "Servizio avanzato con persone associate."
        : "Servizio non personale: senza persone, nessuno lo vede in Oggi né può confermarlo.";
    }
    const visibilityControl=`<div class="switch"><div><b>Visibile in creazione</b>
      <div class="small">${doorbell?"Sempre nascosto nella tendina destinatari.":"Compare nella tendina destinatari del nuovo promemoria."}</div></div>
      <button class="toggle ${option.visible_in_creation?"on":""}" data-act="recipient-visibility" data-service="${esc(option.id)}"
        aria-pressed="${Boolean(option.visible_in_creation)}" aria-label="Visibile in creazione ${esc(option.name)}" ${canManage&&!doorbell?"":"disabled"}></button></div>`;
    if(option.kind!=="phone" && option.member_source==="configured"){
      controls=`<div class="members-box">
        <div class="members-title">${option.kind==="group"?"Membri del gruppo":"Persone associate"}</div>
        <div class="people-picker">${this._peopleChips(option.people)}</div>
        <div class="small">Per cambiarli, modifica il gruppo dove è configurato: qui si aggiornano da soli.</div>
      </div>`;
    } else if(option.kind!=="phone" && canManage){
      const heading=option.kind==="group"?"Membri del gruppo":"Persone associate";
      controls=`<div class="members-box">
        <div class="members-title">${heading}</div>
        <div class="small">Tocca i nomi per aggiungerli o rimuoverli. La modifica si salva subito.</div>
        <div class="people-picker" aria-label="${heading} ${esc(option.name)}">
          ${people.length?people.map(person=>`<button class="chip member-chip ${selected.has(person.id)?"on":""}" data-act="associate" data-service="${esc(option.id)}" data-id="${esc(person.id)}" aria-pressed="${selected.has(person.id)}">${selected.has(person.id)?"✓":"＋"} ${esc(person.name)}</button>`).join(""):'<span class="small">Nessuna persona disponibile.</span>'}
        </div>
      </div>`;
    } else if(option.kind!=="phone"){
      controls=`<div class="members-box"><div class="members-title">${option.kind==="group"?"Membri del gruppo":"Persone associate"}</div><div class="small">Modificabile da un amministratore.</div></div>`;
    }
    return `<div class="item"><div class="icon">${icon}</div><div class="grow">
      <div class="title">${esc(option.name)} ${doorbell?'<span class="state later">Avanzato</span>':option.people?.length?'<span class="state done">✓</span>':'<span class="state due">Da associare</span>'}</div>
      <div class="small">${esc(option.service)}${option.available===false?" · servizio non disponibile ora":""}</div>
      <div class="small">${note}</div>
      ${option.kind==="phone"&&!doorbell?`<div class="occ-row">${this._peopleChips(option.people)}</div>`:""}
      ${controls}
      ${visibilityControl}
    </div></div>`;
  }
  _render(){
    const data=this._data, open=this._openOccurrences();
    const reminders=data?.reminders||[];
    const personal=reminders.filter(r=>r.is_recipient);
    const managed=reminders.filter(r=>r.can_manage);
    const today=new Date().toDateString();
    const doneToday=(data?.occurrences||[]).filter(o=>o.status==="done"&&o.resolved_at&&new Date(o.resolved_at).toDateString()===today);
    let listHtml="";
    if(this._view==="manage" && this._manageTab==="targets"){
      const options=this._recipientOptions();
      const main=options.filter(o=>!o.advanced);
      const other=options.filter(o=>o.advanced);
      listHtml=`<p class="muted">I telefoni seguono automaticamente la persona. Per i gruppi scegli qui chi ne fa parte.</p>`
        + (main.length?main.map(o=>this._targetHtml(o)).join(""):`<p class="muted">Nessun telefono o gruppo disponibile.</p>`)
        + (other.length?`<details class="advanced"><summary>Servizi avanzati e non personali (${other.length})</summary>${other.map(o=>this._targetHtml(o)).join("")}</details>`:"");
    } else if(this._view==="manage"){
      listHtml=managed.length?managed.map(r=>{
        const vis=r.visibility==="private"?"🔒 Privato":"🌐 Tutti";
        const names=this._recipientNames(r);
        const warn=!(r.recipients||[]).length
          ? "⚠️ nessun destinatario"
          : !(r.recipient_people||[]).length
            ? "⚠️ nessuna persona associata ai destinatari"
            : "";
        const pauseChip=r.is_paused
          ? `<div class="occ-row"><span class="state paused-s">⏸ In pausa fino a ${fmtDay(r.paused_until)}${r.paused_by_name?` · da ${esc(r.paused_by_name)}`:""}</span></div>` : "";
        const skipChip=!r.is_paused&&r.skipped_next
          ? `<div class="occ-row"><span class="state skipped-s">⏭ Saltata · ${fmtWhen(r.skipped_next.scheduled_at)}${r.skipped_next.by_name?` · da ${esc(r.skipped_next.by_name)}`:""}</span></div>` : "";
        const manageState=r.is_paused
          ? `<span class="state paused-s">Riprende ${r.resume_at?fmtDay(r.resume_at):"—"}</span>`
          : `<span class="state later">${r.enabled?fmtWhen(r.next_at):"Disattivo"}</span>`;
        return `<div class="item${r.is_paused?" paused":""}"><div class="icon">${esc(r.icon)}</div><div class="grow">
          <div class="title">${esc(r.title)}</div>
          <div class="small">${recurrenceLabel(r)} · ${reminderTimes(r).map(esc).join(" · ")} · ${vis}</div>
          <div class="small">Destinatari: ${names.length?names.map(esc).join(", "):"nessuno"}${warn?` · ${warn}`:""}</div>
          <div class="occ-row">${this._peopleChips(r.recipient_people)}</div>
          ${pauseChip}${skipChip}
        </div>
        ${manageState}
        ${r.can_edit?`<button class="ghost" data-act="edit" data-id="${r.reminder_id}">Modifica</button>`:""}
        ${r.can_delete?`<button class="danger" data-act="delete" data-id="${r.reminder_id}">Elimina</button>`:""}
        </div>`;
      }).join(""):`<p class="muted">Nessun promemoria da gestire.</p>`;
    } else if(this._tab==="done"){
      const hist=(data?.history||[]).filter(h=>["done","skipped","snoozed","paused","resumed","auto_deleted_after_send","auto_deleted_after_done"].includes(h.event));
      const histRow=(h)=>{
        const by=h.by_name?` · da ${esc(h.by_name)}`:"";
        const rows={
          done:["✓",`Fatto ${fmtWhen(h.scheduled_at||h.at)}${by}`],
          skipped:["⏭",`Saltata ${fmtWhen(h.scheduled_at)}${by} · ${fmtWhen(h.at)}`],
          snoozed:["⏰",`Rimandato a ${fmtWhen(h.snooze_until)}${by} · ${fmtWhen(h.at)}`],
          paused:["⏸",`In pausa fino a ${fmtDay(h.paused_until)}${by} · ${fmtWhen(h.at)}`],
          resumed:["▶",`Ripreso${by} · ${fmtWhen(h.at)}`],
          auto_deleted_after_send:["✓",`Inviato ed eliminato · ${fmtWhen(h.at)}`],
          auto_deleted_after_done:["✓",`Fatto ed eliminato${by} · ${fmtWhen(h.at)}`],
        };
        const [icon,text]=rows[h.event]||["✓",fmtWhen(h.at)];
        return `<div class="item"><div class="icon">${icon}</div><div class="grow"><div class="title">${esc(h.title)}</div><div class="small">${text}</div></div></div>`;
      };
      listHtml = hist.length ? hist.map(histRow).join("")
        : `<p class="muted">Nessun promemoria fatto.</p>`;
    } else {
      const items = personal.filter(r=>{
        if(this._tab==="upcoming") return r.enabled;
        // In pausa: fuori da Oggi, visibile in Prossimi.
        if(r.is_paused) return false;
        return r.enabled && (open.some(o=>o.reminder_id===r.reminder_id) || (r.next_at && new Date(r.next_at).toDateString()===today) || doneToday.some(o=>o.reminder_id===r.reminder_id));
      });
      listHtml = items.length ? items.map(r=>{
        const occs=open.filter(o=>o.reminder_id===r.reminder_id)
          .sort((a,b)=>String(a.scheduled_at).localeCompare(String(b.scheduled_at)));
        const dones=doneToday.filter(o=>o.reminder_id===r.reminder_id)
          .sort((a,b)=>String(a.scheduled_at).localeCompare(String(b.scheduled_at)));
        if(r.is_paused){
          return `<div class="item paused"><div class="icon">${esc(r.icon)}</div><div class="grow">
            <div class="title">${esc(r.title)}</div>
            <div class="small">${recurrenceLabel(r)} · ${reminderTimes(r).map(esc).join(" · ")}</div>
            <div class="occ-row"><span class="state paused-s">⏸ In pausa fino a ${fmtDay(r.paused_until)}${r.paused_by_name?` · da ${esc(r.paused_by_name)}`:""}</span></div>
            <div class="occ-row"><span class="state later">Riprende ${r.resume_at?fmtWhen(r.resume_at):"—"}</span></div>
            ${r.can_confirm?`<div class="actions"><button class="main" data-act="resume" data-id="${r.reminder_id}">▶ Riprendi ora</button><button class="main ghost" data-act="pause-open" data-id="${r.reminder_id}">Cambia periodo</button></div>`:""}
          </div><span class="state paused-s">⏸ Pausa</span></div>`;
        }
        const state = occs.length ? `<span class="state due">${occs.length} da fare</span>`
          : dones.length && this._tab==="today" ? `<span class="state done">✓ Fatto</span>`
          : `<span class="state later">${r.enabled?fmtWhen(r.next_at):"Disattivo"}</span>`;
        const occRows = occs.map(occ=>`<div class="occ-row">
            <span class="state due">${occ.status==="snoozed"?`Rimandato · ${fmtWhen(occ.snooze_until)}`:`Da fare · ${fmtWhen(occ.scheduled_at)}`}</span>
          </div>
          ${r.can_confirm?`<div class="actions"><button class="main" data-act="done" data-id="${occ.occurrence_id}">✓ Fatto</button>${r.allow_snooze?`<button class="main ghost" data-act="snooze-open" data-id="${occ.occurrence_id}" data-reminder="${r.reminder_id}">Rimanda ▾</button>`:""}</div>`:""}`).join("");
        const doneRows = this._tab==="today" ? dones.map(done=>`<div class="occ-row"><span class="state done">✓ Fatto · ${fmtWhen(done.scheduled_at)}</span></div>`).join("") : "";
        const nextRows = !occs.length ? `
          ${r.skipped_next?`<div class="occ-row"><span class="state skipped-s">⏭ Saltata · ${fmtWhen(r.skipped_next.scheduled_at)}${r.skipped_next.by_name?` · da ${esc(r.skipped_next.by_name)}`:""}</span></div>`:""}
          <div class="occ-row"><span class="state later">Prossima · ${fmtWhen(r.next_at)}</span></div>` : "";
        // Salta prossima: nascosto una tantum; con salto futuro
        // diventa Annulla salto. Pausa sempre al destinatario.
        const skipBtn = r.skipped_next?.occurrence_id
          ? `<button class="ghost sm" data-act="unskip" data-id="${r.skipped_next.occurrence_id}">↩ Annulla salto</button>`
          : (r.recurrence!=="once" && r.skip_target)
            ? `<button class="ghost sm" data-act="skip-open" data-id="${r.reminder_id}">⏭ Salta prossima</button>` : "";
        const secondRow = r.can_confirm
          ? `<div class="actions2">${skipBtn}<button class="ghost sm" data-act="pause-open" data-id="${r.reminder_id}">⏸ Pausa…</button></div>` : "";
        return `<div class="item"><div class="icon">${esc(r.icon)}</div><div class="grow">
          <div class="title">${esc(r.title)}</div>
          <div class="small">${recurrenceLabel(r)} · ${reminderTimes(r).map(esc).join(" · ")}</div>
          <div class="occ-row">${this._peopleChips(r.recipient_people)}</div>
          ${doneRows}${occRows}${nextRows}${secondRow}</div>
          ${state}
        </div>`;
      }).join("") : `<p class="muted">Nessun promemoria per te qui.</p>`;
    }
    this.shadowRoot.innerHTML=`<style>
      :host{display:block;background:#0b0f14;color:#f4f7fa;font-family:Inter,system-ui,sans-serif;min-height:100%}
      *{box-sizing:border-box}
      .wrap{max-width:980px;margin:auto;padding:22px}.top{display:flex;justify-content:space-between;align-items:center;gap:14px;flex-wrap:wrap}
      .topbar{display:none;align-items:center;gap:8px;margin-bottom:10px}.topbar.visibile{display:flex}
      .menu-fallback{width:44px;height:44px;padding:0;display:none;place-items:center;background:transparent;color:#fff;font-size:24px}
      .topbar.visibile .menu-fallback{display:grid}
      .brand{display:flex;gap:13px;align-items:center}.logo{width:50px;height:50px;border-radius:15px;background:#f4f6f8;display:grid;place-items:center;font-size:26px;flex:none}.logo svg{width:40px;height:40px;display:block}
      .muted,.small{color:#9fb0c0}.small{font-size:13px;margin-top:3px;line-height:1.45}
      button{border:0;border-radius:999px;padding:10px 16px;background:#ffb020;color:#201400;font-weight:800;cursor:pointer;font:inherit}
      button.ghost{background:#1b2633;color:#fff;border:1px solid #2b3a4a}
      button.danger{background:transparent;color:#ff8a8a;border:1px solid #5a2b2b}
      .card{background:#141d28;border:1px solid #243243;border-radius:22px;padding:18px;margin-top:18px}
      .tabs{display:flex;gap:8px;flex-wrap:wrap;margin:14px 0}.chip{padding:8px 12px;border-radius:999px;background:#1e2a39;color:#cbd8e5;font-weight:700;cursor:pointer;border:0}
      .chip.on{background:#ffb020;color:#201400}
      .item{display:flex;gap:12px;align-items:flex-start;padding:14px;border:1px solid #26364a;border-radius:17px;margin:10px 0;background:#101923;flex-wrap:wrap}
      .icon{width:46px;height:46px;border-radius:14px;display:grid;place-items:center;font-size:23px;background:#24344a;flex:none}
      .grow{flex:1;min-width:180px}.title{font-weight:850}
      .state{font-size:12px;font-weight:850;padding:6px 9px;border-radius:999px;white-space:nowrap}.due{background:#4a2b10;color:#ffb86b}
      .done{background:#123d2b;color:#63e6a4}.later{background:#26344a;color:#b9c9dc}
      .paused-s{background:#2e2447;color:#c4b5fd}
      .skipped-s{background:#26344a;color:#b9c9dc;text-decoration:line-through}
      .item.paused{opacity:.85;border-style:dashed}
      .actions{display:flex;gap:8px;flex-wrap:wrap;margin-top:11px}
      .actions .main{flex:1;min-width:118px;padding:12px 10px}
      .actions2{display:flex;gap:8px;flex-wrap:wrap;margin-top:8px}
      .actions2 button{flex:1;min-width:118px}
      button.sm{padding:8px 13px;font-size:14px}
      .sheet-opt{display:flex;align-items:center;gap:12px;width:100%;text-align:left;background:#101923;border:1px solid #26364a;color:#fff;border-radius:16px;padding:15px 16px;margin-top:10px;font-weight:800}
      .sheet-opt .when{margin-left:auto;color:#ffb86b;font-weight:850;white-space:nowrap}
      .sheet-opt small{display:block;color:#9fb0c0;font-weight:600;margin-top:2px}
      .presets{display:flex;gap:8px;flex-wrap:wrap;margin-top:12px}
      .presets button{background:#1e2a39;color:#cbd8e5}
      .presets button.on{background:#ffb020;color:#201400}
      .computed{background:#171208;border:1px solid #4a3a16;border-radius:15px;padding:13px 14px;margin-top:14px;font-size:14px}
      .computed b{color:#ffb86b}
      .toast{background:#123d2b;border:1px solid #1f6b4a;color:#c9f5dd;border-radius:14px;padding:12px 14px;margin-top:12px;font-size:14px;display:flex;gap:10px;align-items:center;flex-wrap:wrap}
      .toast b{color:#63e6a4}.toast button{margin-left:auto;background:transparent;color:#63e6a4;padding:4px 8px}
      .occ-row{display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin-top:9px}
      .occ-actions{display:inline-flex;gap:7px;flex-wrap:wrap}.occ-actions button{padding:7px 12px}
      .head-actions{display:flex;gap:10px;align-items:center;flex-wrap:wrap}
      .gear{width:48px;height:48px;padding:0;display:grid;place-items:center;background:#1b2633;color:#fff;border:1px solid #2b3a4a;font-size:23px}
      .people-picker{display:flex;gap:8px;flex-wrap:wrap;margin-top:11px}
      .members-box{margin-top:13px;padding:13px;border:1px solid #4a3a16;border-radius:15px;background:#1b160c}
      .members-title{font-weight:900}
      .member-chip{min-height:44px;padding:10px 15px;border:1px solid #3a4a5f}
      .advanced{margin-top:16px;border:1px solid #3a2d16;border-radius:16px;padding:12px;background:#171208}
      .advanced summary{cursor:pointer;font-weight:850;color:#ffb86b}
      .manage-head{display:flex;align-items:center;gap:12px;flex-wrap:wrap}.manage-head h2{margin:0;flex:1}
      .error{background:#4a1717;border:1px solid #8a2b2b;padding:12px;border-radius:14px;margin-top:14px}
      label{display:block;font-size:12px;letter-spacing:.07em;text-transform:uppercase;color:#91a5ba;font-weight:850;margin:16px 0 7px}
      input,select,textarea{width:100%;background:#0e1621;border:1px solid #2a3a4f;color:#fff;border-radius:13px;padding:12px;font:inherit;font-size:16px}
      .row{display:grid;grid-template-columns:1fr 1fr;gap:12px}@media(max-width:720px){.row{grid-template-columns:1fr}.wrap{padding:14px}}
      .days,.icons{display:flex;gap:7px;flex-wrap:wrap}.day{width:40px;height:40px;border-radius:50%;display:grid;place-items:center;background:#1e2a39;font-weight:800;cursor:pointer;border:0;color:#fff;padding:0}
      .day.on{background:#ffb020;color:#201400}.icons button{background:#1e2a39;font-size:20px;padding:9px 11px}.icons button.on{outline:2px solid #ffb020}
      .seg{display:flex;gap:8px}.seg button{flex:1}
      .times{display:grid;gap:8px}.time-row{display:flex;gap:8px;align-items:center}
      .time-row input{flex:1}.time-remove{width:44px;height:44px;padding:0;flex:none}
      .add-time{justify-self:start;background:#1b2633;color:#fff;border:1px solid #2b3a4a}
      .dropdown{position:relative}
      .drop-btn{width:100%;display:flex;align-items:center;gap:8px;text-align:left;background:#0e1621;border:1px solid #2a3a4f;color:#fff;border-radius:13px;padding:10px 12px;font-size:15px;flex-wrap:wrap}
      .drop-btn .chev{margin-left:auto;color:#9fb0c0}
      .tag{background:#26344a;border-radius:999px;padding:5px 10px;font-weight:750;font-size:13px;white-space:nowrap}
      .menu-list{margin-top:8px;background:#0e1621;border:1px solid #2a3a4f;border-radius:14px;overflow:hidden;max-height:320px;overflow-y:auto}
      .opt{display:flex;align-items:center;gap:11px;width:100%;padding:13px 14px;cursor:pointer;border:0;border-top:1px solid #1c2939;background:transparent;color:#fff;text-align:left;border-radius:0}
      .opt:first-child{border-top:0}.opt .check{margin-left:auto;color:#ffb020;font-weight:900;visibility:hidden}
      .opt.sel{background:#182636}.opt.sel .check{visibility:visible}
      .opt-name{font-weight:800}.opt .sub{color:#9fb0c0;font-size:12px;margin-top:2px}
      .switch{display:flex;justify-content:space-between;gap:12px;align-items:center;padding:13px 0;border-top:1px solid #243243}
      .toggle{width:52px;height:30px;border-radius:99px;background:#2b3a4a;position:relative;flex:none;cursor:pointer;border:0;padding:0}
      .toggle::after{content:"";position:absolute;top:3px;left:3px;width:24px;height:24px;border-radius:50%;background:#cbd8e5;transition:.15s}
      .toggle.on{background:#ffb020}.toggle.on::after{left:25px;background:#201400}
      .phone{background:#05080c;border:1px solid #2b3a4a;border-radius:22px;padding:13px;margin-top:16px}
      .notif{background:#1c2735;border-radius:17px;padding:14px}.actions{display:flex;gap:16px;color:#ffb86b;font-weight:850;margin-top:10px;font-size:14px}
      .scrim{position:fixed;inset:0;background:rgba(0,0,0,.58);backdrop-filter:blur(2px);z-index:20}
      .sheet{position:fixed;z-index:21;left:50%;transform:translateX(-50%);bottom:0;top:44px;width:min(820px,100%);background:#111a26;border:1px solid #2a3a4f;border-bottom:0;border-radius:26px 26px 0 0;display:flex;flex-direction:column;box-shadow:0 -18px 50px rgba(0,0,0,.5)}
      @media(min-width:721px){.sheet{top:24px;border-radius:26px;border-bottom:1px solid #2a3a4f;bottom:24px}}
      .handle{width:44px;height:5px;border-radius:99px;background:#3a4c63;margin:10px auto 4px;flex:none}
      .sheet-head{display:flex;align-items:center;gap:12px;padding:8px 18px 12px;border-bottom:1px solid #243243;flex:none}
      .sheet-head h2{margin:0;font-size:22px;flex:1}
      .x{width:40px;height:40px;border-radius:50%;border:1px solid #2b3a4a;background:#1b2633;color:#fff;font-size:18px;padding:0;flex:none}
      .sheet-body{overflow-y:auto;padding:6px 18px 18px}
      .sheet-foot{flex:none;display:flex;gap:10px;padding:13px 18px calc(13px + env(safe-area-inset-bottom));border-top:1px solid #243243;background:#111a26;flex-wrap:wrap}
      .sheet-foot .save{flex:1;min-width:140px}
    </style><main class="wrap">
      <nav class="topbar" aria-label="Navigazione pannello">
        <ha-menu-button></ha-menu-button>
        <button class="menu-fallback" data-act="menu" aria-label="Apri menu">☰</button>
      </nav>
      <header class="top"><div class="brand"><div class="logo"><svg viewBox="0 0 100 100" aria-hidden="true"><defs><linearGradient id="rh-grad" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#0091c9"/><stop offset="1" stop-color="#673ab7"/></linearGradient></defs><path d="M50 27 V19" fill="none" stroke="url(#rh-grad)" stroke-width="9.5" stroke-linecap="round"/><path d="M31 74 V51 C31 34 39 27 50 27 C61 27 69 34 69 51 V74" fill="none" stroke="url(#rh-grad)" stroke-width="9.5" stroke-linecap="round" stroke-linejoin="round"/><path d="M23 74 H77" fill="none" stroke="#f5b301" stroke-width="9" stroke-linecap="round"/><path d="M42 83 Q50 90 58 83" fill="none" stroke="url(#rh-grad)" stroke-width="7.5" opacity=".55" stroke-linecap="round"/></svg></div><div>
        <h1 style="margin:0">Reminder Hub</h1></div></div>
        <div class="head-actions">
          <button data-act="new">＋ Nuovo promemoria</button>
          <button class="gear" data-act="manage" aria-label="Apri Gestione" title="Gestione">⚙️</button>
        </div></header>
      ${this._error&&!this._edit&&!this._sheet?`<div class="error">${esc(this._error)}</div>`:""}
      ${this._toast?`<div class="toast" role="status"><span>⏰ Rimandato a <b>${esc(this._toast.label)}</b></span><button data-act="unsnooze" data-id="${this._toast.occurrence_id}">Annulla</button></div>`:""}
      ${this._view==="manage"?`<section class="card" aria-label="Gestione Reminder Hub">
        <div class="manage-head"><button class="ghost" data-act="monitor" aria-label="Torna ai promemoria">←</button>
          <h2>⚙️ Gestione</h2></div>
        <div class="small">Separata dai promemoria destinati a te.</div>
        <div class="tabs">${[["reminders","Promemoria"],["targets","Destinatari"]].map(([k,l])=>`<button class="chip ${this._manageTab===k?"on":""}" data-act="manage-tab" data-id="${k}">${l}</button>`).join("")}</div>
        ${listHtml}
      </section>`:`<section class="card">
        <div class="tabs">${[["today","Oggi"],["upcoming","Prossimi"],["done","Fatti"]].map(([k,l])=>`<button class="chip ${this._tab===k?"on":""}" data-act="tab" data-id="${k}">${l}</button>`).join("")}</div>
        <div class="small">Solo promemoria destinati a te, anche se creati da altri.</div>
        ${listHtml}
      </section>`}
      ${this._edit?this._editorHtml():""}
      ${this._sheet?this._sheetHtml():""}
    </main>`;
    this.shadowRoot.querySelectorAll("[data-act]").forEach(el=>el.addEventListener("click",()=>this._action(el.dataset.act,el.dataset.id,el.dataset)));
    this._syncMenu();
    if(this._edit) this._bindEditor();
    if(this._sheet) this._bindSheet();
  }
  _sheetHtml(){
    const sheet=this._sheet, r=this._reminder(sheet.reminder_id);
    if(!r) return "";
    const people=(r.recipient_people||[]).map(person=>esc(person.name)).join(", ");
    let title="", body="", foot="";
    if(sheet.kind==="snooze"){
      const occ=(this._data?.occurrences||[]).find(o=>o.occurrence_id===sheet.occurrence_id);
      title=`Rimanda ${esc(r.icon)} ${esc(r.title)}`;
      const options=[["10m","10 minuti",""],["1h","1 ora",""],["tomorrow","Domani","stessa ora dell'occorrenza"]];
      body=`<div class="small">Da fare · ${fmtWhen(occ?.scheduled_at)}${people?` · destinatari: ${people}`:""}</div>`
        + options.map(([choice,label,sub])=>`<button class="sheet-opt" data-snooze-choice="${choice}"><span>${label}${sub?`<small>${sub}</small>`:""}</span><span class="when">${fmtWhen(snoozeWhen(choice,occ).toISOString())}</span></button>`).join("")
        + `<div class="computed">Le altre occorrenze restano separate e arrivano regolarmente. L'insistenza su questa occorrenza si ferma.</div>`;
      foot=`<button class="ghost save" data-act="sheet-cancel">Annulla</button>`;
    } else if(sheet.kind==="skip"){
      const target=r.skip_target;
      title="⏭ Saltare questa occorrenza?";
      body=`<div class="computed"><b>${esc(r.icon)} ${esc(r.title)} · ${fmtWhen(target?.scheduled_at)}</b><br>
        Nessuna notifica per questa occorrenza.${target?.following_at?`<br>La successiva resta: <b>${fmtWhen(target.following_at)}</b>.`:""}</div>
        <div class="small" style="margin-top:10px">Vale per tutti i destinatari${people?` (${people})`:""}, come Fatto. Resta registrata in Fatti come saltata, con chi l'ha saltata.</div>`;
      foot=`<button class="ghost" data-act="sheet-cancel">Annulla</button>
        <button class="save" data-act="skip-confirm" data-id="${r.reminder_id}">⏭ Salta ${fmtWhen(target?.scheduled_at)}</button>`;
    } else if(sheet.kind==="pause"){
      title=r.is_paused?"⏸ Cambia periodo di pausa":"⏸ Metti in pausa";
      const presets=[[1,"Fino a domani"],[3,"3 giorni"],[7,"1 settimana"],[0,"Scegli data…"]];
      const resume=pauseResumeAt(r,sheet.until);
      body=`<div class="small">${esc(r.icon)} ${esc(r.title)} · ${recurrenceLabel(r)} ${reminderTimes(r).map(esc).join(" · ")}</div>
        <div class="presets">${presets.map(([days,label])=>`<button data-pause-preset="${days}" class="${sheet.preset===days?"on":""}">${label}</button>`).join("")}</div>
        <label>In pausa fino al (incluso)</label>
        <input id="pause-until" type="date" value="${esc(sheet.until)}" min="${isoDateOf(new Date())}">
        <div class="computed">Nessuna notifica fino a <b>${fmtDay(sheet.until)}</b>.${resume?`<br>Riprende automaticamente <b>${fmtWhen(resume.toISOString())}</b>.`:""}</div>
        <div class="small" style="margin-top:10px">${r.is_paused?"":"L'occorrenza già da fare viene chiusa come saltata. "}La pausa vale per tutti i destinatari${people?` (${people})`:""}: non arriva nessuna notifica a nessuno.</div>`;
      foot=`<button class="ghost" data-act="sheet-cancel">Annulla</button>
        <button class="save" data-act="pause-confirm" data-id="${r.reminder_id}">⏸ ${r.is_paused?"Salva periodo":"Metti in pausa"}</button>`;
    }
    return `<div class="scrim" data-act="sheet-cancel"></div>
    <section class="sheet" role="dialog" aria-modal="true" aria-label="${esc(title)}">
      <div class="handle"></div>
      <div class="sheet-head"><h2>${title}</h2>
        <button class="x" data-act="sheet-cancel" aria-label="Chiudi">✕</button></div>
      <div class="sheet-body">
      ${this._error?`<div class="error">${esc(this._error)}</div>`:""}
      ${body}
      </div>
      <div class="sheet-foot">${foot}</div>
    </section>`;
  }
  _bindSheet(){
    const root=this.shadowRoot, sheet=this._sheet;
    root.querySelectorAll("[data-snooze-choice]").forEach(btn=>btn.addEventListener("click",()=>this._action("snooze-choice",sheet.occurrence_id,{choice:btn.dataset.snoozeChoice,reminder:sheet.reminder_id})));
    root.querySelectorAll("[data-pause-preset]").forEach(btn=>btn.addEventListener("click",()=>{
      const days=Number(btn.dataset.pausePreset);
      sheet.preset=days;
      if(days>0){ const until=new Date(); until.setDate(until.getDate()+days); sheet.until=isoDateOf(until); }
      this._render();
    }));
    root.querySelector("#pause-until")?.addEventListener("change",(ev)=>{
      sheet.until=ev.target.value; sheet.preset=0; this._render();
    });
  }
  _showToast(occurrenceId,label){
    this._toast={occurrence_id:occurrenceId,label};
    if(this._toastTimer) clearTimeout(this._toastTimer);
    this._toastTimer=setTimeout(()=>{ this._toast=null; this._render(); },8000);
  }
  _editorHtml(){
    const r=this._edit, allOptions=this._recipientOptions();
    const recip=new Set(r.recipients||[]);
    const options=allOptions.filter(o=>o.visible_in_creation||recip.has(o.id));
    const chosen=allOptions.filter(o=>recip.has(o.id));
    const derivedPeople=[...new Map(chosen.flatMap(o=>o.people||[]).map(person=>[person.id,person])).values()];
    const times=reminderTimes(r);
    const extra = {
      monthly:["Giorno del mese","f-monthday",r.month_day||1,1,31],
      month_end:["Ultimi giorni del mese","f-lastdays",r.last_days||3,1,7],
      interval:["Ogni N giorni","f-interval",r.interval_days||2,1,365],
    }[r.recurrence];
    return `<div class="scrim" data-act="cancel"></div>
    <section class="sheet" role="dialog" aria-modal="true" aria-label="${r.reminder_id?"Modifica":"Nuovo"} promemoria">
      <div class="handle"></div>
      <div class="sheet-head"><h2>${r.reminder_id?"Modifica":"Nuovo"} promemoria</h2>
        <button class="x" data-act="cancel" aria-label="Chiudi">✕</button></div>
      <div class="sheet-body">
      ${this._error?`<div class="error">${esc(this._error)}</div>`:""}
      <label>Nome</label><input id="f-title" value="${esc(r.title)}" autocomplete="off">
      <label>Orari</label>
      <div class="times">
        ${times.map((time,i)=>`<div class="time-row"><input class="f-time-input" type="time" value="${esc(time)}" aria-label="Orario ${i+1}">
          ${times.length>1?`<button class="ghost time-remove" data-remove-time="${i}" aria-label="Togli orario ${esc(time)}">✕</button>`:""}</div>`).join("")}
        ${times.length<8?`<button class="add-time" data-add-time>＋ Aggiungi orario</button>`:""}
      </div>
      <div class="small">${times.length>1
        ? (r.confirm_skips_rest_of_day
          ? "Confermando un orario, gli altri di oggi non arrivano."
          : "Ogni orario crea un'occorrenza separata, con il suo Fatto/Rimanda.")
        : "Aggiungi un secondo orario per poter saltare gli altri dopo la conferma."}</div>
      <label>Ricorrenza</label>
      <select id="f-recurrence">${RECURRENCES.map(([k,l])=>`<option value="${k}" ${r.recurrence===k?"selected":""}>${l}</option>`).join("")}</select>
      <label>Messaggio notifica</label><input id="f-message" value="${esc(r.message||"")}" placeholder="Testo della notifica">
      <label>Icona</label><div class="icons">${ICONS.map(i=>`<button data-icon="${i}" class="${r.icon===i?"on":""}" aria-label="Icona ${i}">${i}</button>`).join("")}</div>
      ${["weekdays","weekly"].includes(r.recurrence)?`<label>Giorni</label>
        <div class="days">${DAYS.map((d,i)=>`<button class="day ${(r.days||[]).includes(i)?"on":""}" data-day="${i}" aria-pressed="${(r.days||[]).includes(i)}">${d}</button>`).join("")}</div>`:""}
      ${r.recurrence==="once"?`<div class="row"><div><label>Data</label><input id="f-once" type="date" value="${esc(r.once_date||"")}"></div>
        <div><label>Dopo l'evento</label><select id="f-autodel">
          ${[["after_send","Elimina dopo invio"],["after_done","Elimina dopo Fatto"],["none","Conserva in Fatti"]]
            .map(([k,l])=>`<option value="${k}" ${r.auto_delete===k?"selected":""}>${l}</option>`).join("")}
        </select></div></div>`:""}
      ${extra?`<label>${extra[0]}</label><input id="${extra[1]}" type="number" min="${extra[3]}" max="${extra[4]}" value="${extra[2]}">`:""}
      <div class="row"><div><label>Inizio (opzionale)</label><input id="f-start" type="date" value="${esc(r.start_date||"")}"></div>
      <div><label>Fine (opzionale)</label><input id="f-end" type="date" value="${esc(r.end_date||"")}"></div></div>
      <label>Chi può vederlo in Gestione</label>
      <div class="seg">
        <button class="chip ${r.visibility==="private"?"on":""}" data-vis="private">🔒 Privato</button>
        <button class="chip ${r.visibility==="all"?"on":""}" data-vis="all">🌐 Tutti</button>
      </div>
      <div class="small">Privato: in Gestione solo tu. Tutti: ogni utente di casa lo vede in Gestione. In Oggi compare solo ai destinatari.</div>
      <label>Destinatari notifica</label>
      <div class="dropdown">
        <button class="drop-btn" data-recipients-toggle aria-haspopup="listbox" aria-expanded="${this._recipientsOpen}">
          ${chosen.length?chosen.map(o=>`<span class="tag">${esc(o.name)}</span>`).join(""):`<span class="muted">Nessun destinatario</span>`}
          <span class="chev">▾</span>
        </button>
        ${this._recipientsOpen?`<div class="menu-list" role="listbox" aria-multiselectable="true">
          ${options.length?options.map(o=>`<button class="opt ${recip.has(o.id)?"sel":""}" data-recip="${esc(o.id)}" role="option" aria-selected="${recip.has(o.id)}">
            <span><span class="opt-name">${o.kind==="phone"?"📱":o.kind==="group"?"👥":"⚠️"} ${esc(o.name)}</span><span class="sub" style="display:block">${esc(o.service)} · ${(o.people||[]).length?o.people.map(person=>esc(person.name)).join(", "):"nessuna persona associata"}</span></span>
            <span class="check">✓</span></button>`).join(""):`<div class="opt">Nessun destinatario disponibile</div>`}
        </div>`:""}
      </div>
      <div class="small">Vedono in Oggi e possono premere Fatto/Rimanda: <b>${derivedPeople.length?derivedPeople.map(person=>esc(person.name)).join(", "):"nessuno"}</b>. I telefoni seguono la persona; i gruppi si associano in Gestione ⚙️ → Destinatari.</div>
      <div style="margin-top:10px">
      ${[...(times.length>1
         ? [["confirm_skips_rest_of_day","Se confermo un orario, salta gli altri di oggi","Es. 07:00 confermata: quella delle 18:30 non arriva"]]
         : []),
         ["require_confirmation","Richiedi conferma","Pulsante Fatto nella notifica"],
         ["allow_snooze","Consenti rimanda","10 minuti / 1 ora / domani, da notifica e pannello"],
         ["insist_enabled","Insisti se non confermato","Ripeti la notifica finché non confermi"],
         ["enabled","Attivo","Promemoria attivo"]]
        .map(([k,l,d])=>`<div class="switch"><div><b>${l}</b><div class="small">${d}</div></div>
          <button class="toggle ${r[k]?"on":""}" data-toggle="${k}" aria-pressed="${Boolean(r[k])}" aria-label="${l}"></button></div>`).join("")}
      </div>
      <div class="row">
        <div><label for="f-insist-every">Insisti ogni (minuti)</label>
          <input id="f-insist-every" type="number" min="5" max="1440" value="${r.insist_every_minutes||30}" aria-label="Insisti ogni, minuti"></div>
        <div><label for="f-insist-max">Massimo ripetizioni</label>
          <input id="f-insist-max" type="number" min="1" max="10" value="${r.insist_max||3}" aria-label="Massimo ripetizioni"></div>
      </div>
      <div class="phone"><div class="small" style="margin:0 0 8px">ANTEPRIMA NOTIFICA</div><div class="notif">
        <b id="pv-title">${esc(r.icon)} ${esc(r.title||"Promemoria")}</b>
        <div class="small" id="pv-msg">${esc(r.message||r.title||"")}</div>
        <div class="actions" id="pv-actions"></div></div></div>
      </div>
      <div class="sheet-foot">
        ${r.reminder_id&&r.can_delete?`<button class="danger" data-act="delete" data-id="${r.reminder_id}">Elimina</button>
        <button class="ghost" data-act="test" data-id="${r.reminder_id}">Prova</button>`:""}
        <button class="ghost" data-act="cancel">Annulla</button>
        <button class="save" data-act="save">Salva</button>
      </div>
    </section>`;
  }
  _syncDraft(){
    const root=this.shadowRoot, r=this._edit;
    if(!r || !root.querySelector("#f-title")) return;
    const val=(id)=>root.querySelector(id)?.value;
    r.title=val("#f-title")??r.title;
    r.message=val("#f-message")??r.message;
    const times=[...root.querySelectorAll(".f-time-input")].map(el=>el.value).filter(Boolean);
    if(times.length){ r.times=times; r.time=times[0]; }
    r.recurrence=val("#f-recurrence")||r.recurrence;
    if(root.querySelector("#f-once")) r.once_date=val("#f-once")||null;
    if(root.querySelector("#f-autodel")) r.auto_delete=val("#f-autodel")||"none";
    if(root.querySelector("#f-monthday")) r.month_day=Number(val("#f-monthday")||1);
    if(root.querySelector("#f-lastdays")) r.last_days=Number(val("#f-lastdays")||3);
    if(root.querySelector("#f-interval")) r.interval_days=Number(val("#f-interval")||2);
    r.start_date=val("#f-start")||null;
    r.end_date=val("#f-end")||null;
    r.insist_every_minutes=Number(val("#f-insist-every")||30);
    r.insist_max=Number(val("#f-insist-max")||3);
  }
  _bindEditor(){
    const root=this.shadowRoot, r=this._edit;
    const rerender=()=>{ this._syncDraft(); this._render(); };
    root.querySelector("#f-recurrence")?.addEventListener("change",rerender);
    root.querySelectorAll("[data-icon]").forEach(b=>b.addEventListener("click",()=>{r.icon=b.dataset.icon;rerender();}));
    root.querySelectorAll("[data-day]").forEach(b=>b.addEventListener("click",()=>{
      const d=Number(b.dataset.day); r.days=r.days||[];
      r.days=r.days.includes(d)?r.days.filter(x=>x!==d):[...r.days,d].sort(); rerender();
    }));
    root.querySelectorAll("[data-vis]").forEach(b=>b.addEventListener("click",()=>{r.visibility=b.dataset.vis;rerender();}));
    root.querySelectorAll("[data-toggle]").forEach(b=>b.addEventListener("click",()=>{
      const key=b.dataset.toggle; r[key]=!r[key]; rerender();
    }));
    root.querySelector("[data-add-time]")?.addEventListener("click",()=>{
      this._syncDraft();
      const times=reminderTimes(r);
      const last=times[times.length-1]||"09:00";
      const [h,m]=last.split(":").map(Number);
      let candidate=`${String((h+1)%24).padStart(2,"0")}:${String(m).padStart(2,"0")}`;
      while(times.includes(candidate)){
        const [ch,cm]=candidate.split(":").map(Number);
        candidate=`${String((ch+1)%24).padStart(2,"0")}:${String(cm).padStart(2,"0")}`;
      }
      r.times=[...times,candidate].sort(); r.time=r.times[0]; this._render();
    });
    root.querySelectorAll("[data-remove-time]").forEach(b=>b.addEventListener("click",()=>{
      this._syncDraft();
      const times=[...root.querySelectorAll(".f-time-input")].map(el=>el.value);
      times.splice(Number(b.dataset.removeTime),1);
      r.times=times.length?times:["09:00"]; r.time=r.times[0]; this._render();
    }));
    root.querySelector("[data-recipients-toggle]")?.addEventListener("click",()=>{
      this._syncDraft(); this._recipientsOpen=!this._recipientsOpen; this._render();
    });
    root.querySelectorAll("[data-recip]").forEach(b=>b.addEventListener("click",()=>{
      this._syncDraft();
      const id=b.dataset.recip, selected=new Set(r.recipients||[]);
      if(selected.has(id)) selected.delete(id); else selected.add(id);
      r.recipients=[...selected]; this._recipientsOpen=true; this._render();
    }));
    const preview=()=>{
      const title=root.querySelector("#f-title")?.value||"Promemoria";
      root.querySelector("#pv-title").textContent=`${r.icon} ${title}`;
      root.querySelector("#pv-msg").textContent=root.querySelector("#f-message")?.value||title;
      const actions=[];
      if(r.require_confirmation) actions.push("<span>Fatto</span>");
      if(r.allow_snooze) actions.push("<span>Rimanda 10 min</span>","<span>Rimanda 1 ora</span>");
      root.querySelector("#pv-actions").innerHTML=actions.join("");
    };
    ["#f-title","#f-message"].forEach(id=>root.querySelector(id)?.addEventListener("input",preview));
    preview();
    if(this._focusEditor){
      this._focusEditor=false;
      root.querySelector("#f-title")?.focus();
    }
  }
  _collect(){
    this._syncDraft();
    const r=this._edit;
    const times=[...new Set(reminderTimes(r))].sort();
    if(!String(r.title||"").trim()) throw new Error("Dai un nome al promemoria");
    if(!times.length) throw new Error("Scegli almeno un orario");
    return {
      reminder_id:r.reminder_id||undefined,
      title:r.title, message:r.message||"", icon:r.icon,
      time:times[0], times, recurrence:r.recurrence, days:r.days||[],
      once_date:r.once_date||null, auto_delete:r.auto_delete||"none",
      month_day:Number(r.month_day||1), last_days:Number(r.last_days||3),
      interval_days:Number(r.interval_days||2),
      start_date:r.start_date||null, end_date:r.end_date||null,
      recipients:r.recipients||[],
      visibility:r.visibility,
      require_confirmation:Boolean(r.require_confirmation),
      confirm_skips_rest_of_day:Boolean(r.confirm_skips_rest_of_day),
      allow_snooze:Boolean(r.allow_snooze),
      insist_enabled:Boolean(r.insist_enabled),
      enabled:Boolean(r.enabled),
      insist_every_minutes:Number(r.insist_every_minutes||30),
      insist_max:Number(r.insist_max||3),
    };
  }
  async _action(act,id,dataset={}){
    try{
      if(act==="menu"){
        this.dispatchEvent(new CustomEvent("hass-toggle-menu",{bubbles:true,composed:true}));
        return;
      }
      if(act==="tab"){ this._tab=id; this._view="monitor"; this._render(); return; }
      if(act==="manage"){ this._view="manage"; this._render(); return; }
      if(act==="monitor"){ this._view="monitor"; this._render(); return; }
      if(act==="manage-tab"){ this._manageTab=id; this._view="manage"; this._render(); return; }
      if(act==="recipient-visibility"){
        const option=this._recipientOptions().find(o=>o.id===dataset.service);
        await this._hass.callWS({type:"reminder_hub/recipient_visibility",service:dataset.service,visible:!option?.visible_in_creation});
        await this._load(); return;
      }
      if(act==="associate"){
        const option=this._recipientOptions().find(o=>o.id===dataset.service);
        const selected=new Set(option?.user_ids||[]);
        if(selected.has(id)) selected.delete(id); else selected.add(id);
        await this._hass.callWS({type:"reminder_hub/recipient_users",service:dataset.service,user_ids:[...selected]});
        await this._load(); return;
      }
      if(act==="new"){ this._edit=this._blank(); this._error=""; this._recipientsOpen=false; this._focusEditor=true; this._render(); return; }
      if(act==="edit"){
        const reminder=this._reminder(id);
        this._edit={...reminder,times:reminderTimes(reminder),recipients:[...(reminder.recipients||[])]};
        this._error=""; this._recipientsOpen=false; this._focusEditor=true; this._render(); return;
      }
      if(act==="cancel"){ this._edit=null; this._error=""; this._recipientsOpen=false; this._render(); return; }
      if(act==="save"){
        await this._hass.callWS({type:"reminder_hub/save",...this._collect()});
        this._edit=null; this._recipientsOpen=false; await this._load(); return;
      }
      if(act==="delete"){
        if(!confirm("Eliminare questo promemoria?")) return;
        await this._hass.callWS({type:"reminder_hub/delete",reminder_id:id});
        this._edit=null; this._recipientsOpen=false; await this._load(); return;
      }
      if(act==="test"){
        this._syncDraft();
        await this._hass.callWS({type:"reminder_hub/test",reminder_id:id});
        alert("Prova inviata"); return;
      }
      if(act==="done"){
        await this._hass.callWS({type:"reminder_hub/done",occurrence_id:id});
        await this._load(); return;
      }
      if(act==="snooze-open"){
        this._sheet={kind:"snooze",occurrence_id:id,reminder_id:dataset.reminder};
        this._error=""; this._render(); return;
      }
      if(act==="snooze-choice"){
        const occ=(this._data?.occurrences||[]).find(o=>o.occurrence_id===id);
        const label=fmtWhen(snoozeWhen(dataset.choice,occ).toISOString());
        await this._hass.callWS({type:"reminder_hub/snooze",occurrence_id:id,choice:dataset.choice});
        this._sheet=null; this._showToast(id,label);
        await this._load(); return;
      }
      if(act==="unsnooze"){
        await this._hass.callWS({type:"reminder_hub/unsnooze",occurrence_id:id});
        this._toast=null; if(this._toastTimer) clearTimeout(this._toastTimer);
        await this._load(); return;
      }
      if(act==="skip-open"){
        this._sheet={kind:"skip",reminder_id:id}; this._error=""; this._render(); return;
      }
      if(act==="skip-confirm"){
        const target=this._reminder(id)?.skip_target;
        await this._hass.callWS({type:"reminder_hub/skip_next",reminder_id:id,scheduled_at:target?.scheduled_at});
        this._sheet=null; await this._load(); return;
      }
      if(act==="unskip"){
        await this._hass.callWS({type:"reminder_hub/unskip",occurrence_id:id});
        await this._load(); return;
      }
      if(act==="pause-open"){
        const reminder=this._reminder(id);
        const until=new Date(); until.setDate(until.getDate()+7);
        this._sheet={kind:"pause",reminder_id:id,preset:reminder?.is_paused?0:7,
          until:reminder?.is_paused?reminder.paused_until:isoDateOf(until)};
        this._error=""; this._render(); return;
      }
      if(act==="pause-confirm"){
        const until=this.shadowRoot.querySelector("#pause-until")?.value||this._sheet?.until;
        await this._hass.callWS({type:"reminder_hub/pause",reminder_id:id,until});
        this._sheet=null; this._tab="upcoming"; await this._load(); return;
      }
      if(act==="resume"){
        await this._hass.callWS({type:"reminder_hub/resume",reminder_id:id});
        await this._load(); return;
      }
      if(act==="sheet-cancel"){ this._sheet=null; this._error=""; this._render(); return; }
    }catch(e){ this._error=e?.message||String(e); this._render(); }
  }
}
const PANEL_TAG = "reminder-hub-panel-0-1-20";
if (!customElements.get(PANEL_TAG)) customElements.define(PANEL_TAG, ReminderHubPanel);
