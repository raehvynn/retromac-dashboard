import os
import re
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class NoWebKitSignals(unittest.TestCase):
    """JavaScriptCore pauses threads for garbage collection with SIGUSR1. A GLib/Python handler on that
    signal swallows the pause request, the collector spins forever and the window freezes (found
    2026-12-09, see HANDOFF.md). Keep SIGUSR1 and SIGUSR2 out of the dashboard entirely."""

    def test_dashboard_does_not_handle_usr_signals(self):
        for name in ("dashboard.py", "sync.py", "weekly.py", "collect.py", "watchdog.py", "hardware.py"):
            with open(os.path.join(HERE, name), encoding="utf-8") as f:
                code = "\n".join(ln for ln in f.read().splitlines() if not ln.lstrip().startswith("#"))
            code = re.sub(r'"""[\s\S]*?"""', "", code)      # docstrings may explain the rule
            self.assertNotRegex(code, r"SIGUSR[12]", name)
            self.assertNotRegex(code, r"signal\.(signal|SIGUSR)", name + ": use GLib.unix_signal_add with SIGHUP/SIGTERM/SIGINT")

    def test_refresh_signal_is_sighup(self):
        with open(os.path.join(HERE, "dashboard.py"), encoding="utf-8") as f:
            self.assertIn("signal.SIGHUP", f.read())


if __name__ == "__main__":
    unittest.main()
