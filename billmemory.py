#!/usr/bin/env python3
"""Keep an "upcoming bills" note in Claude's memory so Claude can remind you.

Off unless DASH_BILL_MEMORY=1 (asked by install-autostart.sh, stored in
~/.config/retromac-dashboard/config.env). Writes <memory>/upcoming-bills.md
and one pointer line in MEMORY.md; when turned off, removes both again.

What goes in: bill name, amount, due date, autopay yes/no. Nothing else: no
account column, no notes, no statement files, no balances.

The dashboard calls update() after each refresh; the file is only rewritten
when its content changes (about once a day).

  billmemory.py           update now (prints what it did)
Memory folder: DASH_MEMORY_DIR (default ~/.claude/memory). It must already exist.
"""
import datetime as dt
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import config  # noqa: E402

MEMORY_DIR = config.MEMORY_DIR
NOTE = "upcoming-bills.md"
POINTER = ("- [Upcoming bills](upcoming-bills.md) — auto-updated by the todolist dashboard; "
           "remind the user about pay-by-hand bills due soon")


def render(bills, today):
    lines = []
    for b in bills:
        d = dt.date.fromisoformat(b["due"])
        amt = f" ${b['amount']}" if b.get("amount") else ""
        how = "autopay" if b.get("autopay") else "pay by hand"
        lines.append(f"- {d:%a %Y-%m-%d}: {b['name']}{amt} · {how}")
    body = "\n".join(lines) or "- nothing due in the next 30 days"
    money = config.MONEY_DIR.replace(config.HOME, "~", 1)
    return f"""---
name: upcoming-bills
description: Bills due in the next 30 days (auto-written by the todolist dashboard) - remind the user about pay-by-hand ones due within a week
metadata:
  type: project
---

Auto-written by the todolist dashboard (`billmemory.py`) from {money}/subscriptions.csv
and the Orage calendar. Do not edit: it is overwritten. As of {today:%a %Y-%m-%d}:

{body}

**Why:** the user asked Claude to remind them of bills so nothing gets missed (a missed one can mean a shut-off).
**How to apply:** when a conversation touches money, plans, the week ahead, or starts on a new day, mention
pay-by-hand bills due within 7 days, most urgent first. Keep it to one line unless asked. If they say a bill
is paid, offer to tick its task in the dashboard's tasks.md and remove a one-time (`once`) row from
subscriptions.csv. Read the statement files only when asked.
"""


def _write(path, text):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(tmp, path)


def _set_pointer(present):
    index = os.path.join(MEMORY_DIR, "MEMORY.md")
    try:
        with open(index, encoding="utf-8") as f:
            lines = f.read().splitlines()
    except OSError:
        lines = []
    has = [ln for ln in lines if "(upcoming-bills.md)" in ln]
    if present and not has:
        _write(index, "\n".join(lines + [POINTER]) + "\n")
    elif not present and has:
        _write(index, "\n".join(ln for ln in lines if "(upcoming-bills.md)" not in ln) + "\n")


def update(bills=None):
    """Write, refresh or remove the note. Returns a short status string."""
    path = os.path.join(MEMORY_DIR, NOTE)
    if not config.on("DASH_BILL_MEMORY"):
        if os.path.exists(path):
            os.unlink(path)
            _set_pointer(False)
            return "turned off: note removed"
        return "off"
    if not os.path.isdir(MEMORY_DIR):
        return f"no memory folder at {MEMORY_DIR}"
    if bills is None:
        import collect
        bills = collect.upcoming_bills()
    text = render(bills, dt.date.today())
    try:
        with open(path, encoding="utf-8") as f:
            same = f.read() == text
    except OSError:
        same = False
    if not same:
        _write(path, text)
    _set_pointer(True)
    return "unchanged" if same else f"wrote {len(bills)} bill(s)"


if __name__ == "__main__":
    print(update())
