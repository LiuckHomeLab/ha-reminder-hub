"""Smoke test rendering pannello (DOM simulato in node).

Verifica le schermate del render approvato: Oggi con azioni nuove,
Prossimi con pausa/salto, Gestione sola lettura, Fatti con chi,
modali Rimanda/Salta/Pausa, editor senza «Rimanda (minuti)».
"""

import json
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).parents[1]
PANEL = ROOT / "custom_components" / "reminder_hub" / "frontend" / "reminder-hub-panel.js"

HARNESS = r"""
const registry = {};
const fakeEl = () => ({
  value: "", textContent: "", innerHTML: "", style: {}, dataset: {},
  classList: { toggle() {}, add() {}, remove() {} },
  addEventListener() {}, focus() {}, querySelector: () => null,
  querySelectorAll: () => [],
});
class HTMLElement {
  attachShadow() {
    const els = {};
    this.shadowRoot = {
      innerHTML: "",
      querySelector: (sel) => els[sel] ?? (els[sel] = fakeEl()),
      querySelectorAll: () => [],
    };
    return this.shadowRoot;
  }
  dispatchEvent() {}
}
const customElements = {
  get: (tag) => registry[tag],
  define: (tag, cls) => { registry[tag] = cls; },
};
const document = { addEventListener() {}, removeEventListener() {} };
const window = { matchMedia: () => ({ matches: true }) };
"""

