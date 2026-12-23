"""Controlli statici: versioni allineate, niente opzioni visibilità extra."""

import json
from pathlib import Path

ROOT = Path(__file__).parents[1]
PKG = ROOT / "custom_components" / "reminder_hub"


def manifest_version_tag():
    manifest = json.loads((PKG / "manifest.json").read_text())
    return manifest["version"].replace(".", "-")


def test_versions_aligned():
    manifest = json.loads((PKG / "manifest.json").read_text())
    assert list(manifest)[:2] == ["domain", "name"]
    assert manifest["domain"] == "reminder_hub"
    const = (PKG / "const.py").read_text()
    assert f'VERSION = "{manifest["version"]}"' in const
    for js in ("reminder-hub-panel.js", "reminder-hub-card.js"):
        assert f"v{manifest['version']}" in (PKG / "frontend" / js).read_text()
    assert (ROOT / f"RELEASE-{manifest['version']}.md").exists()


def test_no_family_or_selected_visibility():
    for path in PKG.rglob("*"):
        if path.suffix not in (".py", ".js", ".json", ".yaml"):
            continue
        text = path.read_text()
        assert "Utenti scelti" not in text, path
        assert "selected_user_ids" not in text, path
    panel = (PKG / "frontend" / "reminder-hub-panel.js").read_text()
    assert "🔒 Privato" in panel and "🌐 Tutti" in panel
    assert "Elimina dopo invio" in panel and "Elimina dopo Fatto" in panel
    assert "Conserva in Fatti" in panel


def test_no_suggested_object_id_assignment():
    for path in PKG.glob("*.py"):
        assert "self.suggested_object_id =" not in path.read_text(), path


def test_import_service_admin_and_panel_menu():
    init = (PKG / "__init__.py").read_text()
    manager = (PKG / "manager.py").read_text()
    services = (PKG / "services.yaml").read_text()
    panel = (PKG / "frontend" / "reminder-hub-panel.js").read_text()
    assert '"import_reminders"' in init
    assert "SupportsResponse.OPTIONAL" in init
    assert "user.is_admin" in init
    assert "async_import_reminders" in manager
    assert "source_automation" in manager
    assert "import_reminders:" in services
    assert "ha-menu-button" in panel
    assert "hass-toggle-menu" in panel
    assert 'data-act="menu"' in panel
    assert "⌂ Home" not in panel
    assert "home-btn" not in panel


def test_brand_and_translations():
    for name in ("icon.png", "icon@2x.png", "logo.png", "logo@2x.png"):
        assert (PKG / "brand" / name).exists()
    for name in ("en.json", "it.json"):
        json.loads((PKG / "translations" / name).read_text())
    json.loads((PKG / "strings.json").read_text())


def test_no_examples_section():
    panel = (PKG / "frontend" / "reminder-hub-panel.js").read_text()
    assert "Esempi da cui partire" not in panel
    assert "import_example" not in panel
    for path in PKG.rglob("*"):
        if path.suffix in (".py", ".js"):
            assert "import_example" not in path.read_text(), path


def test_no_technical_subtitle_and_define_guards():
    panel = (PKG / "frontend" / "reminder-hub-panel.js").read_text()
    card = (PKG / "frontend" / "reminder-hub-card.js").read_text()
    assert "Promemoria configurati da interfaccia" not in panel
    assert "automazioni sparse" not in panel
    version_tag = manifest_version_tag()
    assert f'const PANEL_TAG = "reminder-hub-panel-{version_tag}";' in panel
    assert "customElements.define(PANEL_TAG, ReminderHubPanel)" in panel
    assert 'if (!customElements.get("reminder-hub-card"))' in card
    assert 'if (!customElements.get("reminder-hub-card-editor"))' in card
    # Selettore card: anteprima attiva (stub {} e render senza dati sicuri).
    assert "preview:true" in card and "preview:false" not in card
    assert "static getStubConfig" in card
    assert "static getConfigElement" in card
    for text in (panel, card):
        for line in text.splitlines():
            if "customElements.define(" in line:
                assert "customElements.get(" in line, line


