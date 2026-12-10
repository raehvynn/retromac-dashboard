#!/bin/sh
# Installs (or removes) the fan helper that the dashboard's hardware tab calls.
#   ./install-fan-helper.sh            install (asks for your password once, via pkexec)
#   ./install-fan-helper.sh --remove   uninstall; restores the original mbpfan.conf if we changed it
# It copies two files, as root:
#   /usr/local/sbin/retromac-fan                      the helper (read it: fanctl/retromac-fan)
#   /usr/share/polkit-1/actions/org.retromac.fan.policy   lets you, at your own desktop, run only that helper
set -eu
here=$(cd "$(dirname "$0")" && pwd)
if [ "$(id -u)" -ne 0 ]; then
  exec pkexec "$here/install-fan-helper.sh" "$@"
fi
if [ "${1:-}" = "--remove" ]; then
  rm -f /usr/local/sbin/retromac-fan /usr/share/polkit-1/actions/org.retromac.fan.policy
  if [ -f /etc/mbpfan.conf.retromac-orig ]; then
    cp /etc/mbpfan.conf.retromac-orig /etc/mbpfan.conf && /etc/init.d/mbpfan restart || true
    rm -f /etc/mbpfan.conf.retromac-orig
  fi
  echo "fan helper removed"
  exit 0
fi
[ -f /etc/mbpfan.conf ] || { echo "no /etc/mbpfan.conf: this helper needs mbpfan" >&2; exit 1; }
install -o root -g root -m 755 "$here/fanctl/retromac-fan" /usr/local/sbin/retromac-fan
install -o root -g root -m 644 "$here/fanctl/org.retromac.fan.policy" /usr/share/polkit-1/actions/org.retromac.fan.policy
echo "fan helper installed"
