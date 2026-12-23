// Reminder Hub Card v0.1.25 — prossimo promemoria e da fare.
// Config: type: custom:reminder-hub-card, title opzionale.
// Mostra solo promemoria destinati all'utente corrente (websocket
// personale); Fatto solo al destinatario. Tocco: apre pannello.
// In pausa o con prossima saltata: non risulta prossimo né da fare
// (next_at lato server salta già pausa e occorrenza saltata).
const esc = (v) => String(v ?? "").replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;").replace(/"/g,"&quot;");
const fmtWhen = (iso) => {
  if (!iso) return "";
  const d = new Date(iso), now = new Date();
  const time = d.toLocaleTimeString("it-IT",{hour:"2-digit",minute:"2-digit"});
  if (d.toDateString() === now.toDateString()) return `alle ${time}`;
  const tomorrow = new Date(now); tomorrow.setDate(now.getDate()+1);
  if (d.toDateString() === tomorrow.toDateString()) return `domani ${time}`;
  return `${d.toLocaleDateString("it-IT",{day:"numeric",month:"short"})} ${time}`;
};

class ReminderHubCard extends HTMLElement {
  constructor(){ super(); this.attachShadow({mode:"open"}); this._config={title:"Promemoria"}; this._last=""; this._data=null; this._loading=false; this._loadedAt=0; }
  static getStubConfig(){ return {}; }
  static getConfigElement(){ return document.createElement("reminder-hub-card-editor"); }
  setConfig(config){ this._config={title:"Promemoria",...config}; this._last=""; this._render(); }
  set hass(hass){ this._hass=hass; this._maybeLoad(); this._render(); }
  async _maybeLoad(force=false){
    if(!this._hass?.callWS || this._loading) return;
    if(!force && Date.now()-this._loadedAt<15000) return;
    this._loading=true;
    try{ this._data=await this._hass.callWS({type:"reminder_hub/list"}); this._loadedAt=Date.now(); this._last=""; }
    catch(e){ this._data=null; }
    finally{ this._loading=false; this._render(); }
  }
  getCardSize(){ return 2; }
  _sensor(){
    const states=this._hass?.states||{};
    if(this._config.entity && states[this._config.entity]) return states[this._config.entity];
    return states["sensor.reminder_hub_prossimo"] || null;
  }
  _render(){
    if(!this._hass) return;
    const reminders=(this._data?.reminders||[]).filter(r=>r.is_recipient&&r.enabled&&!r.is_paused);
    const byId=new Map(reminders.map(r=>[r.reminder_id,r]));
    const due=(this._data?.occurrences||[])
      .filter(o=>["pending","snoozed"].includes(o.status)&&byId.has(o.reminder_id))
      .sort((a,b)=>String(a.scheduled_at).localeCompare(String(b.scheduled_at)))
      .map(o=>({...o,title:byId.get(o.reminder_id)?.title,icon:byId.get(o.reminder_id)?.icon}));
    const dueCount=due.length;
    const next=reminders.filter(r=>r.next_at&&r.next_at!==r.skipped_next?.scheduled_at).sort((a,b)=>String(a.next_at).localeCompare(String(b.next_at)))[0];
    const key=JSON.stringify([next?.reminder_id,next?.next_at,dueCount,due.map(d=>d.occurrence_id),this._config.title,Boolean(this._data)]);
    if(key===this._last) return; this._last=key;
    const firstDue=due[0];
    const subtitle = !this._data ? "Caricamento promemoria…"
      : dueCount
      ? `Da fare: ${esc(firstDue?.title||"")} ${dueCount>1?`e altri ${dueCount-1}`:""}`
      : next ? `Prossimo: ${esc(next.icon||"🔔")} ${esc(next.title)} ${fmtWhen(next.next_at)}`
      : "Nessun promemoria per te in programma";
    this.shadowRoot.innerHTML=`<style>
      ha-card{padding:16px;cursor:pointer;background:#1B1C1E;color:#F5F5F5;border:1px solid rgba(255,255,255,.09);border-radius:18px}
      .row{display:flex;gap:13px;align-items:center}
      .icon{width:46px;height:46px;border-radius:14px;display:grid;place-items:center;font-size:23px;background:#f4f6f8;flex:none}.icon svg{width:37px;height:37px;display:block}
      .grow{flex:1;min-width:0}.title{font-weight:850;font-size:17px}
      .small{color:#A8ADB3;font-size:13px;margin-top:2px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
      .badge{font-size:12px;font-weight:850;padding:6px 9px;border-radius:999px;background:rgba(251,191,36,.14);color:#FBBF24}
      .ok{background:rgba(52,211,153,.14);color:#34D399}
      button{border:0;border-radius:14px;padding:9px 14px;background:linear-gradient(120deg,#1F4E5F,#2F4F74 55%,#4B3F6E);color:#fff;font-weight:800;cursor:pointer}
    </style><ha-card><div class="row">
      <div class="icon"><svg viewBox="0 0 100 100" aria-hidden="true"><defs><linearGradient id="rh-grad" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#0091c9"/><stop offset="1" stop-color="#673ab7"/></linearGradient></defs><path d="M50 27 V19" fill="none" stroke="url(#rh-grad)" stroke-width="9.5" stroke-linecap="round"/><path d="M31 74 V51 C31 34 39 27 50 27 C61 27 69 34 69 51 V74" fill="none" stroke="url(#rh-grad)" stroke-width="9.5" stroke-linecap="round" stroke-linejoin="round"/><path d="M23 74 H77" fill="none" stroke="#f5b301" stroke-width="9" stroke-linecap="round"/><path d="M42 83 Q50 90 58 83" fill="none" stroke="url(#rh-grad)" stroke-width="7.5" opacity=".55" stroke-linecap="round"/></svg></div>
      <div class="grow"><div class="title">${esc(this._config.title)}</div>
      <div class="small">${subtitle}</div></div>
      ${dueCount?`<span class="badge">${dueCount} da fare</span><button id="done">Fatto</button>`:`<span class="badge ok">✓ In ordine</span>`}
    </div></ha-card>`;
    this.shadowRoot.querySelector("ha-card").addEventListener("click",()=>{
      history.pushState(null,"","/reminder-hub");
      window.dispatchEvent(new CustomEvent("location-changed"));
    });
    const doneBtn=this.shadowRoot.querySelector("#done");
    if(doneBtn && firstDue) doneBtn.addEventListener("click",async(ev)=>{
      ev.stopPropagation();
      try{ await this._hass.callWS({type:"reminder_hub/done",occurrence_id:firstDue.occurrence_id}); await this._maybeLoad(true); }
      catch(e){ /* permessi: il pannello mostra l'errore */ }
    });
  }
}
if (!customElements.get("reminder-hub-card")) customElements.define("reminder-hub-card", ReminderHubCard);

