#!/usr/bin/env python3
"""retromac todolist-dashboard: an always-on, terminal-style corner window.

GTK3 window + WebKit2 page (dashboard.html). collect.py gathers the data
every 60 s in a worker thread and the result is pushed into the page.

Clicks on task boxes / delete go to taskedit.py. The "sync" button (and an
automatic run every DASH_SYNC_HOURS, default 4, 0 = off) runs sync.py.
Once a week is over, weekly.py writes its review (DASH_REVIEWS). Sync and the
weekly review call Claude Code, so both stay off unless DASH_CLAUDE=1.

Options:
  --monitor NAME   force a monitor (default: DASH_PREFERRED, else the biggest screen)
  --refresh N      seconds between refreshes (default 60)

Signals:
  HUP   refresh now      TERM/INT  quit   (never USR1/USR2: WebKit uses them, see HANDOFF.md)
"""
import argparse
import datetime as dt
import fcntl
import json
import os
import signal
import subprocess
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import config  # noqa: E402

# Software rendering (the default) keeps the HD 3000 (and its thermals) out of it, and
# avoids the black-background bug WebKit compositing has on transparent windows.
# DASH_GPU=1 turns the GPU on: with WebKitGTK 2.54 on an RX 5700, software rendering blanked
# the window on every small repaint (hovering), and only full GPU compositing fixed it.
GPU = config.on("DASH_GPU")
if not GPU:
    os.environ.setdefault("WEBKIT_DISABLE_COMPOSITING_MODE", "1")

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("WebKit2", "4.1")
from gi.repository import Gdk, GLib, Gtk, WebKit2  # noqa: E402

import billmemory  # noqa: E402
import collect  # noqa: E402
import hardware  # noqa: E402
import meds  # noqa: E402
import placement  # noqa: E402
import sync  # noqa: E402
import taskedit  # noqa: E402
import taskpair  # noqa: E402
import watchdog  # noqa: E402
import weekly  # noqa: E402

HOME = os.path.expanduser("~")
PAGE = os.path.join(HERE, "dashboard.html")
LOCK = os.path.join(HOME, ".cache", "retromac-todolist-dashboard.lock")

PREFERRED = config.get("DASH_PREFERRED", "")  # monitor name, e.g. HDMI-1; empty = the biggest screen
SYNC_HOURS = float(config.get("DASH_SYNC_HOURS", "4"))
# While the hardware tab is open the readout refreshes this often (seconds). It stops when you leave the tab.
try:
    _hw = float(config.get("DASH_HW_SECONDS", "4"))
    HW_SECONDS = 0.0 if _hw <= 0 else max(2.0, min(30.0, _hw))   # 0 = live feed off
except ValueError:
    HW_SECONDS = 4.0
SYNC_CHECK_SECONDS = 600    # how often to check whether an automatic sync is due
WEEKLY_CHECK_SECONDS = 1800  # how often to check for a finished week with no review yet
WEEKLY_RETRY_SECONDS = 6 * 3600  # after a failed review, wait this long before trying again

# Click-to-open only hands these to xdg-open (plus folders). Never .desktop files,
# scripts or anything executable: on XFCE, opening a .desktop file runs it.
OPEN_TYPES = {".md", ".txt", ".env", ".pdf", ".csv", ".ics", ".json", ".log", ".html", ".htm",
              ".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg"}


def safe_to_open(path):
    """True for an existing folder, or a non-executable document, under the home folder."""
    real = os.path.realpath(path)
    if not real.startswith(HOME + os.sep) or not os.path.exists(real):
        return False
    if os.path.isdir(real):
        return True
    if not os.path.isfile(real) or os.access(real, os.X_OK):
        return False
    return os.path.splitext(real)[1].lower() in OPEN_TYPES


# ------------------------------------------------------------- placement
def find_monitor(display, name):
    """Return the Gdk.Monitor whose xrandr output name is `name`, else None."""
    for i in range(display.get_n_monitors()):
        mon = display.get_monitor(i)
        if (mon.get_model() or "") == name:
            return mon
    return None


def biggest_monitor(display):
    mons = [display.get_monitor(i) for i in range(display.get_n_monitors())]
    mons = [m for m in mons if m is not None]
    if not mons:
        return None
    return max(mons, key=lambda m: m.get_geometry().width * m.get_geometry().height)


def _area(mon):
    a = mon.get_workarea()  # excludes panels
    return a.x, a.y, a.width, a.height


