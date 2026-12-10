#!/usr/bin/env bash
# Restart the dashboard window safely. Handles a frozen one too (SIGTERM is ignored when WebKit wedges).
#   tools/restart-dashboard.sh
# Careful when scripting this yourself: `pkill -f dashboard.py` matches your own shell's command line
# and kills it. This anchors the pattern and kills by PID.
set -u
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
pat='^/usr/bin/python3 -I .*/dashboard\.py$'
pids=$(pgrep -f "$pat" || true)
if [ -n "$pids" ]; then
  kill $pids 2>/dev/null
  for _ in 1 2 3 4 5 6; do pgrep -f "$pat" >/dev/null || break; sleep 0.5; done
  if pgrep -f "$pat" >/dev/null; then
    echo "did not exit on SIGTERM (frozen?): sending SIGKILL"
    kill -9 $(pgrep -f "$pat") 2>/dev/null
    sleep 1
  fi
fi
DASH_DELAY=0 setsid -f "$HERE/launch.sh" >/dev/null 2>&1
sleep 8
if pgrep -f "$pat" >/dev/null; then echo "dashboard running (pid $(pgrep -f "$pat" | head -1))"; else echo "not running: see ~/.cache/retromac-todolist-dashboard.log"; exit 1; fi