class ReminderHubCardEditor extends HTMLElement {
  setConfig(config){ this._config={title:"Promemoria",...config}; this._render(); }
  set hass(hass){ this._hass=hass; }
  _render(){
    this.innerHTML=`<div style="display:grid;gap:10px">
      <label>Titolo<input id="title" value="${esc(this._config.title)}" style="width:100%"></label>
      <label>Entità sensore (opzionale)<input id="entity" value="${esc(this._config.entity||"")}" placeholder="sensor.reminder_hub_prossimo" style="width:100%"></label>
    </div>`;
    this.querySelectorAll("input").forEach(el=>el.addEventListener("change",()=>{
      const config={...this._config,
        title:this.querySelector("#title").value,
        entity:this.querySelector("#entity").value||undefined};
      this.dispatchEvent(new CustomEvent("config-changed",{detail:{config},bubbles:true,composed:true}));
    }));
  }
}
if (!customElements.get("reminder-hub-card-editor")) customElements.define("reminder-hub-card-editor", ReminderHubCardEditor);

window.customCards = window.customCards || [];
if (!window.customCards.some((c) => c.type === "reminder-hub-card")) window.customCards.push({
  type:"reminder-hub-card", name:"Reminder Hub",
  description:"Prossimo promemoria e promemoria da fare",
  preview:true,
});

