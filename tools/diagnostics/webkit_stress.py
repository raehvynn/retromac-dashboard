#!/usr/bin/python3 -I
"""Stress a bare WebKit window the way the dashboard drives its own, and report if the GTK main loop
stops answering. Used while hunting the rare "window frozen, one thread spinning" bug (see HANDOFF.md).

  /usr/bin/python3 -I webkit_stress.py [--mode eval|run|evalcb] [--interval-ms 100] [--seconds 150]
                                       [--size 460x980] [--at 20,20] [--messages] [--rows 60] [--real-window]
                                       [--handle-signal usr1|usr2|hup]

  --mode      how page updates are pushed: evaluate_javascript (eval), run_javascript (run),
              or evaluate_javascript with a callback (evalcb)
  --messages  also post a script message from the page every 50 ms (the click path)
  --rows      DOM rows rebuilt per push (repaint load); 0 = just set one text node
  --handle-signal NAME  register a GLib handler for that signal, like the dashboard does for "refresh now".
              `--handle-signal usr1` reproduces the 2026-12-09 freeze (JavaScriptCore pauses threads for GC
              with SIGUSR1, so a handler there makes the collector wait forever); `hup` is safe.
  --real-window  give the test window the dashboard's own window setup: transparent (RGBA visual and
              background), kept below other windows, sticky, no focus

Prints "OK ..." or "FROZEN after N s". Needs a display; the window is small and borderless.
"""
import argparse
import json
import os
import sys
import threading
import time

os.environ.setdefault("WEBKIT_DISABLE_COMPOSITING_MODE", "1")
import gi  # noqa: E402

gi.require_version("Gtk", "3.0")
gi.require_version("WebKit2", "4.1")
from gi.repository import GLib, Gtk, WebKit2  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--mode", default="eval", choices=["eval", "run", "evalcb"])
ap.add_argument("--interval-ms", type=int, default=100)
ap.add_argument("--seconds", type=int, default=150)
ap.add_argument("--size", default="460x980")
ap.add_argument("--at", default="20,20")
ap.add_argument("--messages", action="store_true")
ap.add_argument("--rows", type=int, default=60)
ap.add_argument("--real-window", action="store_true")
ap.add_argument("--handle-signal", choices=["usr1", "usr2", "hup"])
a = ap.parse_args()
w, h = (int(x) for x in a.size.split("x"))
x, y = (int(v) for v in a.at.split(","))

win = Gtk.Window()
win.set_default_size(w, h)
win.move(x, y)
win.set_decorated(False)
win.set_skip_taskbar_hint(True)
if a.real_window:
    from gi.repository import Gdk
    win.set_title("webkit-stress")
    win.set_resizable(False)
    win.set_skip_pager_hint(True)
    win.set_accept_focus(False)
    win.set_focus_on_map(False)
    win.set_keep_below(True)
    win.stick()
    win.set_size_request(w, h)
    win.set_app_paintable(True)
    _screen = win.get_screen()
    _visual = _screen.get_rgba_visual()
    if _visual is not None and _screen.is_composited():
        win.set_visual(_visual)
settings = WebKit2.Settings()
settings.set_enable_webgl(False)
settings.set_hardware_acceleration_policy(WebKit2.HardwareAccelerationPolicy.NEVER)
ucm = WebKit2.UserContentManager()
got = {"n": 0}
if a.messages:
    ucm.register_script_message_handler("fan")

    def on_msg(_ucm, js_result):
        value = js_result.get_js_value() if hasattr(js_result, "get_js_value") else js_result
        value.to_string()
        got["n"] += 1
    ucm.connect("script-message-received::fan", on_msg)
view = WebKit2.WebView.new_with_user_content_manager(ucm)
view.set_settings(settings)
if a.real_window:
    view.set_background_color(Gdk.RGBA(0, 0, 0, 0))
poster = ("setInterval(function(){window.webkit.messageHandlers.fan.postMessage(JSON.stringify({action:'floor',value:3000}))},50);"
          if a.messages else "")
view.load_html("<body style='background:#07110c;color:#9fe;font:13px monospace;margin:0'><div id=o></div><script>" + poster +
               "function hwUpdate(s){var o=document.getElementById('o');var f=document.createDocumentFragment();"
               "for(var i=0;i<s.rows;i++){var d=document.createElement('div');d.textContent='row '+i+' '+(s.n*7+i)%997+' '+'#'.repeat((s.n+i)%40);f.appendChild(d)}"
               "if(s.rows)o.replaceChildren(f);else o.textContent=s.n}</script></body>", "file:///tmp/")
win.add(view)
win.show_all()

state = {"n": 0, "beat": time.monotonic()}


def beat():
    state["beat"] = time.monotonic()
    return True


def push():
    state["n"] += 1
    js = "hwUpdate(%s)" % json.dumps({"n": state["n"], "rows": a.rows, "pad": "x" * 9000})
    if a.mode == "eval":
        view.evaluate_javascript(js, -1, None, None, None, None, None)
    elif a.mode == "run":
        view.run_javascript(js, None, None, None)
    else:
        view.evaluate_javascript(js, -1, None, None, None, lambda *_: None, None)
    return True


if a.handle_signal:
    import signal
    GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, getattr(signal, "SIG" + a.handle_signal.upper()), lambda: True)
    print("handling SIG" + a.handle_signal.upper(), flush=True)
GLib.timeout_add(500, beat)
GLib.timeout_add(a.interval_ms, push)
t0 = time.monotonic()


def watch():
    while True:
        time.sleep(3)
        if time.monotonic() - state["beat"] > 8:
            print("FROZEN after %.0f s, %d pushes, %d messages" % (time.monotonic() - t0, state["n"], got["n"]), flush=True)
            os._exit(2)
        if time.monotonic() - t0 > a.seconds:
            print("OK: %.0f s, %d pushes, %d messages, no freeze" % (time.monotonic() - t0, state["n"], got["n"]), flush=True)
            os._exit(0)


threading.Thread(target=watch, daemon=True).start()
Gtk.main()
