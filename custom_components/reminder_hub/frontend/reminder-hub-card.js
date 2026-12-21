// Reminder Hub Card v0.1.15 — prossimo promemoria e da fare.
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
      ha-card{padding:16px;cursor:pointer}
      .row{display:flex;gap:13px;align-items:center}
      .icon{width:46px;height:46px;border-radius:14px;display:grid;place-items:center;font-size:23px;background:#f4f6f8;flex:none}.icon svg{width:37px;height:37px;display:block}
      .grow{flex:1;min-width:0}.title{font-weight:850;font-size:17px}
      .small{color:var(--secondary-text-color);font-size:13px;margin-top:2px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
      .badge{font-size:12px;font-weight:850;padding:6px 9px;border-radius:999px;background:#4a2b10;color:#ffb86b}
      .ok{background:rgba(53,199,89,.16);color:#35c759}
      button{border:0;border-radius:999px;padding:9px 14px;background:#ffb020;color:#201400;font-weight:800;cursor:pointer}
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
  preview:false,
});
