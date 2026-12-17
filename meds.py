#!/usr/bin/env python3
"""Medication refills for the dashboard. Optional: no meds.csv, no pane.

Your data stays in DASH_HEALTH (default ~/projects/health), never in this repo:

  meds.csv   name,dose,prescriber,pharmacy,last_fill,days_supply,early_days,portal,notes

Dates:
  due      = last_fill + days_supply   (the day the next fill is normally due)
  earliest = due - early_days          (the first day the pharmacy may fill it)

Medication data is never sent anywhere: collect.py gives it to the local window
only, and `is_private()` keeps prompts about it out of sync.py / weekly.py.
"""
import csv
import datetime as dt
import os
import re
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import config  # noqa: E402

HEALTH_DIR = config.HEALTH_DIR
MEDS_FILE = os.path.join(HEALTH_DIR, "meds.csv")

SOON_DAYS = 7          # amber when the fill window is this close
DEFAULT_EARLY = 0      # most meds cannot be filled early; set early_days per row


def _date(s):
    try:
        return dt.date.fromisoformat((s or "").strip())
    except ValueError:
        return None


def _int(s, default):
    try:
        return int(str(s).strip())
    except (TypeError, ValueError):
        return default


def next_fill(last_fill, days_supply, early_days=0):
    """(due, earliest) as dates."""
    due = last_fill + dt.timedelta(days=days_supply)
    return due, due - dt.timedelta(days=max(0, early_days))


# ------------------------------------------------------------------ files
def _read_csv(path):
    try:
        with open(path, newline="", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            return list(reader), list(reader.fieldnames or [])
    except OSError:
        return [], []


def load_meds(path=None):
    """Rows of meds.csv that have a name and a usable fill date. EXAMPLE rows are skipped."""
    rows, _ = _read_csv(path or MEDS_FILE)
    out = []
    for r in rows:
        name = (r.get("name") or "").strip()
        last = _date(r.get("last_fill"))
        days = _int(r.get("days_supply"), 0)
        if not name or name.upper().startswith("EXAMPLE") or not last or days <= 0:
            continue
        out.append({"name": name, "dose": (r.get("dose") or "").strip(),
                    "prescriber": (r.get("prescriber") or "").strip(),
                    "pharmacy": (r.get("pharmacy") or "").strip(),
                    "portal": (r.get("portal") or "").strip(),
                    "last_fill": last, "days_supply": days,
                    "early_days": max(0, _int(r.get("early_days"), DEFAULT_EARLY))})
    return out


# ------------------------------------------------------------------ status
def status(med, today):
    """Everything the dashboard shows for one medication."""
    due, earliest = next_fill(med["last_fill"], med["days_supply"], med["early_days"])
    if today > due:
        state = "overdue"
    elif today >= earliest:
        state = "open"
    elif (earliest - today).days <= SOON_DAYS:
        state = "soon"
    else:
        state = "ok"
    return {"name": med["name"], "dose": med["dose"],
            "due": due.isoformat(), "earliest": earliest.isoformat(),
            "days_to_due": (due - today).days, "days_to_earliest": (earliest - today).days,
            "state": state, "last_fill": med["last_fill"].isoformat(), "early_days": med["early_days"]}


def meds_block(today=None, meds_path=None):
    today = today or dt.date.today()
    return {"meds": [status(m, today) for m in load_meds(meds_path)]}


def calendar_items(start, end, today=None, meds_path=None):
    """Calendar entries (kind "med") for the next two fills and the last one."""
    today = today or dt.date.today()
    out = []
    for m in load_meds(meds_path):
        for cycle in range(0, 3):
            due, earliest = next_fill(m["last_fill"] + dt.timedelta(days=m["days_supply"] * cycle),
                                      m["days_supply"], m["early_days"])
            if cycle == 0 and m["last_fill"] >= start:
                out.append({"date": m["last_fill"].isoformat(), "kind": "med", "title": m["name"] + " filled",
                            "amount": "", "note": "", "path": "", "source": "meds"})
            if earliest != due and start <= earliest <= end and earliest >= today - dt.timedelta(days=30):
                out.append({"date": earliest.isoformat(), "kind": "med", "title": m["name"] + " fill window opens",
                            "amount": "", "note": "", "path": "", "source": "meds"})
            if start <= due <= end and due >= today - dt.timedelta(days=30):
                out.append({"date": due.isoformat(), "kind": "med", "title": m["name"] + " refill due",
                            "amount": "", "note": "", "path": "", "source": "meds"})
    return out


# ------------------------------------------------------------ write back
def mark_filled(name, when=None, path=None):
    """Set last_fill for the one row called `name` (atomic, other columns untouched).
    Returns the new last_fill. Raises ValueError if the row is missing or not unique."""
    path = path or MEDS_FILE
    when = when or dt.date.today()
    rows, fields = _read_csv(path)
    hits = [r for r in rows if (r.get("name") or "").strip() == name]
    if len(hits) != 1 or "last_fill" not in fields:
        raise ValueError("medication not found" if not hits else "medication name is not unique")
    hits[0]["last_fill"] = when.isoformat()
    fd, tmp = tempfile.mkstemp(prefix=".meds.", dir=os.path.dirname(path))
    try:
        with os.fdopen(fd, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
            w.writeheader()
            w.writerows(rows)
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    return when.isoformat()


# ----------------------------------------------------------------- privacy
GENERIC_WORDS = re.compile(r"\b(refill|prescription|prescriber|medication|meds|pharmacy|dosage)\b", re.I)


def is_private(text, meds_path=None):
    """True for text about medication: sync.py and weekly.py drop these prompts so
    health details are never handed to `claude -p`."""
    if GENERIC_WORDS.search(text or ""):
        return True
    low = (text or "").lower()
    for m in load_meds(meds_path):
        for word in (m["name"], m["prescriber"]):
            if word and word.lower() in low:
                return True
    return False