def test_modal_dropdown_multiple_times():
    panel = (PKG / "frontend" / "reminder-hub-panel.js").read_text()
    websocket = (PKG / "websocket.py").read_text()
    manager = (PKG / "manager.py").read_text()
    assert 'role="dialog"' in panel and 'aria-modal="true"' in panel
    assert "sheet-body" in panel and "sheet-foot" in panel
    assert "data-recipients-toggle" in panel and "menu-list" in panel
    assert "Nessun destinatario" in panel
    assert "Aggiungi orario" in panel and "f-time-input" in panel
    assert "occorrenza separata" in panel
    assert 'vol.Optional("times")' in websocket
    assert "recipient_label" in manager and "device_registry" in manager
    assert "checks" not in panel  # niente più elenco checkbox destinatari


def test_panel_registration_is_versioned_and_replaced():
    const = (PKG / "const.py").read_text()
    init = (PKG / "__init__.py").read_text()
    assert 'PANEL_ELEMENT = f"reminder-hub-panel-{VERSION.replace' in const
    assert "async_remove_panel(hass, PANEL_URL_PATH)" in init
    assert '"module_url": f"{PANEL_URL}?v={VERSION}"' in init
    assert 'add_extra_js_url(hass, f"{CARD_URL}?v={VERSION}")' in init


def test_personal_views_management_and_recipient_visibility():
    panel = (PKG / "frontend" / "reminder-hub-panel.js").read_text()
    card = (PKG / "frontend" / "reminder-hub-card.js").read_text()
    manager = (PKG / "manager.py").read_text()
    websocket = (PKG / "websocket.py").read_text()
    assert 'data-act="manage"' in panel and "⚙️" in panel
    assert '[["today","Oggi"],["upcoming","Prossimi"],["done","Fatti"],["maintenance","🔧 Manutenzioni"]]' in panel
    assert '["all","Tutti"]' not in panel
    assert "is_recipient" in panel and "can_manage" in panel
    assert "Gestione" in panel and "Destinatari" in panel
    assert "Persona riconosciuta automaticamente" in panel
    assert "Servizi avanzati e non personali" in panel
    assert "const main=options.filter(o=>!o.advanced)" in panel
    assert "const other=options.filter(o=>o.advanced)" in panel
    assert "isDoorbellCompanion" in panel
    assert "visible_in_creation:doorbell?false" in panel
    assert "Sempre nascosto nella tendina destinatari" in panel
    assert "Visibile in creazione" in panel
    assert "Membri del gruppo" in panel
    assert "Membri letti dalla configurazione del gruppo" in panel
    assert 'member_source==="configured"' in panel
    assert "Tocca i nomi per aggiungerli o rimuoverli" in panel
    assert panel.index("${controls}") < panel.index("${visibilityControl}")
    assert "o.visible_in_creation||recip.has(o.id)" in panel
    assert "recipient_visibility" in websocket
    assert "async_set_recipient_visibility" in manager
    assert "async_set_recipient_users" in manager
    assert "can_confirm(reminder, user_id, catalog_by_id)" in manager
    assert "trusted_action=trusted" not in manager
    assert "is_recipient" in card and "reminder_hub/list" in card


