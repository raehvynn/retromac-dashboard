#!/usr/bin/env bash
# Start the todolist dashboard the way the conky startup does: wait for the
# XFCE desktop, give the wallpaper a head start, then open the window.
#
#   launch.sh [dashboard.py options]     e.g.  launch.sh --monitor LVDS-1
#   DASH_DELAY=0 launch.sh               skip the startup delay (testing)
set -u

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
LOG="$HOME/.cache/retromac-todolist-dashboard.log"
mkdir -p "$(dirname "$LOG")"

# Need a display. Autostart sets it; a bare ssh shell may not.
export DISPLAY="${DISPLAY:-:0.0}"

if [ "${XDG_CURRENT_DESKTOP:-}" = "XFCE" ]; then
    # wait up to 60 s for the XFCE desktop to be up
    tries=0
    while ! pidof xfdesktop >/dev/null 2>&1 && [ "$tries" -lt 60 ]; do
        sleep 1
        tries=$((tries + 1))
    done
fi

sleep "${DASH_DELAY:-20}"

# System python: it has the GTK/WebKit bindings (uv/nvm pythons on PATH do not).
PY=/usr/bin/python3
[ -x "$PY" ] || PY=python3

# keep the previous run's log: it is the evidence if the window froze or crashed
[ -f "$LOG" ] && mv -f "$LOG" "$LOG.prev"

exec "$PY" -I "$HERE/dashboard.py" "$@" >"$LOG" 2>&1