def pick_geometry(display, forced=None, spot=None):
    """Return (x, y, w, h, monitor_name) for the window. spot = where the user dragged it, if anywhere."""
    if spot and (not forced or forced == spot["monitor"]):
        mon = find_monitor(display, spot["monitor"])
        g = mon.get_geometry() if mon else None
        if g and (g.width, g.height) == (spot["screen_w"], spot["screen_h"]):
            rect = (g.x + spot["x"], g.y + spot["y"], spot["w"], spot["h"])
            return placement.clamp(rect, _area(mon)) + (spot["monitor"],)
    mon = find_monitor(display, forced) if forced else None
    if mon is None and PREFERRED:
        mon = find_monitor(display, PREFERRED)
    if mon is None:
        # the biggest screen (an external one when plugged in, else the laptop)
        mon = biggest_monitor(display) or display.get_primary_monitor() or display.get_monitor(0)
    name = mon.get_model() or "?"
    return placement.default_rect(name, mon.get_geometry().height, _area(mon)) + (name,)


# ----------------------------------------------------------------- window
class Dashboard:
    def __init__(self, forced_monitor, refresh_seconds):
        self.refreshing = False
        self.loaded = False
        self.syncing = False
        self.hw_live = False
        self.hw_busy = False
        self.hw_timer = None
        self.sync_info = {"state": "idle", "summary": "", "log": ""}
        self.refresh_seconds = refresh_seconds

        display = Gdk.Display.get_default()
        self.forced_monitor = forced_monitor
        self.place = placement.load()
        self.dragging = False
        self.drop_timer = None
        self.x, self.y, self.w, self.h, mon_name = pick_geometry(display, forced_monitor, self.place["spot"])

        win = Gtk.Window(type=Gtk.WindowType.TOPLEVEL)
        win.set_title("retromac-dashboard")
        win.set_decorated(False)
        win.set_resizable(False)
        win.set_skip_taskbar_hint(True)
        win.set_skip_pager_hint(True)
        win.set_accept_focus(False)
        win.set_focus_on_map(False)
        win.set_keep_below(True)
        win.stick()
        win.set_default_size(self.w, self.h)
        win.set_size_request(self.w, self.h)
        win.set_app_paintable(True)
        screen = win.get_screen()
        visual = screen.get_rgba_visual()
        if visual is not None and screen.is_composited():
            win.set_visual(visual)
        win.connect("destroy", Gtk.main_quit)
        win.connect("configure-event", self.on_configure)
        self.win = win

        settings = WebKit2.Settings()
        settings.set_enable_javascript(True)
        settings.set_enable_webgl(False)
        settings.set_enable_media_stream(False)
        settings.set_enable_developer_extras(False)
        policy = WebKit2.HardwareAccelerationPolicy
        settings.set_hardware_acceleration_policy(policy.ALWAYS if GPU else policy.NEVER)

        ucm = WebKit2.UserContentManager()
        ucm.register_script_message_handler("open")
        ucm.connect("script-message-received::open", self.on_open_message)
        ucm.register_script_message_handler("task")
        ucm.connect("script-message-received::task", self.on_task_message)
        ucm.register_script_message_handler("view")
        ucm.connect("script-message-received::view", self.on_view_message)
        ucm.register_script_message_handler("toolbelt")
        ucm.connect("script-message-received::toolbelt", self.on_toolbelt_message)
        ucm.register_script_message_handler("fan")
        ucm.connect("script-message-received::fan", self.on_fan_message)
        ucm.register_script_message_handler("meds")
        ucm.connect("script-message-received::meds", self.on_meds_message)
        ucm.register_script_message_handler("win")
        ucm.connect("script-message-received::win", self.on_win_message)
        ucm.register_script_message_handler("sync")
        ucm.connect("script-message-received::sync", lambda *a: self.start_sync(manual=True))

        view = WebKit2.WebView.new_with_user_content_manager(ucm)
        view.set_settings(settings)
        view.set_background_color(Gdk.RGBA(0, 0, 0, 0))
        view.connect("load-changed", self.on_load_changed)
        view.connect("context-menu", lambda *a: True)  # no right-click menu
        # keep navigation inside our own page
        view.connect("decide-policy", self.on_decide_policy)
        win.add(view)
        self.view = view

        print(f"dashboard: {mon_name} at +{self.x}+{self.y} size {self.w}x{self.h}", flush=True)
        view.load_uri("file://" + PAGE)
        win.move(self.x, self.y)
        win.show_all()
        # some window managers ignore the first move; repeat once mapped
        GLib.timeout_add(400, self.reposition)

        GLib.timeout_add_seconds(self.refresh_seconds, self.on_timer)
        if SYNC_HOURS > 0:
            GLib.timeout_add_seconds(SYNC_CHECK_SECONDS, self.on_sync_timer)
        self.weekly_running = False
        self.weekly_tried = 0.0
        GLib.timeout_add_seconds(300, lambda: (self.on_weekly_timer(), False)[1])  # first check soon after login
        GLib.timeout_add_seconds(WEEKLY_CHECK_SECONDS, self.on_weekly_timer)

    # -- placement
    def reposition(self):
        self.win.move(self.x, self.y)
        return False

    @staticmethod
    def _pointer():
        """(x, y, left button down) of the mouse, in root coordinates."""
        dev = Gdk.Display.get_default().get_default_seat().get_pointer()
        _win, x, y, mask = Gdk.get_default_root_window().get_device_position(dev)
        return x, y, bool(mask & Gdk.ModifierType.BUTTON1_MASK)

    def on_win_message(self, ucm, js_result):
        """"drag" (top bar pulled), "lock" (toggle) or "reset" (double-click: back to the corner)."""
        try:
            action = self._msg_text(js_result)
        except Exception:
            return
        if action == "lock":
            self.place["locked"] = not self.place["locked"]
            self._save_place()
            self._js("setLock(%s)" % json.dumps(self.place["locked"]))
        elif self.place["locked"]:
            return
        elif action == "drag":
            x, y, down = self._pointer()
            if down:  # already released = the window would stick to the mouse
                self.dragging = True
                self.win.begin_move_drag(1, x, y, Gdk.CURRENT_TIME)
        elif action == "reset":
            self.dragging = False
            self.place["spot"] = None
            self._save_place()
            rect = pick_geometry(Gdk.Display.get_default(), self.forced_monitor)
            self.x, self.y, self.w, self.h = rect[:4]
            self.win.set_size_request(self.w, self.h)
            self.win.resize(self.w, self.h)
            self.reposition()

    def on_configure(self, win, event):
        if self.dragging and not self.drop_timer:
            self.drop_timer = GLib.timeout_add(300, self.on_drop_check)
        return False

    def on_drop_check(self):
        """Runs only during a drag: once the button is up, remember where the window landed."""
        if self.dragging and self._pointer()[2]:
            return True
        self.drop_timer = None
        if not self.dragging:
            return False
        self.dragging = False
        x, y = self.win.get_position()
        mon = Gdk.Display.get_default().get_monitor_at_point(x + self.w // 2, y + self.h // 2)
        g = mon.get_geometry()
        self.x, self.y, self.w, self.h = placement.clamp((x, y, self.w, self.h), _area(mon))
        self.win.set_size_request(self.w, self.h)
        self.win.resize(self.w, self.h)
        self.reposition()  # pulls it back if part of it was dropped off screen
        self.place["spot"] = {"monitor": mon.get_model() or "?", "screen_w": g.width, "screen_h": g.height,
                              "x": self.x - g.x, "y": self.y - g.y, "w": self.w, "h": self.h}
        self._save_place()
        return False

    def _save_place(self):
        try:
            placement.save(self.place)
        except OSError as e:
            self._js("toast(%s)" % json.dumps("position not saved: " + str(e)[:60]))

    # -- page <-> python
    def on_load_changed(self, view, event):
        if event == WebKit2.LoadEvent.FINISHED:
            self.loaded = True
            self.pair_tasks()
            self._js("setLock(%s)" % json.dumps(self.place["locked"]))
            self.refresh()
            self.push_sync()

    def on_decide_policy(self, view, decision, dtype):
        if dtype == WebKit2.PolicyDecisionType.NAVIGATION_ACTION:
            uri = decision.get_navigation_action().get_request().get_uri() or ""
            if not uri.startswith("file://" + HERE):
                decision.ignore()
                return True
        return False

    @staticmethod
    def _msg_text(js_result):
        """String sent by postMessage. WebKit2 4.x wraps it in a
        JavascriptResult; WebKit 6 passes the JSC.Value directly."""
        value = js_result.get_js_value() if hasattr(js_result, "get_js_value") else js_result
        return value.to_string()

    def on_toolbelt_message(self, ucm, js_result):
        if self._msg_text(js_result) != "deskflow":
            return
        script = os.path.join(config.TOOLBELT_DIR, "deskflow")
        if os.access(script, os.X_OK) and os.path.isfile(script):
            subprocess.Popen(["xfce4-terminal", "--hold", "--title=Deskflow", "-x", script])
        else:
            subprocess.Popen(["notify-send", "Deskflow", "Reconnect script is missing or not executable."])

    def on_open_message(self, ucm, js_result):
        try:
            path = self._msg_text(js_result)
        except Exception:
            return
        if not safe_to_open(path):
            self._js("toast(%s)" % json.dumps("won't open that kind of file"))
            return
        subprocess.Popen(["xdg-open", os.path.realpath(path)],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def edit_item(self, msg):
        dialog = Gtk.Dialog(title="Edit task", transient_for=self.win, modal=True)
        dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
        dialog.add_button("Save", Gtk.ResponseType.OK)
        dialog.set_default_response(Gtk.ResponseType.OK)
        area = dialog.get_content_area()
        area.set_border_width(14)
        area.set_spacing(8)
        entries = []
        for label, key in (("Task", "text"), ("Note", "note")):
            area.add(Gtk.Label(label=label, xalign=0))
            entry = Gtk.Entry()
            entry.set_width_chars(55)
            entry.set_text(msg.get(key, ""))
            entry.set_activates_default(True)
            area.add(entry)
            entries.append(entry)
        flag = Gtk.CheckButton(label="High priority")
        flag.set_active(bool(msg.get("flag")))
        area.add(flag)
        error = Gtk.Label(xalign=0)
        area.add(error)
        dialog.show_all()
        try:
            while dialog.run() == Gtk.ResponseType.OK:
                try:
                    taskedit.edit(int(msg["line"]), msg["text"], msg.get("note", ""),
                                  bool(msg.get("flag")), entries[0].get_text(),
                                  entries[1].get_text(), flag.get_active())
                    break
                except ValueError as exc:
                    error.set_text(str(exc))
        finally:
            dialog.destroy()

    def on_task_message(self, ucm, js_result):
        """{"action": "toggle"|"delete", "line": n, "text": "..."} from a click."""
        try:
            msg = json.loads(self._msg_text(js_result))
            line, text = int(msg["line"]), str(msg["text"])
            if msg.get("action") == "edit":
                self.edit_item(msg)
            elif msg.get("action") == "toggle":
                taskedit.toggle(line, text)
            elif msg.get("action") == "delete":
                taskedit.delete(line, text)
        except Exception as e:  # stale line, missing file, bad message
            self._js("toast(%s)" % json.dumps("not saved: " + str(e)[:80]))
        self.refresh()
        self.pair_tasks()

    # -- hardware tab: a fast refresh that only runs while the tab is showing
    def on_view_message(self, ucm, js_result):
        try:
            view = self._msg_text(js_result)
        except Exception:
            return
        self.hw_live = (view == "hw") and HW_SECONDS > 0
        watchdog.log("view: " + view[:12])
        if self.hw_live:
            self.hw_poll()
            if not self.hw_timer:
                self.hw_timer = GLib.timeout_add(int(HW_SECONDS * 1000), self.on_hw_timer)

    def on_hw_timer(self):
        if not self.hw_live:
            self.hw_timer = None
            return False  # leave the tab = the timer stops
        self.hw_poll()
        return True

    def hw_poll(self):
        if self.hw_busy:
            return
        self.hw_busy = True
        threading.Thread(target=self._hw_worker, daemon=True).start()

    def _hw_worker(self):
        try:
            payload = json.dumps(hardware.sample())
        except Exception as e:  # a sensor read must never take the window down
            print("hardware:", e, flush=True)
            payload = None
        GLib.idle_add(self._hw_push, payload)

    def _hw_push(self, payload):
        self.hw_busy = False
        if payload and self.hw_live:
            self._js("hwUpdate(%s)" % payload)
        return False

    def on_fan_message(self, ucm, js_result):
        """{"action": "preset", "value": "cool"} or {"action": "floor", "value": 3000}.
        Validated here and again by the root helper, which is the real gatekeeper."""
        try:
            msg = json.loads(self._msg_text(js_result))
            action, value = msg.get("action"), msg.get("value")
            helper = hardware.HELPER
            if action == "preset" and value in hardware.PRESETS:
                args = ["preset", value]
            elif action == "floor" and 1000 <= int(value) <= 9999:
                args = ["floor", str(int(value))]
            else:
                args = self._pc_request(action, value)   # desktop PC: retromac-hw
                helper = hardware.PC_HELPER
        except Exception as e:
            self._js("toast(%s)" % json.dumps("not saved: " + str(e)[:80]))
            return
        watchdog.log("fan request: " + " ".join(args))
        if not os.path.exists(helper):
            self._js("toast(%s)" % json.dumps("hardware helper not installed: run ./install-fan-helper.sh"))
            return
        threading.Thread(target=self._fan_worker, args=(helper, args), daemon=True).start()

    @staticmethod
    def _pc_request(action, value):
        """Desktop requests: fixed words or one bounded number. retromac-hw checks them all again."""
        value = str(value)
        if action == "case" and (value in hardware.CASE_PRESETS or value == "off"):
            return ["case", value]
        if action == "gpu-fan" and (value in hardware.GPU_FAN_PRESETS or value == "auto"):
            return ["gpu-fan", value]
        if action == "cpu-fan" and (value in hardware.CPU_FAN_PRESETS or value == "bios"):
            return ["cpu-fan", value]
        if action == "gpu-power" and value.isdigit() and 10 <= int(value) <= 999:
            return ["gpu-power", str(int(value))]
        if action == "gpu-clocks" and value in hardware.GPU_CLOCKS:
            return ["gpu-clocks", value]
        if action == "gpu-profile" and value in hardware.GPU_PROFILES:
            return ["gpu-profile", value]
        if action == "cpu-governor" and value in hardware.cpu_status()["governors"]:
            return ["cpu-governor", value]
        if action == "cpu-boost" and value in ("on", "off"):
            return ["cpu-boost", value]
        raise ValueError("bad hardware request")

    def _fan_worker(self, helper, args):
        try:
            r = subprocess.run(["pkexec", helper] + args, capture_output=True, text=True, timeout=45)
            out = (r.stdout.strip() or r.stderr.strip() or "no answer")[:80]
            tag = args[0] if args[0] not in ("preset", "floor") else "fan"
            note = (tag + ": " + out) if r.returncode == 0 else (tag + " not changed: " + out)
        except (OSError, subprocess.SubprocessError) as e:
            note = "not changed: " + str(e)[:60]
        watchdog.log("fan result: " + note)
        GLib.idle_add(self._fan_done, note)

    def _fan_done(self, note):
        self._js("toast(%s)" % json.dumps(note))
        self.hw_poll()
        return False

    def on_meds_message(self, ucm, js_result):
        """{"action": "filled", "name": "..."} from the Meds pane button: last fill = today."""
        try:
            msg = json.loads(self._msg_text(js_result))
            name, action = str(msg["name"]), msg.get("action")
            today = dt.date.today()
            if action == "filled":
                meds.mark_filled(name, today)
                self._js("toast(%s)" % json.dumps("last fill set to today"))
        except Exception as e:
            self._js("toast(%s)" % json.dumps("not saved: " + str(e)[:80]))
        self.refresh()

    # -- sync
    def last_sync(self):
        return sync.load_state().get("last_sync", 0)

    def on_sync_timer(self):
        if sync.claude_ready() is None and time.time() - self.last_sync() >= SYNC_HOURS * 3600:
            self.start_sync(manual=False)
        return True

    def start_sync(self, manual):
        if config.get("DASH_PAIR"):
            self.pair_tasks()
            self.refresh()
            return
        if self.syncing:
            return
        self.syncing = True
        self.sync_info = {"state": "running", "summary": "syncing…", "log": ""}
        self.push_sync()
        threading.Thread(target=self._sync_worker, args=(manual,), daemon=True).start()

    def _sync_worker(self, manual):
        # no --force: with no new activity there is nothing for Claude to go on, so skip the call
        cmd = [sys.executable, "-I", os.path.join(HERE, "sync.py")]
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=900)
            last = (r.stdout.strip().splitlines() or ["{}"])[-1]
            res = json.loads(last)
        except Exception as e:
            res = {"ok": False, "summary": str(e)[:100], "log": ""}
        info = {"state": "ok" if res.get("ok") else "error",
                "summary": res.get("summary", ""), "log": res.get("log", "")}
        GLib.idle_add(self._sync_done, info)

    def _sync_done(self, info):
        self.syncing = False
        self.sync_info = info
        self.push_sync()
        self.refresh()
        return False

    def push_sync(self):
        if config.get("DASH_PAIR"):
            return
        info = dict(self.sync_info, last=int(self.last_sync()))
        self._js("syncState(%s)" % json.dumps(info))

    # -- weekly review (weekly.py): write last week's file once the week is over
    def on_weekly_timer(self):
        due = (sync.claude_ready() is None
               and not os.path.exists(weekly.review_path(weekly.last_finished_week())))
        if due and not self.weekly_running and time.time() - self.weekly_tried >= WEEKLY_RETRY_SECONDS:
            self.weekly_running = True
            self.weekly_tried = time.time()
            threading.Thread(target=self._weekly_worker, daemon=True).start()
        return True

    def _weekly_worker(self):
        cmd = [sys.executable, "-I", os.path.join(HERE, "weekly.py")]
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=900)
            print("weekly:", (r.stdout.strip().splitlines() or [r.stderr.strip()[:200]])[-1], flush=True)
        except Exception as e:
            print("weekly failed:", e, flush=True)
        GLib.idle_add(self._weekly_done)

    def _weekly_done(self):
        self.weekly_running = False
        self.refresh()
        return False

    # -- refresh
    def pair_tasks(self):
        if config.get("DASH_PAIR") != "host" or getattr(self, "pair_busy", False):
            return
        self.pair_busy = True
        self.before_pair = (taskpair.version(), taskpair.status())
        def worker():
            try:
                import subprocess
                subprocess.run([os.path.join(HERE, "taskpair.py")], timeout=35, check=True)
            except Exception as exc:
                print("Pair:", exc, flush=True)
            finally:
                GLib.idle_add(self.pair_finished)
        threading.Thread(target=worker, daemon=True).start()

    def pair_finished(self):
        self.pair_busy = False
        if self.before_pair != (taskpair.version(), taskpair.status()):
            self.refresh()
        return False

    def on_timer(self):
        self.pair_tasks()
        self.refresh()
        return True  # keep the timer

    def refresh(self):
        if not self.loaded or self.refreshing:
            return
        self.refreshing = True
        threading.Thread(target=self._collect_worker, daemon=True).start()

    def _collect_worker(self):
        try:
            data = collect.collect()
            if config.get("DASH_PAIR"):
                data["pair"] = taskpair.status()
            payload = json.dumps(data)
            try:
                billmemory.update(data.get("bills", []))  # no-op unless DASH_BILL_MEMORY=1
            except Exception as e:
                print("billmemory:", e, flush=True)
        except Exception as e:  # never let a bad file kill the dashboard
            payload = json.dumps({"generated": 0, "tasks": [{"name": "collector error", "sections": {
                "Now": [{"text": str(e)[:120], "done": False, "flag": True, "note": ""}]}}]})
        GLib.idle_add(self._push, payload)

    def _push(self, payload):
        self._js("render(%s)" % payload)
        self.refreshing = False
        return False

    def _js(self, script):
        if not self.loaded:
            return
        try:
            # WebKitGTK 2.40+: (script, length, world, source_uri, cancellable, callback, data)
            self.view.evaluate_javascript(script, -1, None, None, None, None, None)
        except (AttributeError, TypeError):
            self.view.run_javascript(script, None, None, None)  # older WebKitGTK


