"""Where the window sits: default size per screen, and the spot the user dragged it to.

The dragged spot and the lock are kept in ~/.config/retromac-dashboard/window.json.
Positions are relative to their monitor and only used while that monitor, at that
resolution, is connected; otherwise the window goes back to its default corner.
Stdlib only (no GTK), so the tests can import it.
"""
import json
import os

STATE = os.path.expanduser("~/.config/retromac-dashboard/window.json")
MARGIN = 24
TALL_SIZE = (460, 980)      # width, max height: external or big screens
LAPTOP_SIZE = (400, 470)    # small built-in panel: bottom-right, leaves the top-right to conky
BUILT_IN = ("LVDS", "EDP", "DSI")


def is_tall(name, screen_height):
    """Tall panel everywhere except on a small built-in laptop screen."""
    return screen_height >= 1000 or not (name or "").upper().startswith(BUILT_IN)


def default_rect(name, screen_height, area):
    """(x, y, w, h) in the default corner. area = (x, y, w, h) without the panels."""
    ax, ay, aw, ah = area
    tall = is_tall(name, screen_height)
    want_w, want_h = TALL_SIZE if tall else LAPTOP_SIZE
    w, h = min(want_w, aw - 2 * MARGIN), min(want_h, ah - 2 * MARGIN)
    return ax + aw - w - MARGIN, (ay + MARGIN if tall else ay + ah - h - MARGIN), w, h


def clamp(rect, area):
    """Shrink and shift rect so it is fully inside area."""
    x, y, w, h = rect
    ax, ay, aw, ah = area
    w, h = min(w, aw), min(h, ah)
    return max(ax, min(x, ax + aw - w)), max(ay, min(y, ay + ah - h)), w, h


def load(path=None):
    """{"locked": bool, "spot": {...} or None}; anything unreadable counts as not set."""
    state = {"locked": False, "spot": None}
    try:
        with open(path or STATE, encoding="utf-8") as f:
            raw = json.load(f)
        state["locked"] = raw.get("locked") is True
        s = raw.get("spot")
        if s:
            spot = {k: int(s[k]) for k in ("x", "y", "w", "h", "screen_w", "screen_h")}
            spot["monitor"] = str(s["monitor"])
            if spot["w"] >= 200 and spot["h"] >= 200:
                state["spot"] = spot
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        pass
    return state


def save(state, path=None):
    path = path or STATE
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=1)
    os.replace(tmp, path)