SCENARIO = r"""
const Panel = registry["reminder-hub-panel-0-1-24"];
const panel = new Panel();
const people = [{id:"luca",name:"Luca"},{id:"giulia",name:"Giulia"}];
const base = {
  enabled:true, visibility:"all", recurrence:"daily", days:[],
  recipients:["famiglia"], recipient_people:people,
  is_recipient:true, can_manage:true, can_confirm:true, can_edit:true,
  can_delete:true, allow_snooze:true, require_confirmation:true,
  is_paused:false, paused_until:null, paused_by_name:null,
  resume_at:null, skipped_next:null, skip_target:null,
};
const due = {...base, reminder_id:"r1", title:"Vitamina D", icon:"💊",
  times:["07:00","18:30"], time:"07:00", next_at:"2026-12-21T07:00:00",
  skip_target:{occurrence_id:"o1", scheduled_at:"2026-12-20T18:30:00",
    is_open:true, following_at:"2026-12-21T07:00:00"}};
const paused = {...base, reminder_id:"r2", title:"PianteInPausa", icon:"🌱",
  times:["09:00"], time:"09:00", is_paused:true,
  paused_until:"2026-12-27", paused_by_name:"Giulia",
  resume_at:"2026-12-28T09:00:00", next_at:"2026-12-28T09:00:00"};
const skipped = {...base, reminder_id:"r3", title:"Umido", icon:"🗑️",
  times:["21:00"], time:"21:00", next_at:"2026-12-21T21:00:00",
  skipped_next:{occurrence_id:"o9", scheduled_at:"2026-12-20T21:00:00",
    by_name:"Luca"}};
const once = {...base, reminder_id:"r4", title:"UnaTantum", icon:"📅",
  recurrence:"once", once_date:"2026-12-25", times:["10:00"], time:"10:00",
  next_at:"2026-12-25T10:00:00"};
panel._data = {
  reminders:[due,paused,skipped,once],
  occurrences:[{occurrence_id:"o1",reminder_id:"r1",
    scheduled_at:"2026-12-20T18:30:00",status:"pending"}],
  history:[
    {event:"paused",title:"Vitamina D",paused_until:"2026-12-27",
     by_name:"Giulia",at:"2026-12-20T21:40:00"},
    {event:"skipped",title:"Vitamina D",
     scheduled_at:"2026-12-20T18:30:00",by_name:"Luca",
     at:"2026-12-20T21:38:00"},
    {event:"snoozed",title:"Umido",snooze_until:"2026-12-21T21:00:00",
     by_name:"Luca",at:"2026-12-20T21:05:00"},
  ],
  notify_services:[], people, current_user_id:"luca",
  can_manage_recipients:true,
};
const out = {};
const render = () => { panel._render(); return panel.shadowRoot.innerHTML; };
panel._tab="today"; panel._view="monitor"; out.today=render();
panel._tab="upcoming"; out.upcoming=render();
panel._tab="done"; out.done=render();
panel._view="manage"; panel._manageTab="reminders"; out.manage=render();
panel._view="monitor"; panel._tab="today";
panel._sheet={kind:"snooze",occurrence_id:"o1",reminder_id:"r1"};
out.snoozeSheet=render();
panel._sheet={kind:"skip",reminder_id:"r1"}; out.skipSheet=render();
panel._sheet={kind:"pause",reminder_id:"r1",preset:7,until:"2026-12-27"};
out.pauseSheet=render();
panel._sheet=null;
panel._edit={...due, message:"", auto_delete:"none", month_day:1,
  last_days:3, interval_days:2, start_date:"", end_date:"",
  insist_enabled:false, insist_every_minutes:30, insist_max:3};
out.editor=render();
out.previewActions=panel.shadowRoot.querySelector("#pv-actions").innerHTML;

panel._data.maintenance=[
  {maintenance_id:"m1",name:"SaleAddolcitore",category:"acqua",icon:"💧",
   notes:"Sacco in cantina",enabled:true,interval_days:90,
   last_done_date:"2026-09-24",next_due_date:"2026-12-23",lead_days:7,
   notify_time:"09:00",sensor_entity_id:"sensor.sale",sensor_operator:"below",
   sensor_threshold:20,sensor_value:10,sensor_name:"Livello sale",
   sensor_unit:"%",sensor_warning:false,status:"due",reason:"date",
   days_left:0,snoozed:false,completed:false,visibility:"all",
   recipients:["famiglia"],recipient_people:people,can_manage:true,
   can_act:true,can_edit:true,can_delete:true,is_recipient:true,
   paused_by_name:null,last_done_by_name:"Giulia",
   history:[{event:"done",at:"2026-09-24T10:00:00",by_name:"Giulia",
     next_due_date:"2026-12-23"}]},
  {maintenance_id:"m2",name:"FiltroCappa",category:"filtri",icon:"🌬️",
   notes:"",enabled:true,interval_days:180,last_done_date:"2026-07-01",
   next_due_date:"2026-12-28",lead_days:7,notify_time:"09:00",
   sensor_entity_id:null,status:"upcoming",reason:"date",days_left:5,
   snoozed:false,completed:false,visibility:"private",
   recipients:["famiglia"],recipient_people:people,can_manage:true,
   can_act:true,can_edit:true,can_delete:true,is_recipient:true,
   history:[]},
  {maintenance_id:"m3",name:"BatteriaSensore",category:"batterie",icon:"🔋",
   notes:"",enabled:true,interval_days:null,last_done_date:null,
   next_due_date:null,lead_days:0,notify_time:"09:00",
   sensor_entity_id:"sensor.batt",sensor_operator:"below",
   sensor_threshold:20,sensor_value:null,sensor_name:null,sensor_unit:null,
   sensor_warning:true,status:"check",reason:"sensor",days_left:null,
   snoozed:false,completed:false,visibility:"all",
   recipients:["famiglia"],recipient_people:people,can_manage:true,
   can_act:true,can_edit:true,can_delete:true,is_recipient:true,
   history:[]},
];
panel._edit=null; panel._view="monitor"; panel._tab="maintenance";
out.maintenance=render();
panel._sheet={kind:"maint-snooze",maintenance_id:"m1"};
out.maintSnoozeSheet=render();
panel._sheet=null;
panel._maintEdit={...panel._data.maintenance[0],recipients:["famiglia"]};
out.maintEditor=render();
panel._maintEdit={name:"NomeDigitato",category:"acqua",icon:"🧂",notes:"nota digitata",
  enabled:true,interval_days:"45",last_done_date:"2026-12-01",next_due_date:"",
  lead_days:3,notify_time:"08:30",sensor_entity_id:"",sensor_operator:"below",
  sensor_threshold:"",recipients:["famiglia"],visibility:"private"};
panel._error="scegli un intervallo, una scadenza o un sensore con soglia";
out.maintEditorError=render();
panel._maintEdit=null; panel._error="";
console.log(JSON.stringify(out));
"""


