// Reminder Hub Panel v0.1.25
// Editor in modale, destinatari a tendina con nomi leggibili, più orari
// nello stesso promemoria con conferma separata per occorrenza.
// Oggi/Prossimi/Fatti solo destinatario; Gestione ⚙️ separata.
// Rimanda 10 min/1 ora/domani, Salta prossima, Pausa per un periodo:
// azioni del destinatario in Oggi/Prossimi, sola lettura in Gestione.
// Telefoni: persona automatica. Gruppi: persone associate qui.
// Manutenzioni: attività ricorrenti con scadenza/intervallo e soglia
// sensore opzionale; Fatto aggiorna la prossima scadenza.
const ICONS = ["🔔","💊","☀️","💧","🐱","🐶","🗑️","🧺","🛒","📅","🏠","🚗","🌱","💡","📞","✉️","🎂","🏋️","📚","🧹"];
const DAYS = ["L","M","M","G","V","S","D"];
const RECURRENCES = [
  ["daily","Ogni giorno"],["weekdays","Giorni scelti"],["weekly","Ogni settimana"],
  ["monthly","Ogni mese"],["month_end","Ultimi giorni del mese"],
  ["interval","Ogni N giorni"],["once","Una tantum"],
];
const MAINT_CATEGORIES = [
  ["batterie","Batterie","🔋"],["filtri","Filtri","🌬️"],["acqua","Acqua e sale","💧"],
  ["elettrodomestici","Elettrodomestici","🧺"],["riscaldamento","Riscaldamento","🔥"],
  ["sicurezza","Sicurezza","🛡️"],["casa","Casa","🏠"],["giardino","Giardino","🌱"],
  ["veicolo","Veicolo","🚗"],["scadenze","Scadenze","📅"],["altro","Altro","🔧"],
];
const MAINT_ICONS = ["🔧","🔋","🌬️","💧","🧂","✨","🧺","🍽️","🔥","❄️","🛡️","🏠","🌱","🚗","📅","💡","🧹","🪟","🚿","⚙️"];
const maintCategoryLabel = (key) => (MAINT_CATEGORIES.find(c=>c[0]===key)||[])[1] || "Altro";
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
    this._data=null; this._edit=null; this._maintEdit=null; this._error="";
    this._sheet=null; this._toast=null; this._toastTimer=null;
    this._recipientsOpen=false; this._maintRecipientsOpen=false;
    this._sensorOpen=false; this._sensorQuery=""; this._focusEditor=false;
    this._onKeydown=(ev)=>{
      if(ev.key!=="Escape") return;
      if(this._sheet){ this._sheet=null; this._error=""; this._render(); return; }
      if(this._maintEdit){
        if(this._maintRecipientsOpen||this._sensorOpen){
          this._syncMaintDraft();
          this._maintRecipientsOpen=false; this._sensorOpen=false; this._render();
        } else { this._maintEdit=null; this._error=""; this._render(); }
        return;
      }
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
    const fallback=this.shadowRoot?.querySelector(".menu-fallback");
    if(fallback) fallback.style.display=
      (!customElements.get("ha-menu-button") && this._isNarrow())?"grid":"none";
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
    for(const id of [...(this._edit?.recipients||[]),...(this._maintEdit?.recipients||[])]){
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
  _maintenance(id){ return (this._data?.maintenance||[]).find(m=>m.maintenance_id===id); }
  _blankMaintenance(){
    return {name:"",category:"altro",icon:"🔧",notes:"",enabled:true,
      interval_days:"",last_done_date:"",next_due_date:"",lead_days:0,
      notify_time:"09:00",sensor_entity_id:"",sensor_operator:"below",
      sensor_threshold:"",recipients:[],visibility:"all"};
  }
  _maintStatusPill(m){
    if(m.status==="disabled") return `<span class="state later">Disattivata</span>`;
    if(m.status==="paused") return `<span class="state paused-s">⏸ In pausa${m.paused_by_name?` · da ${esc(m.paused_by_name)}`:""}</span>`;
    if(m.snoozed) return `<span class="state later">⏰ Rimandata fino a ${fmtDay(m.snooze_until)}</span>`;
    if(m.status==="due") return `<span class="state m-due">⚠️ Scaduta${m.reason==="sensor"?" · soglia":""}</span>`;
    if(m.status==="check") return `<span class="state m-check">❓ Da controllare</span>`;
    if(m.status==="upcoming") return `<span class="state due">In arrivo · ${m.days_left} ${m.days_left===1?"giorno":"giorni"}</span>`;
    if(m.completed) return `<span class="state done">✓ Completata</span>`;
    return `<span class="state done">✓ Ok</span>`;
  }
  _maintSensorLine(m){
    if(!m.sensor_entity_id) return "";
    const name=m.sensor_name||m.sensor_entity_id;
    const unit=m.sensor_unit||"";
    const value=m.sensor_value===null||m.sensor_value===undefined
      ? "non leggibile" : `${m.sensor_value}${unit}`;
    const dir=m.sensor_operator==="above"?"sopra":"sotto";
    return `<br>📟 ${esc(name)}: <b>${esc(value)}</b> · allarme ${dir} ${esc(m.sensor_threshold)}${esc(unit)}${m.sensor_warning?" · ⚠️ sensore da controllare":""}`;
  }
  _maintHistoryHtml(m){
    const labels={created:"Creata",updated:"Modificata",done:"✓ Fatto",
      snoozed:"⏰ Rimandata",paused:"⏸ In pausa",resumed:"▶ Ripresa",
      notified:"🔔 Notifica inviata"};
    const rows=(m.history||[]).slice(0,8).map(h=>{
      const extra=h.event==="done"&&h.next_due_date?` · prossima ${fmtDay(h.next_due_date)}`
        : h.event==="snoozed"&&h.snooze_until?` fino a ${fmtDay(h.snooze_until)}`:"";
      return `<div class="small">${labels[h.event]||esc(h.event)} · ${fmtWhen(h.at)}${h.by_name?` · da ${esc(h.by_name)}`:""}${extra}</div>`;
    }).join("");
    return rows?`<details class="maint-history"><summary>Storico</summary>${rows}</details>`:"";
  }
  _maintenanceListHtml(){
    const items=this._data?.maintenance||[];
    if(!items.length) return `<p class="muted">Nessuna manutenzione. Aggiungine una per batterie, filtri, sale, brillantante o altre scadenze di casa.</p>`;
    return items.map(m=>{
      const vis=m.visibility==="private"?"🔒 Privato":"🌐 Tutti";
      const names=this._recipientNames(m);
      const warn=!(m.recipients||[]).length
        ? "⚠️ nessun destinatario: nessuna notifica e Fatto non disponibile"
        : !(m.recipient_people||[]).length
          ? "⚠️ nessuna persona associata ai destinatari" : "";
      const schedule=[
        m.interval_days?`ogni ${m.interval_days} giorni`:null,
        m.next_due_date?`scadenza ${fmtDay(m.next_due_date)}`:null,
        m.last_done_date?`ultima ${fmtDay(m.last_done_date)}${m.last_done_by_name?` da ${esc(m.last_done_by_name)}`:""}`:null,
        m.lead_days?`preavviso ${m.lead_days} ${m.lead_days===1?"giorno":"giorni"}`:null,
      ].filter(Boolean).join(" · ");
      const recipientsLine=names.length
        ? `${names.map(esc).join(", ")}${(m.recipient_people||[]).length?` — ${this._peopleInline(m.recipient_people)}`:""}`
        : "nessuno";
      const actButtons=m.can_act&&m.enabled?`
        ${m.status!=="paused"?`<button class="done-btn sm" data-act="maint-done" data-id="${m.maintenance_id}">✓ Fatto</button>
        <button class="ghost sm" data-act="maint-snooze-open" data-id="${m.maintenance_id}">Rimanda ▾</button>
        <button class="ghost sm" data-act="maint-pause" data-id="${m.maintenance_id}">⏸ Pausa</button>`
        :`<button class="done-btn sm" data-act="maint-resume" data-id="${m.maintenance_id}">▶ Riprendi</button>`}`:"";
      const editButtons=(m.can_edit||m.can_delete)?`
        ${m.can_edit?`<button class="ghost sm" data-act="maint-edit" data-id="${m.maintenance_id}">Modifica</button>`:""}
        ${m.can_delete?`<button class="danger sm" data-act="maint-delete" data-id="${m.maintenance_id}">Elimina</button>`:""}`:"";
      return `<div class="item${m.status==="paused"?" paused":""}"><div class="rem-head"><div class="icon">${esc(m.icon)}</div><div class="grow">
        <div class="title" title="${esc(m.name)}">${esc(m.name)}</div>
        <div class="small meta">${esc(maintCategoryLabel(m.category))} · ${vis}${schedule?`<br>${schedule}`:""}${this._maintSensorLine(m)}
        <br>Destinatari: ${recipientsLine}${warn?` · ${warn}`:""}
        ${m.notes?`<br>📝 ${esc(m.notes)}`:""}</div></div>
        ${this._maintStatusPill(m)}</div>
        ${(actButtons||editButtons)?`<div class="acts">${actButtons}${editButtons}</div>`:""}
        ${this._maintHistoryHtml(m)}
      </div>`;
    }).join("");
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
  _peopleInline(people,current=true){
    if(!(people||[]).length) return `<span class="who-none">Nessuna persona</span>`;
    const palette=[["#2F5F73","#4B3F6E"],["#3A3D40","#2F5F73"],
      ["#4B3F6E","#3A3D40"],["#2F4F74","#2F5F73"],["#232527","#4B3F6E"]];
    return people.map(person=>{
      const name=String(person.name||"?");
      const seed=[...String(person.id||name)].reduce((a,c)=>a+c.charCodeAt(0),0);
      const [a,b]=palette[seed%palette.length];
      const me=current&&person.id===this._data?.current_user_id;
      return `<span class="who${me?" me":""}"><span class="dot" style="background:linear-gradient(135deg,${a},${b})">${esc(name.trim().charAt(0).toUpperCase()||"?")}</span>${esc(name)}${me?" · tu":""}</span>`;
    }).join(" · ");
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
    return `<div class="item"><div class="rem-head"><div class="icon">${icon}</div><div class="grow">
      <div class="title" title="${esc(option.name)}">${esc(option.name)}</div>
      <div class="small meta">${esc(option.service)}${option.available===false?" · servizio non disponibile ora":""}<br>${note}</div></div>
      ${doorbell?'<span class="state later">Avanzato</span>':option.people?.length?'<span class="state done">✓</span>':'<span class="state due">Da associare</span>'}</div>
      ${option.kind==="phone"&&!doorbell?`<div class="small meta">${this._peopleInline(option.people)}</div>`:""}
      ${controls}
      ${visibilityControl}
    </div>`;
  }
  _render(){
    const data=this._data, open=this._openOccurrences();
    const reminders=data?.reminders||[];
    const personal=reminders.filter(r=>r.is_recipient);
    const managed=reminders.filter(r=>r.can_manage);
    const today=new Date().toDateString();
    const doneToday=(data?.occurrences||[]).filter(o=>o.status==="done"&&o.resolved_at&&new Date(o.resolved_at).toDateString()===today);
    let listHtml="";
    if(this._view!=="manage" && this._tab==="maintenance"){
      listHtml=this._maintenanceListHtml();
    } else if(this._view==="manage" && this._manageTab==="targets"){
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
        const statusPills=[
          r.is_paused?`<span class="state paused-s">⏸ In pausa fino a ${fmtDay(r.paused_until)}${r.paused_by_name?` · da ${esc(r.paused_by_name)}`:""}</span>`:"",
          r.is_paused?`<span class="state later">Riprende ${r.resume_at?fmtWhen(r.resume_at):"—"}</span>`:"",
          !r.is_paused&&r.skipped_next?`<span class="state skipped-s">⏭ Saltata · ${fmtWhen(r.skipped_next.scheduled_at)}${r.skipped_next.by_name?` · da ${esc(r.skipped_next.by_name)}`:""}</span>`:"",
        ].filter(Boolean).join("");
        const manageState=r.is_paused
          ? `<span class="state paused-s">⏸ Pausa</span>`
          : `<span class="state later">${r.enabled?fmtWhen(r.next_at):"Disattivo"}</span>`;
        const recipientsLine=names.length
          ? `${names.map(esc).join(", ")}${(r.recipient_people||[]).length?` — ${this._peopleInline(r.recipient_people)}`:""}`
          : "nessuno";
        return `<div class="item${r.is_paused?" paused":""}"><div class="rem-head"><div class="icon">${esc(r.icon)}</div><div class="grow">
          <div class="title" title="${esc(r.title)}">${esc(r.title)}</div>
          <div class="small meta">${recurrenceLabel(r)} · ${reminderTimes(r).map(esc).join(" · ")} · ${vis}<br>
          Destinatari: ${recipientsLine}${warn?` · ${warn}`:""}</div></div>
          ${manageState}</div>
          ${statusPills?`<div class="status">${statusPills}</div>`:""}
          ${(r.can_edit||r.can_delete)?`<div class="acts">
            ${r.can_edit?`<button class="ghost sm" data-act="edit" data-id="${r.reminder_id}">Modifica</button>`:""}
            ${r.can_delete?`<button class="danger sm" data-act="delete" data-id="${r.reminder_id}">Elimina</button>`:""}
          </div>`:""}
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
        return `<div class="hist"><div class="icon">${icon}</div><div class="grow"><div class="title" title="${esc(h.title)}">${esc(h.title)}</div><div class="small meta">${text}</div></div></div>`;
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
          return `<div class="item paused"><div class="rem-head"><div class="icon">${esc(r.icon)}</div><div class="grow">
            <div class="title" title="${esc(r.title)}">${esc(r.title)}</div>
            <div class="small meta">${recurrenceLabel(r)} · ${reminderTimes(r).map(esc).join(" · ")}<br>${this._peopleInline(r.recipient_people)}</div></div>
            <span class="state paused-s">⏸ Pausa</span></div>
            <div class="status"><span class="state paused-s">⏸ In pausa fino a ${fmtDay(r.paused_until)}${r.paused_by_name?` · da ${esc(r.paused_by_name)}`:""}</span><span class="state later">Riprende ${r.resume_at?fmtWhen(r.resume_at):"—"}</span></div>
            ${r.can_confirm?`<div class="acts"><button class="done-btn sm" data-act="resume" data-id="${r.reminder_id}">▶ Riprendi ora</button><button class="ghost sm" data-act="pause-open" data-id="${r.reminder_id}">Cambia periodo</button></div>`:""}
          </div>`;
        }
        const state = occs.length ? `<span class="state due">${occs.length} da fare</span>`
          : dones.length && this._tab==="today" ? `<span class="state done">✓ Fatto</span>`
          : `<span class="state later">${r.enabled?fmtWhen(r.next_at):"Disattivo"}</span>`;
        const occPills = occs.map(occ=>`<span class="state due">${occ.status==="snoozed"?`Rimandato · ${fmtWhen(occ.snooze_until)}`:`Da fare · ${fmtWhen(occ.scheduled_at)}`}</span>`).join("");
        const donePills = this._tab==="today" ? dones.map(done=>`<span class="state done">✓ Fatto · ${fmtWhen(done.scheduled_at)}</span>`).join("") : "";
        const nextPills = !occs.length ? `
          ${r.skipped_next?`<span class="state skipped-s">⏭ Saltata · ${fmtWhen(r.skipped_next.scheduled_at)}${r.skipped_next.by_name?` · da ${esc(r.skipped_next.by_name)}`:""}</span>`:""}
          <span class="state later">Prossima · ${fmtWhen(r.next_at)}</span>` : "";
        const occButtons = r.can_confirm ? occs.map(occ=>{
          const suffix=occs.length>1?` ${fmtWhen(occ.scheduled_at)}`:"";
          const snoozeLabel=occs.length>1?`Rimanda${suffix} ▾`:"Rimanda ▾";
          return `<button class="done-btn sm" data-act="done" data-id="${occ.occurrence_id}">✓ Fatto${suffix}</button>${r.allow_snooze?`<button class="ghost sm" data-act="snooze-open" data-id="${occ.occurrence_id}" data-reminder="${r.reminder_id}">${snoozeLabel}</button>`:""}`;
        }).join("") : "";
        // Salta prossima: nascosto una tantum; con salto futuro
        // diventa Annulla salto. Pausa sempre al destinatario.
        const skipBtn = r.skipped_next?.occurrence_id
          ? `<button class="ghost sm" data-act="unskip" data-id="${r.skipped_next.occurrence_id}">↩ Annulla salto</button>`
          : (r.recurrence!=="once" && r.skip_target)
            ? `<button class="ghost sm" data-act="skip-open" data-id="${r.reminder_id}">⏭ Salta prossima</button>` : "";
        const actButtons = r.can_confirm
          ? `${occButtons}${skipBtn}<button class="ghost sm" data-act="pause-open" data-id="${r.reminder_id}">⏸ Pausa…</button>` : "";
        return `<div class="item"><div class="rem-head"><div class="icon">${esc(r.icon)}</div><div class="grow">
          <div class="title" title="${esc(r.title)}">${esc(r.title)}</div>
          <div class="small meta">${recurrenceLabel(r)} · ${reminderTimes(r).map(esc).join(" · ")}<br>${this._peopleInline(r.recipient_people)}</div></div>
          ${state}</div>
          <div class="status">${donePills}${occPills}${nextPills}</div>
          ${actButtons?`<div class="acts">${actButtons}</div>`:""}
        </div>`;
      }).join("") : `<p class="muted">Nessun promemoria per te qui.</p>`;
    }
    if(!data) listHtml=this._error?"":`<p class="muted">Caricamento promemoria…</p>`;
    this.shadowRoot.innerHTML=`<style>
      :host{display:block;background:#101112;color:#F5F5F5;font-family:Inter,system-ui,sans-serif;min-height:100%}
      *{box-sizing:border-box}
      .wrap{max-width:980px;margin:auto;padding:18px 16px 22px}
      .top{display:flex;align-items:center;gap:10px}
      ha-menu-button{flex:none}
      .menu-fallback{width:40px;height:40px;padding:0;display:none;place-items:center;background:transparent;color:#fff;font-size:22px;flex:none}
      .logo{width:44px;height:44px;border-radius:13px;background:#f4f6f8;display:grid;place-items:center;flex:none;box-shadow:0 6px 18px rgba(0,0,0,.35)}.logo svg{width:34px;height:34px;display:block}
      .top h1{margin:0;font-size:21px;flex:1;min-width:0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
      .newrow{display:flex;margin-top:14px}
      .muted,.small{color:#A8ADB3}.small{font-size:13px;margin-top:3px;line-height:1.45}
      button{border:0;border-radius:14px;padding:10px 16px;background:linear-gradient(120deg,#1F4E5F,#2F4F74 55%,#4B3F6E);color:#fff;font-weight:800;cursor:pointer;font:inherit}
      button.ghost{background:#232527;color:#F5F5F5;border:1px solid rgba(255,255,255,.09)}
      button.danger{background:transparent;color:#F87171;border:1px solid rgba(248,113,113,.35)}
      .card{background:#1B1C1E;border:1px solid rgba(255,255,255,.09);border-radius:18px;padding:13px;margin-top:14px;box-shadow:0 10px 28px rgba(0,0,0,.32)}
      .tabs{display:flex;gap:7px;flex-wrap:wrap;margin:0 0 8px}.chip{padding:8px 12px;border-radius:999px;background:#232527;color:#A8ADB3;border:1px solid rgba(255,255,255,.09);font-weight:700;cursor:pointer}
      .chip.on{background:#F5F5F5;color:#111;border-color:#F5F5F5}
      .item{display:block;padding:11px 12px;border:1px solid rgba(255,255,255,.09);border-radius:18px;margin:9px 0 0;background:#1B1C1E;box-shadow:0 8px 22px rgba(0,0,0,.26)}
      .rem-head{display:flex;gap:10px;align-items:center}
      .icon{width:38px;height:38px;border-radius:11px;display:grid;place-items:center;font-size:19px;background:#232527;flex:none}
      .grow{flex:1;min-width:0}.title{font-weight:850;font-size:15.5px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
      .meta{font-size:12.5px;margin-top:1px;line-height:1.45}
      .who{color:#A8ADB3;font-weight:700;white-space:nowrap}.who.me{color:#F5F5F5}
      .who-none{color:#A8ADB3}
      .dot{display:inline-grid;place-items:center;width:16px;height:16px;border-radius:50%;font-size:9.5px;font-weight:900;color:#fff;vertical-align:-3px;margin-right:3px}
      .who.me .dot{box-shadow:0 0 0 2px rgba(245,245,245,.55)}
      .status{display:flex;gap:6px;flex-wrap:wrap;margin-top:8px}
      .hist{display:flex;gap:10px;align-items:center;background:#232527;border:1px solid rgba(255,255,255,.09);border-radius:14px;padding:9px 11px;margin-top:8px}
      .hist .icon{width:32px;height:32px;font-size:16px;border-radius:9px}
      .state{font-size:11.5px;font-weight:850;padding:4px 9px;border-radius:999px;white-space:nowrap}.due{background:rgba(251,191,36,.14);color:#FBBF24}
      .done{background:rgba(52,211,153,.14);color:#34D399}.later{background:#232527;color:#A8ADB3}
      .paused-s{background:#232527;color:#A8ADB3}
      .skipped-s{background:#232527;color:#A8ADB3;text-decoration:line-through}
      .m-due{background:rgba(248,113,113,.14);color:#F87171}
      .m-check{background:rgba(167,139,250,.16);color:#C4B5FD}
      .maint-history{margin-top:9px}.maint-history summary{cursor:pointer;color:#A8ADB3;font-size:13px;font-weight:750}
      .cat-grid{display:flex;gap:7px;flex-wrap:wrap}
      .sensor-search{margin-bottom:8px}
      .item.paused{opacity:.85;border-style:dashed}
      .acts{display:flex;gap:7px;flex-wrap:wrap;margin-top:9px}
      .acts button{padding:7px 13px;font-size:13.5px;flex:none}
      .acts .done-btn{background:rgba(52,211,153,.14);color:#34D399;border:1px solid rgba(52,211,153,.35);box-shadow:none}
      button.sm{padding:7px 13px;font-size:13.5px}
      .sheet-opt{display:flex;align-items:center;gap:12px;width:100%;text-align:left;background:#232527;border:1px solid rgba(255,255,255,.09);color:#F5F5F5;border-radius:14px;padding:15px 16px;margin-top:10px;font-weight:800}
      .sheet-opt .when{margin-left:auto;color:#A8ADB3;font-weight:850;white-space:nowrap}
      .sheet-opt small{display:block;color:#A8ADB3;font-weight:600;margin-top:2px}
      .presets{display:flex;gap:8px;flex-wrap:wrap;margin-top:12px}
      .presets button{background:#232527;color:#A8ADB3;border:1px solid rgba(255,255,255,.09);border-radius:999px}
      .presets button.on{background:#F5F5F5;color:#111;border-color:#F5F5F5}
      .computed{background:#232527;border:1px solid rgba(255,255,255,.09);border-radius:18px;padding:13px 14px;margin-top:14px;font-size:14px}
      .computed b{color:#F5F5F5}
      .toast{background:rgba(52,211,153,.14);border:1px solid rgba(52,211,153,.35);color:#F5F5F5;border-radius:14px;padding:12px 14px;margin-top:12px;font-size:14px;display:flex;gap:10px;align-items:center;flex-wrap:wrap}
      .toast b{color:#34D399}.toast button{margin-left:auto;background:transparent;color:#34D399;padding:4px 8px}
      .occ-row{display:flex;align-items:center;gap:6px;flex-wrap:wrap;margin-top:8px}
      .occ-actions{display:inline-flex;gap:7px;flex-wrap:wrap}.occ-actions button{padding:7px 12px}
      .gear{width:42px;height:42px;padding:0;display:grid;place-items:center;background:#232527;color:#A8ADB3;border:1px solid rgba(255,255,255,.09);font-size:19px;flex:none}
      .people-picker{display:flex;gap:8px;flex-wrap:wrap;margin-top:11px}
      .members-box{margin-top:13px;padding:13px;border:1px solid rgba(255,255,255,.09);border-radius:18px;background:#232527}
      .members-title{font-weight:900}
      .member-chip{min-height:44px;padding:10px 15px;border:1px solid rgba(255,255,255,.09)}
      .advanced{margin-top:16px;border:1px solid rgba(255,255,255,.09);border-radius:18px;padding:12px;background:#232527}
      .advanced summary{cursor:pointer;font-weight:850;color:#F5F5F5}
      .manage-head{display:flex;align-items:center;gap:10px;flex-wrap:wrap}.manage-head h2{margin:0;flex:1;font-size:18px}
      .manage-head .ghost{padding:7px 13px;font-size:13.5px}
      .card .tabs{margin-top:10px}.card>.tabs:first-child{margin-top:0}
      .error{background:rgba(248,113,113,.14);border:1px solid rgba(248,113,113,.35);padding:12px;border-radius:14px;margin-top:14px}
      label{display:block;font-size:12px;letter-spacing:.07em;text-transform:uppercase;color:#7D838A;font-weight:850;margin:16px 0 7px}
      input:focus,select:focus,textarea:focus{outline:none;border-color:#4A7D8F}
      input,select,textarea{width:100%;background:#141516;border:1px solid rgba(255,255,255,.09);color:#F5F5F5;border-radius:12px;padding:12px;font:inherit;font-size:16px}
      .row{display:grid;grid-template-columns:1fr 1fr;gap:12px}@media(max-width:720px){.row{grid-template-columns:1fr}.wrap{padding:14px}}
      .days,.icons{display:flex;gap:7px;flex-wrap:wrap}.day{width:40px;height:40px;border-radius:50%;display:grid;place-items:center;background:#232527;font-weight:800;cursor:pointer;border:0;color:#fff;padding:0}
      .day.on{background:#F5F5F5;color:#111}.icons button{background:#232527;border:1px solid rgba(255,255,255,.09);font-size:20px;padding:9px 11px}.icons button.on{outline:2px solid #F5F5F5}
      .seg{display:flex;gap:8px}.seg button{flex:1}
      .times{display:grid;gap:8px}.time-row{display:flex;gap:8px;align-items:center}
      .time-row input{flex:1}.time-remove{width:44px;height:44px;padding:0;flex:none}
      .add-time{justify-self:start;background:#232527;color:#F5F5F5;border:1px solid rgba(255,255,255,.09)}
      .dropdown{position:relative}
      .drop-btn{width:100%;display:flex;align-items:center;gap:8px;text-align:left;background:#141516;border:1px solid rgba(255,255,255,.09);color:#F5F5F5;border-radius:12px;padding:10px 12px;font-size:15px;flex-wrap:wrap}
      .drop-btn .chev{margin-left:auto;color:#A8ADB3}
      .tag{background:#232527;border-radius:999px;padding:5px 10px;font-weight:750;font-size:13px;white-space:nowrap}
      .menu-list{margin-top:8px;background:#141516;border:1px solid rgba(255,255,255,.09);border-radius:14px;overflow:hidden;max-height:320px;overflow-y:auto}
      .opt{display:flex;align-items:center;gap:11px;width:100%;padding:13px 14px;cursor:pointer;border:0;border-top:1px solid rgba(255,255,255,.09);background:transparent;color:#fff;text-align:left;border-radius:0}
      .opt:first-child{border-top:0}.opt .check{margin-left:auto;color:#F5F5F5;font-weight:900;visibility:hidden}
      .opt.sel{background:#232527}.opt.sel .check{visibility:visible}
      .opt-name{font-weight:800}.opt .sub{color:#A8ADB3;font-size:12px;margin-top:2px}
      .switch{display:flex;justify-content:space-between;gap:12px;align-items:center;padding:13px 0;border-top:1px solid rgba(255,255,255,.09)}
      .toggle{width:52px;height:30px;border-radius:99px;background:#3A3D40;position:relative;flex:none;cursor:pointer;border:0;padding:0}
      .toggle::after{content:"";position:absolute;top:3px;left:3px;width:24px;height:24px;border-radius:50%;background:#A8ADB3;transition:.15s}
      .toggle.on{background:#2F5F73}.toggle.on::after{left:25px;background:#fff}
      .phone{background:#101112;border:1px solid rgba(255,255,255,.09);border-radius:20px;padding:13px;margin-top:16px}
      .notif{background:#1B1C1E;border:1px solid rgba(255,255,255,.09);border-radius:18px;padding:14px}.actions{display:flex;gap:16px;color:#F5F5F5;font-weight:850;margin-top:10px;font-size:14px}
      .scrim{position:fixed;inset:0;background:rgba(0,0,0,.58);backdrop-filter:blur(2px);z-index:20}
      .sheet{position:fixed;z-index:21;left:50%;transform:translateX(-50%);bottom:0;top:44px;width:min(820px,100%);background:#1B1C1E;border:1px solid rgba(255,255,255,.09);border-bottom:0;border-radius:26px 26px 0 0;display:flex;flex-direction:column;box-shadow:0 -18px 50px rgba(0,0,0,.5)}
      @media(min-width:721px){.sheet{top:24px;border-radius:26px;border-bottom:1px solid rgba(255,255,255,.09);bottom:24px}}
      .handle{width:44px;height:5px;border-radius:99px;background:#3A3D40;margin:10px auto 4px;flex:none}
      .sheet-head{display:flex;align-items:center;gap:12px;padding:8px 18px 12px;border-bottom:1px solid rgba(255,255,255,.09);flex:none}
      .sheet-head h2{margin:0;font-size:22px;flex:1}
      .x{width:40px;height:40px;border-radius:50%;border:1px solid rgba(255,255,255,.09);background:#232527;color:#fff;font-size:18px;padding:0;flex:none}
      .sheet-body{overflow-y:auto;padding:6px 18px 18px}
      .sheet-foot{flex:none;display:flex;gap:10px;padding:13px 18px calc(13px + env(safe-area-inset-bottom));border-top:1px solid rgba(255,255,255,.09);background:#1B1C1E;flex-wrap:wrap}
      .sheet-foot .save{flex:1;min-width:140px}
    </style><main class="wrap">
      <header class="top">
        <ha-menu-button></ha-menu-button>
        <button class="menu-fallback" data-act="menu" aria-label="Apri menu">☰</button>
        <div class="logo"><svg viewBox="0 0 100 100" aria-hidden="true"><defs><linearGradient id="rh-grad" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#0091c9"/><stop offset="1" stop-color="#673ab7"/></linearGradient></defs><path d="M50 27 V19" fill="none" stroke="url(#rh-grad)" stroke-width="9.5" stroke-linecap="round"/><path d="M31 74 V51 C31 34 39 27 50 27 C61 27 69 34 69 51 V74" fill="none" stroke="url(#rh-grad)" stroke-width="9.5" stroke-linecap="round" stroke-linejoin="round"/><path d="M23 74 H77" fill="none" stroke="#f5b301" stroke-width="9" stroke-linecap="round"/><path d="M42 83 Q50 90 58 83" fill="none" stroke="url(#rh-grad)" stroke-width="7.5" opacity=".55" stroke-linecap="round"/></svg></div>
        <h1>Reminder Hub</h1>
        <button class="gear" data-act="manage" aria-label="Apri Gestione" title="Gestione">⚙</button>
      </header>
      <div class="newrow">${this._view!=="manage"&&this._tab==="maintenance"
        ?`<button data-act="maint-new">+ Nuova manutenzione</button>`
        :`<button data-act="new">+ Nuovo promemoria</button>`}</div>
      ${this._error&&!this._edit&&!this._maintEdit&&!this._sheet?`<div class="error">${esc(this._error)}</div>`:""}
      ${this._toast?`<div class="toast" role="status"><span>⏰ Rimandato a <b>${esc(this._toast.label)}</b></span><button data-act="unsnooze" data-id="${this._toast.occurrence_id}">Annulla</button></div>`:""}
      ${this._view==="manage"?`<section class="card" aria-label="Gestione Reminder Hub">
        <div class="manage-head"><button class="ghost" data-act="monitor" aria-label="Torna ai promemoria">←</button>
          <h2>⚙️ Gestione</h2></div>
        <div class="small">Separata dai promemoria destinati a te.</div>
        <div class="tabs">${[["reminders","Promemoria"],["targets","Destinatari"]].map(([k,l])=>`<button class="chip ${this._manageTab===k?"on":""}" data-act="manage-tab" data-id="${k}">${l}</button>`).join("")}</div>
        ${listHtml}
      </section>`:`<section class="card">
        <div class="tabs">${[["today","Oggi"],["upcoming","Prossimi"],["done","Fatti"],["maintenance","🔧 Manutenzioni"]].map(([k,l])=>`<button class="chip ${this._tab===k?"on":""}" data-act="tab" data-id="${k}">${l}</button>`).join("")}</div>
        <div class="small">${this._tab==="maintenance"
          ?"Scadenze di casa: notifica solo quando è dovuta o il sensore supera la soglia. Fatto aggiorna la prossima scadenza."
          :"Solo promemoria destinati a te, anche se creati da altri."}</div>
        ${listHtml}
      </section>`}
      ${this._edit?this._editorHtml():""}
      ${this._maintEdit?this._maintEditorHtml():""}
      ${this._sheet?this._sheetHtml():""}
    </main>`;
    this.shadowRoot.querySelectorAll("[data-act]").forEach(el=>el.addEventListener("click",()=>this._action(el.dataset.act,el.dataset.id,el.dataset)));
    this._syncMenu();
    if(this._edit) this._bindEditor();
    if(this._maintEdit) this._bindMaintEditor();
    if(this._sheet) this._bindSheet();
  }
  _sheetHtml(){
    const sheet=this._sheet;
    if(sheet.kind==="maint-snooze"){
      const m=this._maintenance(sheet.maintenance_id);
      if(!m) return "";
      const options=[["1d","1 giorno",1],["7d","1 settimana",7],["30d","1 mese",30]];
      const body=`<div class="small">${esc(m.icon)} ${esc(m.name)} · ${m.next_due_date?`scadenza ${fmtDay(m.next_due_date)}`:"soglia sensore"}</div>`
        + options.map(([choice,label,days])=>{
            const when=new Date(); when.setDate(when.getDate()+days);
            return `<button class="sheet-opt" data-maint-snooze-choice="${choice}"><span>${label}</span><span class="when">${fmtDay(isoDateOf(when))}</span></button>`;
          }).join("")
        + `<div class="computed">Nessun allarme fino alla data scelta; la scadenza non cambia. Alla fine del rimando, se è ancora dovuta, arriva una nuova notifica.</div>`;
      return `<div class="scrim" data-act="sheet-cancel"></div>
      <section class="sheet" role="dialog" aria-modal="true" aria-label="Rimanda manutenzione">
        <div class="handle"></div>
        <div class="sheet-head"><h2>Rimanda ${esc(m.icon)} ${esc(m.name)}</h2>
          <button class="x" data-act="sheet-cancel" aria-label="Chiudi">✕</button></div>
        <div class="sheet-body">
        ${this._error?`<div class="error">${esc(this._error)}</div>`:""}
        ${body}
        </div>
        <div class="sheet-foot"><button class="ghost save" data-act="sheet-cancel">Annulla</button></div>
      </section>`;
    }
    const r=this._reminder(sheet.reminder_id);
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
    root.querySelectorAll("[data-maint-snooze-choice]").forEach(btn=>btn.addEventListener("click",()=>this._action("maint-snooze-choice",sheet.maintenance_id,{choice:btn.dataset.maintSnoozeChoice})));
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
    this._toastTimer=setTimeout(()=>{ this._toast=null; if(!this._edit&&!this._sheet) this._render(); },8000);
  }
  _sensorOptions(){
    const states=this._hass?.states||{};
    const query=this._sensorQuery.trim().toLowerCase();
    return Object.values(states)
      .filter(s=>/^(sensor|input_number|number)\./.test(s.entity_id))
      .map(s=>({id:s.entity_id,
        name:s.attributes?.friendly_name||s.entity_id,
        value:s.state,unit:s.attributes?.unit_of_measurement||""}))
      .filter(s=>!query||s.name.toLowerCase().includes(query)||s.id.includes(query))
      .sort((a,b)=>a.name.localeCompare(b.name,"it"))
      .slice(0,30);
  }
  _maintEditorHtml(){
    const m=this._maintEdit, allOptions=this._recipientOptions();
    const recip=new Set(m.recipients||[]);
    const options=allOptions.filter(o=>o.visible_in_creation||recip.has(o.id));
    const chosen=allOptions.filter(o=>recip.has(o.id));
    const derivedPeople=[...new Map(chosen.flatMap(o=>o.people||[]).map(person=>[person.id,person])).values()];
    const sensorOn=Boolean(m.sensor_entity_id)||this._sensorOpen;
    const sensorState=m.sensor_entity_id?this._hass?.states?.[m.sensor_entity_id]:null;
    const sensorName=sensorState?.attributes?.friendly_name||m.sensor_entity_id;
    return `<div class="scrim" data-act="maint-cancel"></div>
    <section class="sheet" role="dialog" aria-modal="true" aria-label="${m.maintenance_id?"Modifica":"Nuova"} manutenzione">
      <div class="handle"></div>
      <div class="sheet-head"><h2>${m.maintenance_id?"Modifica":"Nuova"} manutenzione</h2>
        <button class="x" data-act="maint-cancel" aria-label="Chiudi">✕</button></div>
      <div class="sheet-body">
      ${this._error?`<div class="error">${esc(this._error)}</div>`:""}
      <label>Nome</label><input id="m-name" value="${esc(m.name)}" autocomplete="off" placeholder="Es. Sale addolcitore">
      <label>Categoria</label>
      <div class="cat-grid">${MAINT_CATEGORIES.map(([k,l,i])=>`<button class="chip ${m.category===k?"on":""}" data-mcat="${k}" aria-pressed="${m.category===k}">${i} ${l}</button>`).join("")}</div>
      <label>Icona</label><div class="icons">${MAINT_ICONS.map(i=>`<button data-micon="${i}" class="${m.icon===i?"on":""}" aria-label="Icona ${i}">${i}</button>`).join("")}</div>
      <div class="row">
        <div><label>Intervallo (giorni)</label><input id="m-interval" type="number" min="1" max="3650" value="${esc(m.interval_days??"")}" placeholder="Es. 90"></div>
        <div><label>Preavviso (giorni)</label><input id="m-lead" type="number" min="0" max="365" value="${esc(m.lead_days??0)}"></div>
      </div>
      <div class="row">
        <div><label>Ultima esecuzione</label><input id="m-last" type="date" value="${esc(m.last_done_date||"")}"></div>
        <div><label>Prossima scadenza</label><input id="m-due" type="date" value="${esc(m.next_due_date||"")}"></div>
      </div>
      <div class="small">Con intervallo e ultima esecuzione la prossima scadenza si calcola da sola; puoi comunque correggerla a mano. In alternativa indica solo una data di scadenza, oppure solo il sensore con soglia.</div>
      <label>Orario notifica</label><input id="m-time" type="time" value="${esc(m.notify_time||"09:00")}">
      <div class="switch"><div><b>Sensore con soglia</b><div class="small">Allarme quando il valore supera la soglia (es. batteria o livello bassi).</div></div>
        <button class="toggle ${sensorOn?"on":""}" data-msensor-toggle aria-pressed="${sensorOn}" aria-label="Sensore con soglia"></button></div>
      ${sensorOn?`
      <label>Sensore</label>
      <div class="dropdown">
        <button class="drop-btn" data-msensor-open aria-haspopup="listbox" aria-expanded="${this._sensorOpen}">
          ${m.sensor_entity_id?`<span class="tag">📟 ${esc(sensorName)}</span><span class="small">${esc(m.sensor_entity_id)}${sensorState?` · ${esc(sensorState.state)}${esc(sensorState.attributes?.unit_of_measurement||"")}`:" · non trovato"}</span>`:`<span class="muted">Scegli un sensore</span>`}
          <span class="chev">▾</span>
        </button>
        ${this._sensorOpen?`<input id="m-sensor-query" class="sensor-search" value="${esc(this._sensorQuery)}" placeholder="Cerca sensore…" autocomplete="off">
        <div class="menu-list" role="listbox">
          ${this._sensorOptions().length?this._sensorOptions().map(s=>`<button class="opt ${m.sensor_entity_id===s.id?"sel":""}" data-msensor="${esc(s.id)}" role="option" aria-selected="${m.sensor_entity_id===s.id}">
            <span><span class="opt-name">📟 ${esc(s.name)}</span><span class="sub" style="display:block">${esc(s.id)} · ${esc(s.value)}${esc(s.unit)}</span></span>
            <span class="check">✓</span></button>`).join(""):`<div class="opt">Nessun sensore trovato</div>`}
        </div>`:""}
      </div>
      <div class="row">
        <div><label>Allarme quando il valore è</label>
          <div class="seg">
            <button class="chip ${m.sensor_operator!=="above"?"on":""}" data-mop="below">Sotto</button>
            <button class="chip ${m.sensor_operator==="above"?"on":""}" data-mop="above">Sopra</button>
          </div></div>
        <div><label>Soglia</label><input id="m-threshold" type="number" step="any" value="${esc(m.sensor_threshold??"")}" placeholder="Es. 20"></div>
      </div>`:""}
      <label>Chi può vederla in elenco</label>
      <div class="seg">
        <button class="chip ${m.visibility==="private"?"on":""}" data-mvis="private">🔒 Privato</button>
        <button class="chip ${m.visibility==="all"?"on":""}" data-mvis="all">🌐 Tutti</button>
      </div>
      <div class="small">Privato: in elenco solo tu. Tutti: ogni utente di casa la vede. Fatto, Rimanda e Pausa restano solo ai destinatari.</div>
      <label>Destinatari notifica</label>
      <div class="dropdown">
        <button class="drop-btn" data-mrecipients-toggle aria-haspopup="listbox" aria-expanded="${this._maintRecipientsOpen}">
          ${chosen.length?chosen.map(o=>`<span class="tag">${esc(o.name)}</span>`).join(""):`<span class="muted">Nessun destinatario</span>`}
          <span class="chev">▾</span>
        </button>
        ${this._maintRecipientsOpen?`<div class="menu-list" role="listbox" aria-multiselectable="true">
          ${options.length?options.map(o=>`<button class="opt ${recip.has(o.id)?"sel":""}" data-mrecip="${esc(o.id)}" role="option" aria-selected="${recip.has(o.id)}">
            <span><span class="opt-name">${o.kind==="phone"?"📱":o.kind==="group"?"👥":"⚠️"} ${esc(o.name)}</span><span class="sub" style="display:block">${esc(o.service)} · ${(o.people||[]).length?o.people.map(person=>esc(person.name)).join(", "):"nessuna persona associata"}</span></span>
            <span class="check">✓</span></button>`).join(""):`<div class="opt">Nessun destinatario disponibile</div>`}
        </div>`:""}
      </div>
      <div class="small">Ricevono la notifica e possono premere Fatto/Rimanda/Pausa: <b>${derivedPeople.length?derivedPeople.map(person=>esc(person.name)).join(", "):"nessuno"}</b>.</div>
      <label>Note</label><textarea id="m-notes" rows="3" placeholder="Dettagli utili, dove si trova, cosa serve…">${esc(m.notes||"")}</textarea>
      <div class="switch"><div><b>Attiva</b><div class="small">Se spenta, nessuno allarme.</div></div>
        <button class="toggle ${m.enabled?"on":""}" data-mtoggle="enabled" aria-pressed="${Boolean(m.enabled)}" aria-label="Attiva"></button></div>
      </div>
      <div class="sheet-foot">
        ${m.maintenance_id&&m.can_delete?`<button class="danger" data-act="maint-delete" data-id="${m.maintenance_id}">Elimina</button>`:""}
        <button class="ghost" data-act="maint-cancel">Annulla</button>
        <button class="save" data-act="maint-save">Salva</button>
      </div>
    </section>`;
  }
  _syncMaintDraft(){
    const root=this.shadowRoot, m=this._maintEdit;
    if(!m || !root.querySelector("#m-name")) return;
    const val=(id)=>root.querySelector(id)?.value;
    m.name=val("#m-name")??m.name;
    m.interval_days=val("#m-interval")??m.interval_days;
    m.lead_days=val("#m-lead")??m.lead_days;
    m.last_done_date=val("#m-last")||"";
    m.next_due_date=val("#m-due")||"";
    m.notify_time=val("#m-time")||m.notify_time;
    if(root.querySelector("#m-threshold")) m.sensor_threshold=val("#m-threshold")??m.sensor_threshold;
    m.notes=val("#m-notes")??m.notes;
  }
  _bindMaintEditor(){
    const root=this.shadowRoot, m=this._maintEdit;
    const rerender=()=>{ this._syncMaintDraft(); this._render(); };
    root.querySelectorAll("[data-mcat]").forEach(b=>b.addEventListener("click",()=>{
      this._syncMaintDraft();
      const presetIcons=MAINT_CATEGORIES.map(c=>c[2]);
      m.category=b.dataset.mcat;
      const preset=(MAINT_CATEGORIES.find(c=>c[0]===m.category)||[])[2];
      // Icona preset segue la categoria; icona scelta a mano resta.
      if(preset&&presetIcons.includes(m.icon)) m.icon=preset;
      this._render();
    }));
    root.querySelectorAll("[data-micon]").forEach(b=>b.addEventListener("click",()=>{m.icon=b.dataset.micon;rerender();}));
    root.querySelectorAll("[data-mvis]").forEach(b=>b.addEventListener("click",()=>{m.visibility=b.dataset.mvis;rerender();}));
    root.querySelectorAll("[data-mop]").forEach(b=>b.addEventListener("click",()=>{m.sensor_operator=b.dataset.mop;rerender();}));
    root.querySelectorAll("[data-mtoggle]").forEach(b=>b.addEventListener("click",()=>{
      m[b.dataset.mtoggle]=!m[b.dataset.mtoggle]; rerender();
    }));
    // Intervallo/ultima esecuzione: aggiorna la scadenza calcolata.
    const recompute=()=>{
      this._syncMaintDraft();
      const interval=Number(m.interval_days);
      if(interval>0&&m.last_done_date){
        const due=new Date(`${m.last_done_date}T12:00:00`);
        due.setDate(due.getDate()+interval);
        m.next_due_date=isoDateOf(due);
      }
      this._render();
    };
    root.querySelector("#m-interval")?.addEventListener("change",recompute);
    root.querySelector("#m-last")?.addEventListener("change",recompute);
    root.querySelector("[data-msensor-toggle]")?.addEventListener("click",()=>{
      this._syncMaintDraft();
      if(m.sensor_entity_id||this._sensorOpen){
        m.sensor_entity_id=""; m.sensor_threshold=""; this._sensorOpen=false;
      } else { this._sensorOpen=true; }
      this._render();
    });
    root.querySelector("[data-msensor-open]")?.addEventListener("click",()=>{
      this._syncMaintDraft(); this._sensorOpen=!this._sensorOpen; this._render();
    });
    root.querySelector("#m-sensor-query")?.addEventListener("input",(ev)=>{
      this._syncMaintDraft(); this._sensorQuery=ev.target.value; this._render();
      const input=this.shadowRoot.querySelector("#m-sensor-query");
      if(input){ input.focus(); input.setSelectionRange(input.value.length,input.value.length); }
    });
    root.querySelectorAll("[data-msensor]").forEach(b=>b.addEventListener("click",()=>{
      this._syncMaintDraft();
      m.sensor_entity_id=b.dataset.msensor; this._sensorOpen=false; this._render();
    }));
    root.querySelector("[data-mrecipients-toggle]")?.addEventListener("click",()=>{
      this._syncMaintDraft(); this._maintRecipientsOpen=!this._maintRecipientsOpen; this._render();
    });
    root.querySelectorAll("[data-mrecip]").forEach(b=>b.addEventListener("click",()=>{
      this._syncMaintDraft();
      const id=b.dataset.mrecip, selected=new Set(m.recipients||[]);
      if(selected.has(id)) selected.delete(id); else selected.add(id);
      m.recipients=[...selected]; this._maintRecipientsOpen=true; this._render();
    }));
    if(this._focusEditor){
      this._focusEditor=false;
      root.querySelector("#m-name")?.focus();
    }
  }
  _collectMaintenance(){
    this._syncMaintDraft();
    const m=this._maintEdit;
    if(!String(m.name||"").trim()) throw new Error("Dai un nome alla manutenzione");
    const interval=m.interval_days===""||m.interval_days===null||m.interval_days===undefined
      ? null : Number(m.interval_days);
    const threshold=m.sensor_threshold===""||m.sensor_threshold===null||m.sensor_threshold===undefined
      ? null : Number(String(m.sensor_threshold).replace(",","."));
    if(m.sensor_entity_id&&threshold===null) throw new Error("Indica la soglia del sensore");
    if(!interval&&!m.next_due_date&&!m.sensor_entity_id)
      throw new Error("Scegli un intervallo, una scadenza o un sensore con soglia");
    return {
      maintenance_id:m.maintenance_id||undefined,
      name:m.name, category:m.category, icon:m.icon, notes:m.notes||"",
      enabled:Boolean(m.enabled),
      interval_days:interval,
      last_done_date:m.last_done_date||null,
      next_due_date:m.next_due_date||null,
      lead_days:Number(m.lead_days||0),
      notify_time:m.notify_time||"09:00",
      sensor_entity_id:m.sensor_entity_id||null,
      sensor_operator:m.sensor_operator||"below",
      sensor_threshold:m.sensor_entity_id?threshold:null,
      recipients:m.recipients||[],
      visibility:m.visibility,
    };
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
      if(act==="maint-new"){
        this._maintEdit=this._blankMaintenance(); this._error="";
        this._maintRecipientsOpen=false; this._sensorOpen=false; this._sensorQuery="";
        this._focusEditor=true; this._render(); return;
      }
      if(act==="maint-edit"){
        const item=this._maintenance(id);
        this._maintEdit={...item,recipients:[...(item.recipients||[])],
          interval_days:item.interval_days??"",sensor_threshold:item.sensor_threshold??"",
          sensor_entity_id:item.sensor_entity_id||"",
          last_done_date:item.last_done_date||"",next_due_date:item.next_due_date||""};
        this._error=""; this._maintRecipientsOpen=false;
        this._sensorOpen=false; this._sensorQuery="";
        this._focusEditor=true; this._render(); return;
      }
      if(act==="maint-cancel"){
        this._maintEdit=null; this._error="";
        this._maintRecipientsOpen=false; this._sensorOpen=false; this._render(); return;
      }
      if(act==="maint-save"){
        await this._hass.callWS({type:"reminder_hub/maintenance_save",...this._collectMaintenance()});
        this._maintEdit=null; this._maintRecipientsOpen=false; this._sensorOpen=false;
        await this._load(); return;
      }
      if(act==="maint-delete"){
        if(!confirm("Eliminare questa manutenzione?")) return;
        await this._hass.callWS({type:"reminder_hub/maintenance_delete",maintenance_id:id});
        this._maintEdit=null; await this._load(); return;
      }
      if(act==="maint-done"){
        await this._hass.callWS({type:"reminder_hub/maintenance_done",maintenance_id:id});
        await this._load(); return;
      }
      if(act==="maint-snooze-open"){
        this._sheet={kind:"maint-snooze",maintenance_id:id}; this._error=""; this._render(); return;
      }
      if(act==="maint-snooze-choice"){
        await this._hass.callWS({type:"reminder_hub/maintenance_snooze",maintenance_id:id,choice:dataset.choice});
        this._sheet=null; await this._load(); return;
      }
      if(act==="maint-pause"){
        await this._hass.callWS({type:"reminder_hub/maintenance_pause",maintenance_id:id});
        await this._load(); return;
      }
      if(act==="maint-resume"){
        await this._hass.callWS({type:"reminder_hub/maintenance_resume",maintenance_id:id});
        await this._load(); return;
      }
      if(act==="sheet-cancel"){ this._sheet=null; this._error=""; this._render(); return; }
    }catch(e){ this._error=e?.message||String(e); this._render(); }
  }
}
const PANEL_TAG = "reminder-hub-panel-0-1-25";
if (!customElements.get(PANEL_TAG)) customElements.define(PANEL_TAG, ReminderHubPanel);
