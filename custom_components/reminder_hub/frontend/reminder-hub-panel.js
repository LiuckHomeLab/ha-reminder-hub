// Reminder Hub Panel v0.1.1 — promemoria configurabili da interfaccia.
// Visibilità: Privato (solo proprietario) oppure Tutti. Niente altro.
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
  return `${d.toLocaleDateString("it-IT",{day:"numeric",month:"short"})} ${time}`;
};
const recurrenceLabel = (r) => ({
  daily:"Ogni giorno", weekdays:(r.days||[]).map(d=>DAYS[d]).join(" · ")||"Giorni scelti",
  weekly:"Ogni settimana", monthly:`Ogni mese il ${r.month_day}`,
  month_end:`Ultimi ${r.last_days} giorni del mese`, interval:`Ogni ${r.interval_days} giorni`,
  once:`Una tantum ${r.once_date||""}`,
}[r.recurrence] || r.recurrence);

class ReminderHubPanel extends HTMLElement {
  constructor(){ super(); this.attachShadow({mode:"open"}); this._tab="today"; this._data=null; this._edit=null; this._error=""; }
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
  _goHome(){
    history.pushState(null,"","/");
    window.dispatchEvent(new CustomEvent("location-changed",{detail:{replace:false}}));
  }
  async _load(){
    try{ this._data = await this._hass.callWS({type:"reminder_hub/list"}); this._error=""; }
    catch(e){ this._error = e?.message || "Errore di caricamento"; }
    this._render();
  }
  _openOccurrences(){ return (this._data?.occurrences||[]).filter(o=>["pending","snoozed"].includes(o.status)); }
  _reminder(id){ return (this._data?.reminders||[]).find(r=>r.reminder_id===id); }
  _blank(){
    return {title:"",message:"",icon:"🔔",enabled:true,time:"09:00",recurrence:"daily",days:[0,1,2,3,4,5,6],
      once_date:new Date().toISOString().slice(0,10),auto_delete:"none",month_day:1,last_days:3,interval_days:2,
      start_date:"",end_date:"",recipients:[],visibility:"all",require_confirmation:true,
      allow_snooze:true,snooze_minutes:60,insist_enabled:false,insist_every_minutes:30,insist_max:3};
  }
  _render(){
    const data=this._data, open=this._openOccurrences();
    const reminders=data?.reminders||[];
    const today=new Date().toDateString();
    const doneToday=(data?.occurrences||[]).filter(o=>o.status==="done"&&o.resolved_at&&new Date(o.resolved_at).toDateString()===today);
    let listHtml="";
    if(this._tab==="done"){
      const hist=(data?.history||[]).filter(h=>["done","skipped","auto_deleted_after_send","auto_deleted_after_done"].includes(h.event));
      listHtml = hist.length ? hist.map(h=>`<div class="item"><div class="icon">✓</div><div class="grow"><div class="title">${esc(h.title)}</div><div class="small">${esc(h.event)} · ${fmtWhen(h.at)}</div></div></div>`).join("")
        : `<p class="muted">Nessun promemoria fatto.</p>`;
    } else {
      const items = reminders.filter(r=>{
        if(this._tab==="all") return true;
        if(this._tab==="upcoming") return r.enabled;
        return r.enabled && (open.some(o=>o.reminder_id===r.reminder_id) || (r.next_at && new Date(r.next_at).toDateString()===today) || doneToday.some(o=>o.reminder_id===r.reminder_id));
      });
      listHtml = items.length ? items.map(r=>{
        const occ=open.find(o=>o.reminder_id===r.reminder_id);
        const done=doneToday.find(o=>o.reminder_id===r.reminder_id);
        const state = occ ? `<span class="state due">${occ.status==="snoozed"?"Rimandato":"Da fare"}</span>`
          : done ? `<span class="state done">✓ Fatto ${fmtWhen(done.resolved_at)}</span>`
          : `<span class="state later">${r.enabled?fmtWhen(r.next_at):"Disattivo"}</span>`;
        const vis = r.visibility==="private" ? "🔒 Privato" : "🌐 Tutti";
        const noRecip = !(r.recipients||[]).length ? ` · ⚠️ nessun destinatario` : "";
        const actions = occ && r.can_confirm ? `<button data-act="done" data-id="${occ.occurrence_id}">Fatto</button>${r.allow_snooze?`<button class="ghost" data-act="snooze" data-id="${occ.occurrence_id}">Rimanda</button>`:""}` : "";
        return `<div class="item"><div class="icon">${esc(r.icon)}</div><div class="grow">
          <div class="title">${esc(r.title)}</div>
          <div class="small">${recurrenceLabel(r)} · ${esc(r.time)} · ${vis}${noRecip}</div></div>
          ${state}${actions}
          ${r.can_edit?`<button class="ghost" data-act="edit" data-id="${r.reminder_id}">Modifica</button>`:""}
        </div>`;
      }).join("") : `<p class="muted">Nessun promemoria qui. Creane uno o parti da un esempio.</p>`;
    }
    const examples=(data?.examples||[]).map(e=>`<button class="chip" data-act="example" data-id="${e.key}">${esc(e.icon)} ${esc(e.title)}</button>`).join("");
    this.shadowRoot.innerHTML=`<style>
      :host{display:block;background:#0b0f14;color:#f4f7fa;font-family:Inter,system-ui,sans-serif;min-height:100%}
      .wrap{max-width:980px;margin:auto;padding:22px}.top{display:flex;justify-content:space-between;align-items:center;gap:14px;flex-wrap:wrap}
      .topbar{display:flex;align-items:center;gap:8px;margin-bottom:14px}
      .topbar .spacer{flex:1}.topbar .home-btn{display:inline-flex;align-items:center;gap:7px;background:#1b2633;color:#fff;border:1px solid #2b3a4a}
      .menu-fallback{width:44px;height:44px;padding:0;display:none;place-items:center;background:transparent;color:#fff;font-size:24px}
      .topbar.visibile .menu-fallback{display:grid}
      .brand{display:flex;gap:13px;align-items:center}.logo{width:50px;height:50px;border-radius:15px;background:linear-gradient(145deg,#ffb020,#ff6b35);display:grid;place-items:center;font-size:26px}
      .muted,.small{color:#9fb0c0}.small{font-size:13px;margin-top:3px}
      button{border:0;border-radius:999px;padding:10px 16px;background:#ffb020;color:#201400;font-weight:800;cursor:pointer}
      button.ghost{background:#1b2633;color:#fff;border:1px solid #2b3a4a}
      .card{background:#141d28;border:1px solid #243243;border-radius:22px;padding:18px;margin-top:18px}
      .tabs{display:flex;gap:8px;flex-wrap:wrap;margin:14px 0}.chip{padding:8px 12px;border-radius:999px;background:#1e2a39;color:#cbd8e5;font-weight:700;cursor:pointer;border:0}
      .chip.on{background:#ffb020;color:#201400}
      .item{display:flex;gap:12px;align-items:center;padding:14px;border:1px solid #26364a;border-radius:17px;margin:10px 0;background:#101923;flex-wrap:wrap}
      .icon{width:46px;height:46px;border-radius:14px;display:grid;place-items:center;font-size:23px;background:#24344a}
      .grow{flex:1;min-width:180px}.title{font-weight:850}
      .state{font-size:12px;font-weight:850;padding:6px 9px;border-radius:999px}.due{background:#4a2b10;color:#ffb86b}
      .done{background:#123d2b;color:#63e6a4}.later{background:#26344a;color:#b9c9dc}
      .error{background:#4a1717;border:1px solid #8a2b2b;padding:12px;border-radius:14px;margin-top:14px}
      label{display:block;font-size:12px;letter-spacing:.07em;text-transform:uppercase;color:#91a5ba;font-weight:850;margin:14px 0 7px}
      input,select,textarea{width:100%;box-sizing:border-box;background:#0e1621;border:1px solid #2a3a4f;color:#fff;border-radius:12px;padding:11px 12px}
      .row{display:grid;grid-template-columns:1fr 1fr;gap:12px}@media(max-width:720px){.row{grid-template-columns:1fr}.wrap{padding:14px}}
      .days,.icons,.checks{display:flex;gap:7px;flex-wrap:wrap}.day{width:38px;height:38px;border-radius:50%;display:grid;place-items:center;background:#1e2a39;font-weight:800;cursor:pointer;border:0;color:#fff;padding:0}
      .day.on{background:#ffb020;color:#201400}.icons button{background:#1e2a39;font-size:20px;padding:9px 11px}.icons button.on{outline:2px solid #ffb020}
      .checks label{display:flex;gap:8px;align-items:center;text-transform:none;letter-spacing:0;font-size:14px;color:#e8eff6;margin:6px 0}
      .checks input{width:auto}.switch{display:flex;justify-content:space-between;gap:12px;align-items:center;padding:11px 0;border-top:1px solid #243243}
      .switch input{width:auto;transform:scale(1.4)}
      .phone{background:#05080c;border:1px solid #2b3a4a;border-radius:24px;padding:14px;margin-top:14px}
      .notif{background:#1c2735;border-radius:18px;padding:14px}.actions{display:flex;gap:16px;color:#ffb86b;font-weight:850;margin-top:10px}
      .foot{display:flex;gap:10px;justify-content:flex-end;margin-top:16px;flex-wrap:wrap}
    </style><main class="wrap">
      <nav class="topbar" aria-label="Navigazione pannello">
        <ha-menu-button></ha-menu-button>
        <button class="menu-fallback" data-act="menu" aria-label="Apri menu">☰</button>
        <button class="home-btn" data-act="home" aria-label="Torna alla plancia Home">⌂ Home</button>
        <span class="spacer"></span>
      </nav>
      <header class="top"><div class="brand"><div class="logo">🔔</div><div>
        <h1 style="margin:0">Reminder Hub</h1><div class="muted">Promemoria configurati da interfaccia, senza automazioni sparse</div></div></div>
        <button data-act="new">＋ Nuovo promemoria</button></header>
      ${this._error?`<div class="error">${esc(this._error)}</div>`:""}
      <section class="card">
        <div class="tabs">${[["today","Oggi"],["upcoming","Prossimi"],["all","Tutti"],["done","Fatti"]].map(([k,l])=>`<button class="chip ${this._tab===k?"on":""}" data-act="tab" data-id="${k}">${l}</button>`).join("")}</div>
        ${listHtml}
        <label>Esempi da cui partire (destinatari da scegliere)</label>
        <div class="tabs">${examples}</div>
      </section>
      ${this._edit?this._editorHtml():""}
    </main>`;
    this.shadowRoot.querySelectorAll("[data-act]").forEach(el=>el.addEventListener("click",()=>this._action(el.dataset.act,el.dataset.id)));
    this._syncMenu();
    if(this._edit) this._bindEditor();
  }
  _editorHtml(){
    const r=this._edit, services=this._data?.notify_services||[];
    const recip=new Set(r.recipients||[]);
    return `<section class="card" id="editor"><h2 style="margin-top:0">${r.reminder_id?"Modifica":"Nuovo"} promemoria</h2>
    <div class="row"><div><label>Nome</label><input id="f-title" value="${esc(r.title)}"></div>
    <div><label>Orario</label><input id="f-time" type="time" value="${esc(r.time)}"></div></div>
    <label>Messaggio notifica</label><input id="f-message" value="${esc(r.message||"")}" placeholder="Testo della notifica">
    <label>Icona</label><div class="icons">${ICONS.map(i=>`<button data-icon="${i}" class="${r.icon===i?"on":""}">${i}</button>`).join("")}</div>
    <div class="row"><div><label>Ricorrenza</label><select id="f-recurrence">${RECURRENCES.map(([k,l])=>`<option value="${k}" ${r.recurrence===k?"selected":""}>${l}</option>`).join("")}</select></div>
    <div><label>Scadenza / fine (opzionale)</label><input id="f-end" type="date" value="${esc(r.end_date||"")}"></div></div>
    <div id="f-days-wrap"><label>Giorni</label><div class="days">${DAYS.map((d,i)=>`<button class="day ${(r.days||[]).includes(i)?"on":""}" data-day="${i}">${d}</button>`).join("")}</div></div>
    <div class="row">
      <div id="f-once-wrap"><label>Data una tantum</label><input id="f-once" type="date" value="${esc(r.once_date||"")}">
      <label>Dopo l'evento</label><div class="tabs" style="margin:0">
        ${[["after_send","Elimina dopo invio"],["after_done","Elimina dopo Fatto"],["none","Conserva in Fatti"]].map(([k,l])=>`<button class="chip ${r.auto_delete===k?"on":""}" data-autodel="${k}">${l}</button>`).join("")}
      </div><div class="small">Dopo invio: sparisce appena la notifica parte. Dopo Fatto: resta finché non confermi. Conserva: resta nello storico Fatti.</div></div>
      <div><label>Giorno del mese / ultimi giorni / ogni N giorni</label>
      <div class="row"><input id="f-monthday" type="number" min="1" max="31" value="${r.month_day||1}" title="Giorno del mese">
      <input id="f-lastdays" type="number" min="1" max="7" value="${r.last_days||3}" title="Ultimi giorni"></div>
      <input id="f-interval" type="number" min="1" max="365" value="${r.interval_days||2}" title="Ogni N giorni" style="margin-top:8px">
      <label>Inizio (opzionale)</label><input id="f-start" type="date" value="${esc(r.start_date||"")}"></div>
    </div>
    <label>Visibilità promemoria e notifica</label>
    <div class="tabs" style="margin:0">
      <button class="chip ${r.visibility==="private"?"on":""}" data-vis="private">🔒 Privato</button>
      <button class="chip ${r.visibility==="all"?"on":""}" data-vis="all">🌐 Tutti</button>
    </div>
    <div class="small">Privato: solo tu vedi, modifichi e confermi. Tutti: ogni utente autenticato vede e conferma (Fatto/Rimanda); modifica solo proprietario.</div>
    <label>Destinatari notifica (nessun default)</label>
    <div class="checks">${services.length?services.map(s=>`<label><input type="checkbox" data-recip="${esc(s)}" ${recip.has(s)?"checked":""}> notify.${esc(s)}</label>`).join(""):"<span class='muted'>Nessun servizio notify disponibile.</span>"}</div>
    ${[["require_confirmation","Richiedi conferma","Pulsante Fatto nella notifica"],
       ["allow_snooze","Consenti rimanda","Pulsante Rimanda nella notifica"],
       ["insist_enabled","Insisti se non confermato","Ripeti la notifica finché non confermi"],
       ["enabled","Attivo","Promemoria attivo"]]
      .map(([k,l,d])=>`<div class="switch"><div><b>${l}</b><div class="small">${d}</div></div><input type="checkbox" id="f-${k}" ${r[k]?"checked":""}></div>`).join("")}
    <div class="row"><div><label>Rimanda (minuti)</label><input id="f-snooze" type="number" min="5" max="1440" value="${r.snooze_minutes||60}"></div>
    <div><label>Insisti ogni (minuti) / max volte</label><div class="row">
      <input id="f-insist-every" type="number" min="5" max="1440" value="${r.insist_every_minutes||30}">
      <input id="f-insist-max" type="number" min="1" max="10" value="${r.insist_max||3}"></div></div></div>
    <div class="phone"><div class="small">ANTEPRIMA NOTIFICA</div><div class="notif">
      <b id="pv-title">${esc(r.icon)} ${esc(r.title||"Promemoria")}</b>
      <div class="small" id="pv-msg">${esc(r.message||r.title||"")}</div>
      <div class="actions"><span>Fatto</span><span>Rimanda ${r.snooze_minutes||60} min</span></div></div></div>
    <div class="foot">
      ${r.reminder_id&&r.can_delete?`<button class="ghost" data-act="delete" data-id="${r.reminder_id}">Elimina</button>
      <button class="ghost" data-act="test" data-id="${r.reminder_id}">Invia prova</button>`:""}
      <button class="ghost" data-act="cancel">Annulla</button>
      <button data-act="save">Salva</button>
    </div></section>`;
  }
  _bindEditor(){
    const root=this.shadowRoot, r=this._edit;
    const syncVisibility=()=>{
      const rec=root.querySelector("#f-recurrence").value;
      root.querySelector("#f-days-wrap").style.display=["weekdays","weekly"].includes(rec)?"":"none";
      root.querySelector("#f-once-wrap").style.display=rec==="once"?"":"none";
    };
    root.querySelector("#f-recurrence").addEventListener("change",syncVisibility); syncVisibility();
    root.querySelectorAll("[data-icon]").forEach(b=>b.addEventListener("click",()=>{r.icon=b.dataset.icon;this._render();}));
    root.querySelectorAll("[data-day]").forEach(b=>b.addEventListener("click",()=>{
      const d=Number(b.dataset.day); r.days=r.days||[];
      r.days=r.days.includes(d)?r.days.filter(x=>x!==d):[...r.days,d].sort(); b.classList.toggle("on");
    }));
    root.querySelectorAll("[data-vis]").forEach(b=>b.addEventListener("click",()=>{r.visibility=b.dataset.vis;this._render();}));
    root.querySelectorAll("[data-autodel]").forEach(b=>b.addEventListener("click",()=>{r.auto_delete=b.dataset.autodel;this._render();}));
    const preview=()=>{
      root.querySelector("#pv-title").textContent=`${r.icon} ${root.querySelector("#f-title").value||"Promemoria"}`;
      root.querySelector("#pv-msg").textContent=root.querySelector("#f-message").value||root.querySelector("#f-title").value;
    };
    root.querySelector("#f-title").addEventListener("input",preview);
    root.querySelector("#f-message").addEventListener("input",preview);
    root.querySelector("#editor")?.scrollIntoView({behavior:"smooth"});
  }
  _collect(){
    const root=this.shadowRoot, r=this._edit, val=(id)=>root.querySelector(id)?.value;
    return {
      reminder_id:r.reminder_id||undefined,
      title:val("#f-title"), message:val("#f-message"), icon:r.icon,
      time:val("#f-time"), recurrence:val("#f-recurrence"), days:r.days||[],
      once_date:val("#f-once")||null, auto_delete:r.auto_delete||"none",
      month_day:Number(val("#f-monthday")||1), last_days:Number(val("#f-lastdays")||3),
      interval_days:Number(val("#f-interval")||2),
      start_date:val("#f-start")||null, end_date:val("#f-end")||null,
      recipients:[...root.querySelectorAll("[data-recip]:checked")].map(el=>el.dataset.recip),
      visibility:r.visibility,
      require_confirmation:root.querySelector("#f-require_confirmation").checked,
      allow_snooze:root.querySelector("#f-allow_snooze").checked,
      insist_enabled:root.querySelector("#f-insist_enabled").checked,
      enabled:root.querySelector("#f-enabled").checked,
      snooze_minutes:Number(val("#f-snooze")||60),
      insist_every_minutes:Number(val("#f-insist-every")||30),
      insist_max:Number(val("#f-insist-max")||3),
    };
  }
  async _action(act,id){
    try{
      if(act==="home"){ this._goHome(); return; }
      if(act==="menu"){
        this.dispatchEvent(new CustomEvent("hass-toggle-menu",{bubbles:true,composed:true}));
        return;
      }
      if(act==="tab"){ this._tab=id; this._render(); return; }
      if(act==="new"){ this._edit=this._blank(); this._render(); return; }
      if(act==="edit"){ this._edit={...this._reminder(id)}; this._render(); return; }
      if(act==="cancel"){ this._edit=null; this._render(); return; }
      if(act==="example"){
        const res=await this._hass.callWS({type:"reminder_hub/import_example",key:id});
        await this._load(); this._edit={...res.reminder}; this._render(); return;
      }
      if(act==="save"){
        await this._hass.callWS({type:"reminder_hub/save",...this._collect()});
        this._edit=null; await this._load(); return;
      }
      if(act==="delete"){
        if(!confirm("Eliminare questo promemoria?")) return;
        await this._hass.callWS({type:"reminder_hub/delete",reminder_id:id});
        this._edit=null; await this._load(); return;
      }
      if(act==="test"){ await this._hass.callWS({type:"reminder_hub/test",reminder_id:id}); alert("Prova inviata"); return; }
      if(["done","snooze","skip"].includes(act)){
        await this._hass.callWS({type:`reminder_hub/${act}`,occurrence_id:id});
        await this._load(); return;
      }
    }catch(e){ this._error=e?.message||String(e); this._render(); }
  }
}
customElements.define("reminder-hub-panel", ReminderHubPanel);
