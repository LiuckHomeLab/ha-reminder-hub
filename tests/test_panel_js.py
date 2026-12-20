"""Test helper JS del pannello (anteprime pausa/rimanda) via node.

Estrae le funzioni pure prima della classe pannello e le esercita:
ripresa dopo pausa con ricorrenze non giornaliere e rimanda domani.
"""

import json
import shutil
import subprocess
from pathlib import Path


ROOT = Path(__file__).parents[1]
PANEL = ROOT / "custom_components" / "reminder_hub" / "frontend" / "reminder-hub-panel.js"


def test_panel_preview_helpers():
    node = shutil.which("node")
    if not node:
        return  # node non disponibile: anteprime non verificabili qui
    source = PANEL.read_text()
    helpers = source.split("class ReminderHubPanel")[0]
    script = helpers + """
const out = {};
const local = (d) => d ? `${isoDateOf(d)} ${String(d.getHours()).padStart(2,"0")}:${String(d.getMinutes()).padStart(2,"0")}` : null;
const daily = {recurrence:"daily", times:["07:00","18:30"], enabled:true};
out.resumeDaily = local(pauseResumeAt(daily, "2026-12-27"));
const weekdays = {recurrence:"weekdays", days:[0,2,4], times:["19:00"], enabled:true};
// Pausa fino a domenica 27/12/2026: ripresa lunedì 28 alle 19:00.
out.resumeWeekdays = local(pauseResumeAt(weekdays, "2026-12-27"));
const interval = {recurrence:"interval", interval_days:2,
  start_date:"2026-12-20", times:["09:00"], enabled:true};
out.resumeInterval = local(pauseResumeAt(interval, "2026-12-21"));
const once = {recurrence:"once", once_date:"2026-12-25",
  times:["10:00"], enabled:true};
out.resumeOnceInPause = local(pauseResumeAt(once, "2026-12-27"));
const occ = {scheduled_at:"2026-12-20T18:30:00"};
const now = new Date("2026-12-20T21:38:00");
out.snooze10 = local(snoozeWhen("10m", occ, now));
out.snoozeTomorrow = local(snoozeWhen("tomorrow", occ, now));
console.log(JSON.stringify(out));
"""
    result = subprocess.run(
        [node, "-e", script], capture_output=True, text=True, timeout=30
    )
    assert result.returncode == 0, result.stderr
    out = json.loads(result.stdout.strip().splitlines()[-1])
    # Data inclusa 27/12, ripresa giorno dopo alla prima occorrenza.
    assert out["resumeDaily"] == "2026-12-28 07:00"
    assert out["resumeWeekdays"] == "2026-12-28 19:00"
    assert out["resumeInterval"] == "2026-12-22 09:00"
    assert out["resumeOnceInPause"] is None
    assert out["snooze10"] == "2026-12-20 21:48"
    assert out["snoozeTomorrow"] == "2026-12-21 18:30"
