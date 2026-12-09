#!/usr/bin/env python3
"""Draft an early-refill request from facts you have entered, with rotating wording.

Only TRUE reasons are offered: a reason is used only when its facts exist (a trip
in trips.csv, or a holiday that really falls near the fill window). Nothing is
invented, so with no facts on file `make_message()` returns None. The wording
(greeting, reason sentence, ask, closing) rotates, and the last choice per group
is remembered so the same phrasing is not used twice in a row.

Stdlib only and no dashboard imports, so the rotation helper can be reused:

    pick(options, group, history_path, rng) -> one option != the last one used for `group`
"""
import datetime as dt
import json
import os
import random
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
HISTORY = os.path.join(os.path.expanduser("~"), ".cache", "retromac-dashboard", "reason-history.json")

GREETINGS = ["Hello {doc},", "Hi {doc},", "Good morning {doc},", "Hello {doc}, I hope you're doing well."]

# Each reason sentence needs these fields; {dest} falls back to "out of town".
TRAVEL = [
    "I'll be traveling {dest} from {leave} to {back}, and my regular refill date ({due}) falls while I'm away.",
    "I have a trip {dest} planned for {leave} through {back}, so I won't be able to pick up my refill on its usual date ({due}).",
    "I'm going to be away {dest} from {leave} until {back}. My next fill would normally be on {due}, which is during the trip.",
    "Because I'm traveling {dest} ({leave} to {back}), I'd like to have my medication in hand before I leave rather than on {due}.",
]
HOLIDAY = [
    "My refill date ({due}) lands right around {holiday}, when the clinic and pharmacy may be closed or short-staffed.",
    "My next fill is due {due}, close to {holiday}, and I'd like to avoid a gap if the pharmacy has limited hours.",
    "With {holiday} falling near my refill date ({due}), I'd like to line up the fill ahead of time.",
]
ASKS = [
    "Would it be possible to send a prescription to {pharmacy} that can be filled by {target}? I understand this is ahead of the usual schedule.",
    "Could you authorize an early fill at {pharmacy} on or before {target}? I know it's earlier than normal, so please let me know if you'd rather see me first.",
    "If you're able to, could a new prescription go to {pharmacy} so it can be filled by {target}? I'm happy to follow whatever process you need for the earlier date.",
]
CLOSINGS = ["Thank you for your time.", "Thanks so much.", "I appreciate your help.", "Thank you, and happy holidays." ]
# the holiday closing only makes sense in December; filtered in make_message


def _fmt(d):
    return d.strftime("%b ") + str(d.day)


def _load(path):
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _save(path, data):
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix=".rh.", dir=os.path.dirname(path))
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f)
        os.replace(tmp, path)
    except OSError:
        pass  # rotation is a nicety; never fail the request over it


def pick(options, group, history_path=HISTORY, rng=None):
    """One of `options`, never the one used last time for `group` (when there is a choice)."""
    rng = rng or random.Random()
    hist = _load(history_path)
    last = hist.get(group)
    pool = [o for o in options if o != last] or list(options)
    choice = rng.choice(pool)
    hist[group] = choice
    _save(history_path, hist)
    return choice


def make_message(med, st, history_path=HISTORY, rng=None, today=None):
    """Draft for one medication.

    med: dict from meds.load_meds() (name, dose, prescriber, pharmacy).
    st:  dict from meds.status() (due, target, trip, holiday).
    Returns {"subject", "body", "reason"} or None when no true reason is on file."""
    rng = rng or random.Random()
    today = today or dt.date.today()
    due = dt.date.fromisoformat(st["due"])
    target = dt.date.fromisoformat(st["target"])
    trip = st.get("trip")
    if trip:
        kind = "travel"
        reason = pick(TRAVEL, "travel", history_path, rng).format(
            dest=("to " + trip["destination"]) if trip.get("destination") else "out of town",
            leave=_fmt(dt.date.fromisoformat(trip["leave"])), back=_fmt(dt.date.fromisoformat(trip["return"])),
            due=_fmt(due))
    elif st.get("holiday"):
        kind = "holiday"
        reason = pick(HOLIDAY, "holiday", history_path, rng).format(holiday=st["holiday"], due=_fmt(due))
    else:
        return None
    doc = med.get("prescriber") or "there"
    pharmacy = med.get("pharmacy") or "my pharmacy"
    drug = med["name"] + (" " + med["dose"] if med.get("dose") else "")
    closings = [c for c in CLOSINGS if today.month == 12 or "holiday" not in c]
    parts = [
        pick(GREETINGS, "greeting", history_path, rng).format(doc=doc),
        "I'm writing about my refill of %s." % drug,
        reason,
        pick(ASKS, "ask", history_path, rng).format(pharmacy=pharmacy, target=_fmt(target)),
        pick(closings, "closing", history_path, rng),
    ]
    return {"subject": "Early refill request: " + med["name"], "body": "\n\n".join(parts), "reason": kind}


if __name__ == "__main__":
    import sys
    sys.path.insert(0, HERE)
    import meds
    t = dt.date.today()
    trip = meds.upcoming_trip(meds.load_trips(), t)
    for m in meds.load_meds():
        msg = make_message(m, meds.status(m, trip, t))
        print(msg["subject"] + "\n\n" + msg["body"] if msg else m["name"] + ": no trip or holiday on file")