# ------------------------------------------------------------------- main
def single_instance():
    os.makedirs(os.path.dirname(LOCK), exist_ok=True)
    fh = open(LOCK, "w")
    try:
        fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        print("dashboard already running", file=sys.stderr)
        sys.exit(0)
    return fh  # keep a reference so the lock lives as long as the process


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--monitor", help="force a monitor name, e.g. HDMI-1 or LVDS-1")
    ap.add_argument("--refresh", type=int, default=60, help="seconds between refreshes")
    args = ap.parse_args()

    _lock = single_instance()  # noqa: F841
    app = Dashboard(args.monitor, max(5, args.refresh))

    # SIGHUP, not SIGUSR1/SIGUSR2: JavaScriptCore pauses threads for garbage collection with SIGUSR1, so a
    # handler on it makes the collector wait forever and freezes the window (found 2026-12-09).
    GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGHUP, lambda: (app.refresh(), True)[1])
    GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGTERM, lambda: (Gtk.main_quit(), False)[1])
    GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGINT, lambda: (Gtk.main_quit(), False)[1])
    # If WebKit wedges and the window stops answering, restart instead of staying frozen.
    dog = watchdog.Watchdog(watchdog.limit_from(config.get("DASH_HANG_SECONDS", "60")))
    GLib.timeout_add_seconds(5, dog.on_beat)
    dog.start()
    Gtk.main()


if __name__ == "__main__":
    main()