// Card Notifiche: plancia semplice, solo promemoria dell'utente
// corrente. Da gestire con Fatto/Rimanda, poi Prossime oggi.
class ReminderHubNotificationsCard extends HTMLElement {
  constructor(){ super(); this.attachShadow({mode:"open"});
    this._config={title:"Notifiche"}; this._data=null; this._loading=false;
    this._loadedAt=0; this._snoozeFor=null; this._error=""; this._busy=false; }
  static getStubConfig(){ return {}; }
  static getConfigElement(){ return document.createElement("reminder-hub-card-editor"); }
  setConfig(config){ this._config={title:"Notifiche",...config}; this._render(); }
  set hass(hass){ this._hass=hass; this._maybeLoad(); }
  async _maybeLoad(force=false){
    if(!this._hass?.callWS || this._loading) return;
    if(!force && Date.now()-this._loadedAt<10000) return;
    this._loading=true;
    try{ this._data=await this._hass.callWS({type:"reminder_hub/list"});
      this._loadedAt=Date.now(); }
    catch(e){ this._error=e?.message||"Errore di caricamento"; }
    finally{ this._loading=false; this._render(); }
  }
  getCardSize(){ return 6; }
  async _act(type,extra){
    if(this._busy) return; this._busy=true; this._error="";
    try{ await this._hass.callWS({type,...extra}); this._snoozeFor=null;
      await this._maybeLoad(true); }
    catch(e){ this._error=e?.message||"Operazione non riuscita"; this._render(); }
    finally{ this._busy=false; }
  }
  _render(){
    if(!this._hass) return;
    const reminders=(this._data?.reminders||[]).filter(r=>r.is_recipient&&r.enabled&&!r.is_paused);
    const byId=new Map(reminders.map(r=>[r.reminder_id,r]));
    const due=(this._data?.occurrences||[])
      .filter(o=>["pending","snoozed"].includes(o.status)&&byId.has(o.reminder_id))
      .sort((a,b)=>String(a.scheduled_at).localeCompare(String(b.scheduled_at)));
    const now=new Date();
    const upcoming=reminders
      .filter(r=>r.next_at && new Date(r.next_at).toDateString()===now.toDateString()
        && new Date(r.next_at)>now)
      .sort((a,b)=>String(a.next_at).localeCompare(String(b.next_at)));
    const timeOf=(iso)=>new Date(iso).toLocaleTimeString("it-IT",{hour:"2-digit",minute:"2-digit"});
    const dueHtml=due.length?due.map(o=>{
      const r=byId.get(o.reminder_id);
      const snoozed=o.status==="snoozed"&&o.snooze_until
        ? `<div class="small">Rimandata a ${fmtWhen(o.snooze_until)}</div>`:"";
      const choices=this._snoozeFor===o.occurrence_id
        ? `<div class="choices">${[["10m","10 minuti"],["1h","1 ora"],["tomorrow","Domani stessa ora"]]
            .map(([k,l])=>`<button class="choice" data-snooze="${k}" data-id="${o.occurrence_id}">${l}</button>`).join("")}</div>`:"";
      return `<div class="row"><div class="item"><div class="ic">${esc(r.icon||"🔔")}</div>
        <div class="grow"><div class="name">${esc(r.title)}</div>
        <div class="small">${esc(r.message||"")} ${r.message?"· ":""}${fmtWhen(o.scheduled_at)}</div>${snoozed}</div></div>
        <div class="actions"><button class="done" data-done="${o.occurrence_id}">✓ Fatto</button>
        ${r.allow_snooze?`<button class="ghost" data-snooze-open="${o.occurrence_id}">Rimanda ▾</button>`:""}</div>${choices}</div>`;
    }).join(""):`<div class="empty">✓ Niente da gestire</div>`;
    const upHtml=upcoming.length?upcoming.map(r=>{
      const note=r.confirm_skips_rest_of_day&&(r.times||[]).length>1
        ? `<div class="small">Si salta se confermi un altro orario di oggi</div>`:"";
      return `<div class="row"><div class="item"><div class="ic">${esc(r.icon||"🔔")}</div>
        <div class="grow"><div class="name">${esc(r.title)}</div>${note}</div>
        <div class="when">${timeOf(r.next_at)}</div></div></div>`;
    }).join(""):`<div class="empty">Nessuna altra notifica oggi</div>`;
    this.shadowRoot.innerHTML=`<style>
      ha-card{padding:14px;max-width:980px;margin:0 auto;background:#1B1C1E;color:#F5F5F5;border:1px solid rgba(255,255,255,.09);border-radius:18px}
      h1{font-size:22px;margin:0 0 4px}
      h2{font-size:15px;margin:14px 0 4px;color:#A8ADB3}
      .item{display:flex;gap:10px;align-items:center;padding:8px 0;border-top:1px solid rgba(255,255,255,.09)}
      .ic{width:38px;height:38px;border-radius:11px;display:grid;place-items:center;font-size:19px;background:#232527;flex:none}
      .grow{flex:1;min-width:0}.name{font-weight:850;font-size:15.5px}
      .small{color:#A8ADB3;font-size:12.5px;margin-top:1px;line-height:1.45}
      .when{font-weight:800;font-size:16px}
      .actions{display:flex;gap:7px;flex-wrap:wrap;margin:2px 0 10px 48px}
      button{border:0;border-radius:14px;padding:7px 13px;font-weight:800;cursor:pointer;font-size:13.5px;flex:none}
      .done{background:rgba(52,211,153,.14);color:#34D399;border:1px solid rgba(52,211,153,.35)}
      .ghost{background:#232527;color:#F5F5F5;border:1px solid rgba(255,255,255,.09)}
      .choices{display:flex;gap:7px;flex-wrap:wrap;margin:0 0 10px 48px}
      .choice{background:#232527;color:#F5F5F5;border:1px solid rgba(255,255,255,.09);border-radius:999px;padding:7px 12px}
      .empty{color:#A8ADB3;padding:10px 0}
      .error{background:rgba(248,113,113,.14);color:#F87171;border-radius:12px;padding:10px 12px;margin:10px 0}
      @media(max-width:520px){.actions,.choices{margin-left:0}}
      @media(min-width:700px){.row{display:flex;align-items:center;gap:16px;border-top:1px solid rgba(255,255,255,.09);padding:6px 0;flex-wrap:wrap}
      .row .item{flex:1;border-top:0;padding:6px 0;min-width:260px}
      .row .actions{margin:0;flex:none}.row .actions button{flex:none;padding:7px 13px}
      .row .choices{margin:0 0 8px 48px;width:100%}}
    </style><ha-card>
      ${this._error?`<div class="error">${esc(this._error)}</div>`:""}
      ${!this._data?`<div class="empty">Caricamento…</div>`:`
      <h2>Da gestire${due.length?` (${due.length})`:""}</h2>${dueHtml}
      <h2>Prossime oggi</h2>${upHtml}`}
    </ha-card>`;
    this.shadowRoot.querySelectorAll("[data-done]").forEach(b=>
      b.addEventListener("click",()=>this._act("reminder_hub/done",{occurrence_id:b.dataset.done})));
    this.shadowRoot.querySelectorAll("[data-snooze-open]").forEach(b=>
      b.addEventListener("click",()=>{
        this._snoozeFor=this._snoozeFor===b.dataset.snoozeOpen?null:b.dataset.snoozeOpen;
        this._render();
      }));
    this.shadowRoot.querySelectorAll("[data-snooze]").forEach(b=>
      b.addEventListener("click",()=>this._act("reminder_hub/snooze",
        {occurrence_id:b.dataset.id,choice:b.dataset.snooze})));
  }
}
if (!customElements.get("reminder-hub-notifications-card")) customElements.define("reminder-hub-notifications-card", ReminderHubNotificationsCard);
if (!window.customCards.some((c) => c.type === "reminder-hub-notifications-card")) window.customCards.push({
  type:"reminder-hub-notifications-card", name:"Reminder Hub Notifiche",
  description:"Plancia semplice: tue notifiche da gestire, Fatto e Rimanda",
  preview:true,
});
