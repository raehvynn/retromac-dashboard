#!/usr/bin/env bash
# Install (or remove) the XFCE login autostart entry for the dashboard.
#
#   install-autostart.sh            write ~/.config/autostart/retromac-todolist-dashboard.desktop
#   install-autostart.sh --remove   delete it again
#   install-autostart.sh --status   say whether it is installed
#   install-autostart.sh --claude on|off
#                                   sync + weekly reviews through Claude Code (asked on first install)
#   install-autostart.sh --bill-memory on|off
#                                   bill reminders in Claude's memory (asked on first install)
#
# .desktop Exec= lines cannot expand ~ or $HOME, so the absolute path of
# launch.sh is written at install time. Re-run this if the folder moves.
set -eu

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DIR="$HOME/.config/autostart"
FILE="$DIR/retromac-todolist-dashboard.desktop"

CONF="$HOME/.config/retromac-dashboard/config.env"

get_setting() { [ -f "$CONF" ] && sed -n "s/^$1=//p" "$CONF" | tail -1; }

set_setting() {
    mkdir -p "$(dirname "$CONF")"
    touch "$CONF"
    if grep -q "^$1=" "$CONF"; then
        sed -i "s/^$1=.*/$1=$2/" "$CONF"
    else
        printf '%s=%s\n' "$1" "$2" >>"$CONF"
    fi
}

# Questions for a new install. Only asked once (the answer is kept in $CONF),
# and only when someone is at the keyboard.
ask_settings() {
    if [ -z "$(get_setting DASH_CLAUDE)" ] && [ -t 0 ]; then
        echo
        echo "Claude features: the sync button (ticks finished tasks, adds new ones) and the"
        echo "weekly review use Claude Code (the 'claude' command). They send your recent git"
        echo "commits, changed Claude memory notes, prompts you typed into Claude Code and"
        echo "your task list to Claude, and they use your Claude plan's tokens."
        printf "Turn Claude features on? [y/N] "
        read -r ans || ans=""
        case "$ans" in
            y|Y|yes|YES) set_setting DASH_CLAUDE 1; echo "  on (change later: $0 --claude off)" ;;
            *)           set_setting DASH_CLAUDE 0; echo "  off (change later: $0 --claude on)" ;;
        esac
    fi
    if [ -z "$(get_setting DASH_BILL_MEMORY)" ] && [ -t 0 ]; then
        echo
        echo "Bill reminders: the dashboard can keep a small 'upcoming bills' note in"
        echo "Claude's memory so Claude reminds you before things are due. It holds only"
        echo "each bill's name, amount and due date (no account numbers, notes or files)."
        printf "Turn bill reminders on? [y/N] "
        read -r ans || ans=""
        case "$ans" in
            y|Y|yes|YES) set_setting DASH_BILL_MEMORY 1; echo "  on (change later: $0 --bill-memory off)" ;;
            *)           set_setting DASH_BILL_MEMORY 0; echo "  off (change later: $0 --bill-memory on)" ;;
        esac
    fi
}

case "${1:-install}" in
    install|--install)
        [ -x "$HERE/launch.sh" ] || chmod +x "$HERE/launch.sh"
        mkdir -p "$DIR"
        cat >"$FILE" <<EOF
[Desktop Entry]
Type=Application
Name=RetroMac Dashboard
Comment=Terminal-style task and project overview in the corner of the screen
Exec=$HERE/launch.sh
Terminal=false
X-GNOME-Autostart-enabled=true
EOF
        echo "installed: $FILE"
        echo "  starts at login after xfdesktop is up plus a ~20 s delay"
        echo "  undo with: $0 --remove"
        ask_settings
        ;;
    claude|--claude)
        case "${2:-}" in
            on|yes|1)  set_setting DASH_CLAUDE 1 ;;
            off|no|0)  set_setting DASH_CLAUDE 0 ;;
            *) echo "usage: $0 --claude on|off" >&2; exit 2 ;;
        esac
        echo "DASH_CLAUDE=$(get_setting DASH_CLAUDE) in $CONF (applies at the next sync check)"
        ;;
    bill-memory|--bill-memory)
        case "${2:-}" in
            on|yes|1)  set_setting DASH_BILL_MEMORY 1 ;;
            off|no|0)  set_setting DASH_BILL_MEMORY 0 ;;
            *) echo "usage: $0 --bill-memory on|off" >&2; exit 2 ;;
        esac
        echo "DASH_BILL_MEMORY=$(get_setting DASH_BILL_MEMORY) in $CONF (applies at the next refresh)"
        ;;
    remove|--remove)
        if [ -e "$FILE" ]; then
            rm -- "$FILE"
            echo "removed: $FILE"
        else
            echo "not installed (nothing to remove)"
        fi
        ;;
    status|--status)
        if [ -e "$FILE" ]; then
            echo "installed: $FILE"
            grep '^Exec=' "$FILE"
        else
            echo "not installed"
        fi
        ;;
    *)
        echo "usage: $0 [--install|--remove|--status|--claude on|off|--bill-memory on|off]" >&2
        exit 2
        ;;
esac
