#!/usr/bin/env python3
"""Self-heal for a frozen window. Stdlib only.

The window runs WebKit, and WebKit can occasionally wedge (its IPC thread spins and the main
loop never answers again). dashboard.py ticks `Watchdog.on_beat` from the GTK main loop; a
plain thread checks that the ticks keep coming. If the main loop is silent for `limit` seconds
the dashboard is relaunched: WebKit's helper processes are killed, this process exits (which
frees the single-instance lock) and a fresh launch.sh starts a few seconds later.

DASH_HANG_SECONDS sets the limit (default 60, minimum 20, 0 = off).
"""
import os
import signal
import subprocess
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
CHECK_EVERY = 10   # seconds between checks
MIN_LIMIT = 20


def limit_from(value, default=60.0):
    """Parse DASH_HANG_SECONDS: 0 = off, otherwise at least MIN_LIMIT."""
    try:
        v = float(value)
    except (TypeError, ValueError):
        return default
    return 0.0 if v <= 0 else max(float(MIN_LIMIT), v)


def hung(last_beat, now, limit):
    return limit > 0 and (now - last_beat) > limit


def log(msg):
    print(time.strftime("%H:%M:%S"), msg, flush=True)


HZ = os.sysconf("SC_CLK_TCK") if hasattr(os, "sysconf") else 100


def thread_snapshot(task_dir="/proc/self/task"):
    """{tid: {comm, state, ticks, ip}} for every thread of this process. `ticks` is CPU time
    used so far (user+system); `ip` is the instruction pointer when the kernel shows it."""
    out = {}
    try:
        tids = os.listdir(task_dir)
    except OSError:
        return out
    for tid in tids:
        try:
            with open("%s/%s/stat" % (task_dir, tid), encoding="utf-8", errors="replace") as f:
                stat = f.read()
            rest = stat.rsplit(")", 1)[1].split()      # rest[0] = state, rest[11]/[12] = utime/stime
            comm = stat.split("(", 1)[1].rsplit(")", 1)[0]
            out[tid] = {"comm": comm, "state": rest[0], "ticks": int(rest[11]) + int(rest[12]),
                        "ip": int(rest[27]) if len(rest) > 27 else 0}
        except (OSError, ValueError, IndexError):
            continue
    return out


def lib_for_ip(ip, maps_text):
    """Name of the file mapped at address `ip` (which library a thread is running in), or ''."""
    for ln in maps_text.splitlines():
        parts = ln.split(None, 5)
        if len(parts) < 6:
            continue
        try:
            lo, hi = (int(x, 16) for x in parts[0].split("-"))
        except ValueError:
            continue
        if lo <= ip < hi:
            return parts[5].strip()
    return ""


def spin_report(prev, cur, seconds, maps_text=""):
    """Lines describing threads that burned most of a CPU between two snapshots."""
    lines = []
    for tid, now in cur.items():
        before = prev.get(tid)
        if not before or seconds <= 0:
            continue
        busy = (now["ticks"] - before["ticks"]) / float(HZ) / seconds
        if busy >= 0.5:
            where = lib_for_ip(now["ip"], maps_text) if now["ip"] else ""
            lines.append("  thread %s (%s) state=%s cpu=%d%%%s" % (
                tid, now["comm"], now["state"], busy * 100, " in " + where if where else ""))
    return lines


def child_pids(pid=None, proc="/proc"):
    """Direct children of `pid` (WebKit's helper processes), read from /proc."""
    pid = pid or os.getpid()
    out = []
    try:
        names = os.listdir(proc)
    except OSError:
        return out
    for n in names:
        if not n.isdigit():
            continue
        try:
            with open("%s/%s/stat" % (proc, n), encoding="utf-8", errors="replace") as f:
                stat = f.read()
            # "pid (comm) S ppid ...": comm may contain spaces/parens, so split after the last ")"
            ppid = int(stat.rsplit(")", 1)[1].split()[1])
        except (OSError, ValueError, IndexError):
            continue
        if ppid == pid:
            out.append(int(n))
    return out


def relaunch_later(launch=None, delay=3):
    """Start a fresh dashboard in `delay` seconds, detached from this process."""
    launch = launch or os.path.join(HERE, "launch.sh")
    env = dict(os.environ, DASH_DELAY="0")
    return subprocess.Popen(["/bin/sh", "-c", 'sleep "$1"; exec "$2"', "sh", str(delay), launch],
                            env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL, start_new_session=True, close_fds=True)


class Watchdog:
    def __init__(self, limit):
        self.limit = limit
        self.beat = time.monotonic()
        self._snap = (time.monotonic(), {})

    def on_beat(self):
        """Called by a GLib timeout on the main loop; returning True keeps the timer."""
        self.beat = time.monotonic()
        return True

    def start(self):
        if self.limit > 0:
            threading.Thread(target=self._run, daemon=True, name="watchdog").start()

    def _run(self):
        while True:
            time.sleep(CHECK_EVERY)
            now = time.monotonic()
            cur = thread_snapshot()
            prev_t, prev = self._snap
            self._snap = (now, cur)
            if hung(self.beat, now, self.limit):
                log("watchdog: window did not respond for %d s, restarting the dashboard" % self.limit)
                try:    # evidence for the next bug report: which thread was spinning, and where
                    with open("/proc/self/maps", encoding="utf-8", errors="replace") as f:
                        maps = f.read()
                    for ln in spin_report(prev, cur, now - prev_t, maps) or ["  no thread was busy"]:
                        log(ln)
                    log("  threads: " + ", ".join("%s:%s:%s" % (t, v["comm"], v["state"]) for t, v in sorted(cur.items())))
                except Exception as e:
                    log("  (report failed: %s)" % e)
                for pid in child_pids():
                    try:
                        os.kill(pid, signal.SIGKILL)
                    except OSError:
                        pass
                relaunch_later()
                os._exit(70)
