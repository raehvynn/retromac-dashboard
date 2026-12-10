import os
import subprocess
import sys
import tempfile
import textwrap
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
import watchdog  # noqa: E402


class Pure(unittest.TestCase):
    def test_hung(self):
        self.assertFalse(watchdog.hung(100, 150, 60))
        self.assertTrue(watchdog.hung(100, 161, 60))
        self.assertFalse(watchdog.hung(0, 10 ** 9, 0))          # 0 = off

    def test_limit_from(self):
        self.assertEqual(watchdog.limit_from("60"), 60.0)
        self.assertEqual(watchdog.limit_from("5"), 20.0)         # never below the minimum
        self.assertEqual(watchdog.limit_from("0"), 0.0)
        self.assertEqual(watchdog.limit_from("nope"), 60.0)
        self.assertEqual(watchdog.limit_from(None), 60.0)

    def test_child_pids(self):
        p = subprocess.Popen(["sleep", "5"])
        try:
            self.assertIn(p.pid, watchdog.child_pids(os.getpid()))
            self.assertNotIn(os.getpid(), watchdog.child_pids(os.getpid()))
        finally:
            p.kill()
            p.wait()

    def test_beat_resets_clock(self):
        w = watchdog.Watchdog(30)
        w.beat -= 100
        self.assertTrue(watchdog.hung(w.beat, watchdog.time.monotonic(), 30))
        self.assertTrue(w.on_beat())
        self.assertFalse(watchdog.hung(w.beat, watchdog.time.monotonic(), 30))


class Report(unittest.TestCase):
    def test_snapshot_sees_this_thread(self):
        snap = watchdog.thread_snapshot()
        self.assertIn(str(os.getpid()), snap)
        me = snap[str(os.getpid())]
        self.assertIn(me["state"], "RSD")
        self.assertGreaterEqual(me["ticks"], 0)

    def test_lib_for_ip(self):
        maps = ("7f00-7f80 r-xp 00000000 08:01 1 /usr/lib/libfoo.so\n"
                "7f80-8000 r--p 00000000 08:01 2 /usr/lib/libbar.so.1\n")
        self.assertEqual(watchdog.lib_for_ip(0x7f10, maps), "/usr/lib/libfoo.so")
        self.assertEqual(watchdog.lib_for_ip(0x7f90, maps), "/usr/lib/libbar.so.1")
        self.assertEqual(watchdog.lib_for_ip(0x9000, maps), "")
        self.assertEqual(watchdog.lib_for_ip(1, "garbage\n"), "")

    def test_spin_report_flags_only_busy_threads(self):
        hz = watchdog.HZ
        prev = {"1": {"comm": "main", "state": "S", "ticks": 0, "ip": 0},
                "2": {"comm": "spin", "state": "R", "ticks": 0, "ip": 0x7f10}}
        cur = {"1": {"comm": "main", "state": "S", "ticks": 1, "ip": 0},
               "2": {"comm": "spin", "state": "R", "ticks": 9 * hz, "ip": 0x7f10}}
        lines = watchdog.spin_report(prev, cur, 10, "7f00-7f80 r-xp 0 08:01 1 /usr/lib/libfoo.so\n")
        self.assertEqual(len(lines), 1)
        self.assertIn("(spin)", lines[0])
        self.assertIn("libfoo.so", lines[0])
        self.assertIn("90%", lines[0])


class RealHang(unittest.TestCase):
    """A process whose 'main loop' never beats must kill its helper, relaunch and exit 70."""

    def test_silent_main_loop_relaunches(self):
        d = tempfile.mkdtemp()
        stub = os.path.join(d, "launch.sh")
        marker = os.path.join(d, "relaunched")
        with open(stub, "w") as f:
            f.write('#!/bin/sh\necho "$DASH_DELAY" > "%s"\n' % marker)
        os.chmod(stub, 0o755)
        code = textwrap.dedent("""
            import os, subprocess, sys, time
            sys.path.insert(0, %r)
            import watchdog
            watchdog.CHECK_EVERY = 0.2
            orig = watchdog.relaunch_later
            watchdog.relaunch_later = lambda: orig(%r, 0)
            helper = subprocess.Popen(["sleep", "60"])
            open(%r, "w").write(str(helper.pid))
            w = watchdog.Watchdog(0.5)        # beats are never sent: the 'main loop' is frozen
            w.start()
            time.sleep(10)
            sys.exit(0)                        # only reached if the watchdog did NOT fire
        """) % (HERE, stub, os.path.join(d, "helper.pid"))
        r = subprocess.run([sys.executable, "-I", "-c", code], timeout=30, capture_output=True, text=True)
        self.assertEqual(r.returncode, 70, r.stderr)
        self.assertIn("watchdog: window did not respond", r.stdout)
        self.assertIn("threads:", r.stdout)                                # the evidence report was written
        for _ in range(40):                    # the relaunch runs detached, give it a moment
            if os.path.exists(marker):
                break
            watchdog.time.sleep(0.1)
        self.assertEqual(open(marker).read().strip(), "0")                 # DASH_DELAY=0 passed on
        helper_pid = int(open(os.path.join(d, "helper.pid")).read())
        self.assertFalse(os.path.exists("/proc/%d" % helper_pid) and
                         open("/proc/%d/stat" % helper_pid).read().split(")")[1].split()[0] != "Z",
                         "helper process should have been killed")


if __name__ == "__main__":
    unittest.main()
