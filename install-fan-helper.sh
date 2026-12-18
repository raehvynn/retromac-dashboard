#!/bin/sh
# Installs (or removes) the root helper that the dashboard's hardware tab calls.
#   ./install-fan-helper.sh            install (asks for your password once, via pkexec)
#   ./install-fan-helper.sh --remove   uninstall
# It picks the machine type by itself:
#   MacBook (mbpfan present): fan presets and a minimum speed, through mbpfan.
#     /usr/local/sbin/retromac-fan                          the helper (read it: fanctl/retromac-fan)
#     /usr/share/polkit-1/actions/org.retromac.fan.policy   lets you, at your own desktop, run only that helper
#     --remove restores the original mbpfan.conf if we changed it.
#   Desktop PC (anything else): case and graphics fan curves, graphics power limit, CPU governor and boost.
#     /usr/local/sbin/retromac-hw                           the helper and fan service (read it: fanctl/retromac-hw)
#     /etc/init.d/retromac-hw                               starts the fan service at boot
#     /usr/share/polkit-1/actions/org.retromac.hw.policy    lets you, at your own desktop, run only that helper
#     /etc/retromac-hw.conf                                 your saved settings (starts empty: nothing changes until you pick)
#     It also loads nct6775 (motherboard fan and temperature sensors) now and at boot, via /etc/modules.
#     --remove stops the service (the graphics fan goes back to the card's own curve) and deletes all of the above.
set -eu
here=$(cd "$(dirname "$0")" && pwd)
if [ "$(id -u)" -ne 0 ]; then
  exec pkexec "$here/install-fan-helper.sh" "$@"
fi
MARK="# retromac-dashboard: motherboard sensors"

remove_pc() {
  [ -x /etc/init.d/retromac-hw ] && /etc/init.d/retromac-hw stop || true
  command -v update-rc.d >/dev/null && update-rc.d -f retromac-hw remove >/dev/null 2>&1 || true
  rm -f /etc/init.d/retromac-hw /usr/local/sbin/retromac-hw /usr/share/polkit-1/actions/org.retromac.hw.policy /etc/retromac-hw.conf
  if grep -qF "$MARK" /etc/modules 2>/dev/null; then
    sed -i "/$MARK/{N;d}" /etc/modules
  fi
}

if [ "${1:-}" = "--remove" ]; then
  rm -f /usr/local/sbin/retromac-fan /usr/share/polkit-1/actions/org.retromac.fan.policy
  if [ -f /etc/mbpfan.conf.retromac-orig ]; then
    cp /etc/mbpfan.conf.retromac-orig /etc/mbpfan.conf && /etc/init.d/mbpfan restart || true
    rm -f /etc/mbpfan.conf.retromac-orig
  fi
  remove_pc
  echo "hardware helper removed"
  exit 0
fi

if [ -f /etc/mbpfan.conf ]; then
  install -o root -g root -m 755 "$here/fanctl/retromac-fan" /usr/local/sbin/retromac-fan
  install -o root -g root -m 644 "$here/fanctl/org.retromac.fan.policy" /usr/share/polkit-1/actions/org.retromac.fan.policy
  echo "fan helper installed (mbpfan)"
  exit 0
fi

install -o root -g root -m 755 "$here/fanctl/retromac-hw" /usr/local/sbin/retromac-hw
install -o root -g root -m 755 "$here/fanctl/retromac-hw.init" /etc/init.d/retromac-hw
install -o root -g root -m 644 "$here/fanctl/org.retromac.hw.policy" /usr/share/polkit-1/actions/org.retromac.hw.policy
if [ ! -f /etc/retromac-hw.conf ]; then
  printf '# Written by retromac-hw (the dashboard'"'"'s hardware tab). Absent keys are left alone.\n' > /etc/retromac-hw.conf
  chmod 644 /etc/retromac-hw.conf
fi
if modprobe nct6775 2>/dev/null; then
  grep -qF "$MARK" /etc/modules || printf '%s\nnct6775\n' "$MARK" >> /etc/modules
else
  echo "note: nct6775 did not load; motherboard fans will not show (the rest works)"
fi
command -v update-rc.d >/dev/null && update-rc.d retromac-hw defaults >/dev/null 2>&1 || true
/etc/init.d/retromac-hw restart
echo "hardware helper and fan service installed"