def test_pause_skip_snooze_render_parity():
    panel = (PKG / "frontend" / "reminder-hub-panel.js").read_text()
    card = (PKG / "frontend" / "reminder-hub-card.js").read_text()
    manager = (PKG / "manager.py").read_text()
    websocket = (PKG / "websocket.py").read_text()
    services = (PKG / "services.yaml").read_text()
    # Rimanda a scelta, editor senza minuti.
    assert "Rimanda ▾" in panel and "10 minuti" in panel
    assert "stessa ora dell'occorrenza" in panel
    assert "Rimanda (minuti)" not in panel and "f-snooze" not in panel
    assert "snooze_minutes" not in panel
    assert "10 minuti / 1 ora / domani, da notifica e pannello" in panel
    # Notifica: Fatto / +10 / +1 ora.
    assert '"Rimanda 10 min"' in manager and '"Rimanda 1 ora"' in manager
    assert "ACTION_SNOOZE_10_PREFIX" in manager
    assert "ACTION_SNOOZE_60_PREFIX" in manager
    # Salta prossima con conferma, annulla salto, nascosto una tantum.
    assert "⏭ Salta prossima" in panel and "Saltare questa occorrenza?" in panel
    assert "La successiva resta" in panel and "↩ Annulla salto" in panel
    assert 'r.recurrence!=="once"' in panel
    # Pausa preset/data inclusa, ripresa, fuori da Oggi.
    for label in ("Fino a domani", "3 giorni", "1 settimana", "Scegli data…",
                  "In pausa fino al (incluso)", "Riprende automaticamente",
                  "▶ Riprendi ora", "Cambia periodo", "⏸ Pausa…"):
        assert label in panel, label
    assert "if(r.is_paused) return false" in panel  # fuori da Oggi
    assert "chiusa come saltata" in panel
    # Toast annulla rimando.
    assert 'data-act="unsnooze"' in panel and "Rimandato a" in panel
    # Gestione sola lettura: chip presenti, azioni solo nelle viste personali.
    assert "In pausa fino a" in panel and "paused_by_name" in panel
    manage_block = panel.split('} else if(this._view==="manage"){')[1].split(
        '} else if(this._tab==="done"){')[0]
    assert "pause-open" not in manage_block
    assert "skip-open" not in manage_block
    assert "data-act=\"resume\"" not in manage_block
    # Storico con chi.
    assert "by_name" in panel and "In pausa fino a" in panel
    # Permessi server-side su tutte le azioni nuove.
    for method in ("async_skip_next", "async_unskip", "async_pause",
                   "async_resume", "async_unsnooze"):
        assert method in manager, method
    assert "can_confirm(reminder, user_id, catalog_by_id)" in manager
    for command in ('"skip_next"', '"pause"', '"resume"', '"unskip"',
                    '"unsnooze"'):
        assert command in websocket, command
    for service in ("skip_next:", "pause:", "resume:"):
        assert service in services, service
    # Card Home: pausa/saltata non prossimo né da fare.
    assert "!r.is_paused" in card and "skipped_next" in card


def test_compact_panel_and_notifications_card():
    panel = (PKG / "frontend" / "reminder-hub-panel.js").read_text()
    card = (PKG / "frontend" / "reminder-hub-card.js").read_text()
    # Icona 38px, destinatari in linea, pill/azioni affiancate, niente
    # pulsanti promemoria a tutta larghezza.
    assert ".icon{width:38px;height:38px" in panel
    assert "_peopleInline" in panel and 'class="who' in panel
    assert ".status{display:flex" in panel and ".acts{display:flex" in panel
    assert ".actions .main{flex:1" not in panel
    assert ".actions2" not in panel and "topbar" not in panel
    assert "+ Nuovo promemoria" in panel
    assert ".ic{width:38px;height:38px" in card
    assert "flex:1}" not in card.split("ReminderHubNotificationsCard")[1]


def test_maintenance_section_wiring():
    panel = (PKG / "frontend" / "reminder-hub-panel.js").read_text()
    manager = (PKG / "manager.py").read_text()
    websocket = (PKG / "websocket.py").read_text()
    services = (PKG / "services.yaml").read_text()
    assert (PKG / "maintenance.py").exists()
    assert "+ Nuova manutenzione" in panel
    assert "Scaduta" in panel and "In arrivo" in panel
    assert "Da controllare" in panel and "✓ Ok" in panel
    assert "Sensore con soglia" in panel and "Cerca sensore" in panel
    assert "Preavviso (giorni)" in panel and "Ultima esecuzione" in panel
    assert "Prossima scadenza" in panel and "Storico" in panel
    # Form intatto su errore: bozza sincronizzata prima di ogni render.
    assert "_syncMaintDraft" in panel and "_collectMaintenance" in panel
    for command in ('"maintenance_save"', '"maintenance_delete"',
                    '"maintenance_done"', '"maintenance_snooze"',
                    '"maintenance_pause"', '"maintenance_resume"'):
        assert command in websocket, command
    # Tutti i comandi passano dal wrapper async_response esistente.
    assert "websocket_api.async_response(handler)" in websocket
    for method in ("async_maintenance_save", "async_maintenance_done",
                   "async_maintenance_snooze", "async_maintenance_pause",
                   "async_maintenance_resume", "migrate_maintenance_store"):
        assert method in manager, method
    for service in ("maintenance_done:", "maintenance_snooze:",
                    "maintenance_pause:", "maintenance_resume:"):
        assert service in services, service
