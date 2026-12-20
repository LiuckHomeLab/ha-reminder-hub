"""Controlli statici: versioni allineate, niente opzioni visibilità extra."""

import json
from pathlib import Path

ROOT = Path(__file__).parents[1]
PKG = ROOT / "custom_components" / "reminder_hub"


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


def test_brand_and_translations():
    for name in ("icon.png", "icon@2x.png", "logo.png", "logo@2x.png"):
        assert (PKG / "brand" / name).exists()
    for name in ("en.json", "it.json"):
        json.loads((PKG / "translations" / name).read_text())
    json.loads((PKG / "strings.json").read_text())