def test_panel_render_states():
    node = shutil.which("node")
    if not node:
        return  # node non disponibile: rendering non verificabile qui
    script = HARNESS + PANEL.read_text() + SCENARIO
    result = subprocess.run(
        [node, "-e", script], capture_output=True, text=True, timeout=30
    )
    assert result.returncode == 0, result.stderr
    out = json.loads(result.stdout.strip().splitlines()[-1])

    today = out["today"]
    # Layout compatto approvato: intestazione una riga, nuovo sotto,
    # destinatari in linea col pallino, pill e azioni affiancate.
    assert today.index("ha-menu-button") < today.index("<h1>Reminder Hub</h1>")
    assert today.index("<h1>Reminder Hub</h1>") < today.index("+ Nuovo promemoria")
    assert 'class="who me"' in today and "· tu" in today
    assert 'class="dot"' in today and 'class="status"' in today
    assert 'class="acts"' in today and 'class="actions"' not in today.split("pv-actions")[0]
    assert "Vitamina D" in today and "✓ Fatto" in today
    assert "Rimanda ▾" in today and "⏭ Salta prossima" in today
    assert "⏸ Pausa…" in today
    assert "PianteInPausa" not in today  # in pausa: fuori da Oggi

    upcoming = out["upcoming"]
    assert "PianteInPausa" in upcoming
    assert "In pausa fino a" in upcoming and "da Giulia" in upcoming
    assert "Riprende" in upcoming and "▶ Riprendi ora" in upcoming
    assert "Cambia periodo" in upcoming
    assert "⏭ Saltata" in upcoming and "↩ Annulla salto" in upcoming
    # Una tantum: niente Salta prossima sulla sua riga, Pausa sì.
    once_row = upcoming.rsplit("UnaTantum", 1)[1].split('class="item')[0]
    assert "Salta prossima" not in once_row and "Pausa…" in once_row

    done = out["done"]
    assert "In pausa fino a" in done and "da Giulia" in done
    assert "Saltata" in done and "da Luca" in done
    assert "Rimandato a" in done

    manage = out["manage"]
    assert 'class="acts"' in manage and ">Modifica</button>" in manage
    assert ">Elimina</button>" in manage and "Destinatari: Famiglia —" in manage
    assert "In pausa fino a" in manage and "Riprende" in manage
    assert "⏭ Saltata" in manage
    assert "pause-open" not in manage and "skip-open" not in manage
    assert 'data-act="resume"' not in manage  # sola lettura

    assert "10 minuti" in out["snoozeSheet"]
    assert "stessa ora dell'occorrenza" in out["snoozeSheet"]
    assert "Saltare questa occorrenza?" in out["skipSheet"]
    assert "La successiva resta" in out["skipSheet"]
    assert "Fino a domani" in out["pauseSheet"]
    assert "Riprende automaticamente" in out["pauseSheet"]
    assert "chiusa come saltata" in out["pauseSheet"]

    editor = out["editor"]
    assert "Rimanda (minuti)" not in editor and "f-snooze" not in editor
    assert "10 minuti / 1 ora / domani, da notifica e pannello" in editor
    assert "Rimanda 10 min" in out["previewActions"]
    assert "Rimanda 1 ora" in out["previewActions"]

    maintenance = out["maintenance"]
    assert "🔧 Manutenzioni" in maintenance
    assert "+ Nuova manutenzione" in maintenance
    assert "SaleAddolcitore" in maintenance and "⚠️ Scaduta" in maintenance
    assert "Livello sale" in maintenance and "10%" in maintenance
    assert "FiltroCappa" in maintenance and "In arrivo · 5 giorni" in maintenance
    assert "BatteriaSensore" in maintenance and "❓ Da controllare" in maintenance
    assert 'data-act="maint-done"' in maintenance
    assert 'data-act="maint-snooze-open"' in maintenance
    assert 'data-act="maint-pause"' in maintenance
    assert "Storico" in maintenance and "da Giulia" in maintenance
    assert "1 settimana" in out["maintSnoozeSheet"]
    maint_editor = out["maintEditor"]
    assert "Modifica manutenzione" in maint_editor
    assert "Categoria" in maint_editor and "Acqua e sale" in maint_editor
    assert "Intervallo (giorni)" in maint_editor
    assert "Preavviso (giorni)" in maint_editor
    assert "Ultima esecuzione" in maint_editor
    assert "Prossima scadenza" in maint_editor
    assert "Sensore con soglia" in maint_editor
    assert "Destinatari notifica" in maint_editor

    # Errore di validazione: form intatto, valori digitati conservati.
    maint_error = out["maintEditorError"]
    assert "scegli un intervallo" in maint_error
    assert 'value="NomeDigitato"' in maint_error
    assert 'value="45"' in maint_error
    assert "nota digitata" in maint_error
    assert 'value="2026-12-01"' in maint_error
