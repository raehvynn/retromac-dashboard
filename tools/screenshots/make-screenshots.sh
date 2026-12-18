#!/usr/bin/env bash
# Rebuild docs/screenshot*.png (list, calendar, hardware, ai, help) from FAKE demo data.
#   PLAYWRIGHT_NODE_MODULES=/path/to/node_modules CHROME_PATH=/path/to/chrome tools/screenshots/make-screenshots.sh
# The hardware tab shows this machine's real sensor readings (no hostname, serial or network IDs).
# For a calm-looking shot, run it when the machine is idle.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$HERE/../.." && pwd)"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

python3 "$HERE/mkdemo.py" "$TMP"
# collect with the demo folders only; a throwaway HOME hides your real config.env
env HOME="$TMP/home" DASH_TASKS="$TMP/tasks.md" DASH_PROJECTS="$TMP/projects" DASH_MONEY="$TMP/money" \
    DASH_MEMORY_DIR="$TMP/memory" DASH_HEALTH="$TMP/health" DASH_ORAGE="$TMP/none.ics" \
    DASH_REVIEWS="$TMP/none" DASH_TRANSCRIPTS="$TMP/transcripts" DASH_CODEX_HOME="$TMP/codex" \
    /usr/bin/python3 "$ROOT/collect.py" > "$TMP/data.json"

# a live hardware sample with some history for the sparklines, shown with the stock fan curve
/usr/bin/python3 - "$ROOT" "$TMP/hw.json" <<'PY'
import json, os, sys, time
sys.path.insert(0, sys.argv[1])
import hardware
hardware.sample()
for _ in range(34):
    time.sleep(0.35)
    s = hardware.sample()
fs = s["fan_settings"]
if fs:   # MacBook (mbpfan)
    fs.update(helper=True, preset="balanced", floor=fs["floor_min"], low_temp=55, high_temp=58, max_temp=78)
if s.get("controls"):   # desktop PC (retromac-hw)
    s["controls"].update(helper=True, service=True)
    s["controls"]["case"]["preset"] = "balanced"
if not os.environ.get("REAL_HW"):
    # Scale the readings to a calm "example" day so the README isn't a bad-day snapshot.
    # (Labels, sensor list, specs and layout are the machine's own.) REAL_HW=1 keeps true values.
    calm = lambda c: round(38 + (c - 38) * 0.42, 1) if c > 38 else c
    for t in s["temps"]:
        if t["group"] in ("cpu", "chipset", "case"):
            t["c"] = calm(t["c"])
    s["cpu_c"] = max(t["c"] for t in s["temps"] if t["group"] == "cpu")
    s["history"]["cpu_c"] = [calm(c) if c else c for c in s["history"]["cpu_c"]]
    if fs:
        for f in s["fans"]:
            f["rpm"] = f["target"] = 3400
            f["manual"] = True
        s["history"]["rpm"] = [3400 + (i % 5) * 60 if r else r for i, r in enumerate(s["history"]["rpm"])]
json.dump(s, open(sys.argv[2], "w"))
PY

node "$HERE/shots.mjs" "$ROOT/dashboard.html" "$TMP/data.json" "$TMP/hw.json" "$ROOT/docs"
