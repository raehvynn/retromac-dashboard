#!/usr/bin/env bash
# Watch one process; when a thread spins (>80% CPU in two 3 s samples) write where it is stuck.
#   freeze_monitor.sh <pid> <report-file>
# Run the dashboard with DASH_HANG_SECONDS=0 (watchdog off) so the frozen window stays alive to inspect.
# Needs strace. Writes: which thread, its state, a short strace of it and of the main thread.
set -u
pid="$1"; out="$2"; : > "$out"; hz=$(getconf CLK_TCK); hits=0
declare -A a
while kill -0 "$pid" 2>/dev/null; do
  for t in /proc/$pid/task/*; do a[$(basename "$t")]=$(awk '{print $14+$15}' "$t/stat" 2>/dev/null); done
  sleep 3
  spin=""
  for t in /proc/$pid/task/*; do
    tid=$(basename "$t"); b=$(awk '{print $14+$15}' "$t/stat" 2>/dev/null)
    [ $(( ${b:-0} - ${a[$tid]:-0} )) -gt $(( hz * 3 * 8 / 10 )) ] && spin="$spin $tid"
  done
  if [ -n "$spin" ]; then hits=$((hits + 1)); else hits=0; fi
  if [ "$hits" -ge 2 ]; then
    {
      echo "FROZEN detected $(date +%H:%M:%S), spinning threads:$spin"
      for tid in $spin; do
        echo "--- thread $tid comm=$(cat /proc/$pid/task/$tid/comm) nice=$(awk '{print $19}' /proc/$pid/task/$tid/stat)"
        timeout 2 strace -p "$tid" 2>&1 | head -12
      done
      echo "--- main thread"; timeout 2 strace -p "$pid" 2>&1 | head -6
    } >> "$out" 2>&1
    exit 0
  fi
done
echo "process exited without freezing" >> "$out"
