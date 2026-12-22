#!/usr/bin/env python3
"""Collect everything the dashboard shows into one JSON blob.

Sources (all read-only):
  tasks.md                        checklist, grouped by project (edited by hand, taskedit.py, sync.py)
  DASH_PROJECTS/*/.git            branch, dirty files, last commit   (default ~/dev/projects)
  DASH_PROJECTS/*/{HANDOFF,...}   status files (mtime + first heading)
  DASH_MEMORY_DIR/MEMORY.md       memory index lines                 (default ~/.claude/memory)
  DASH_MONEY                      subscriptions.csv, accounts.csv    (default ~/projects/money)
  DASH_ORAGE                      the Orage calendar file
  /sys, /proc                     hardware tab: temperatures, fans, usage, battery (hardware.py)
  DASH_HEALTH                     meds.csv (optional, private; shown locally only)
  DASH_REVIEWS                    weekly.py output (count + latest)
  DASH_PANES/*.pane.json          optional extra panes (off when unset)
All paths come from config.py; a missing source leaves its pane empty.

Usage:
  collect.py --once     print JSON and exit (for debugging)
  import collect; collect.collect()   returns a dict
"""
import calendar
import csv
import datetime as dt
import glob
import json
import os
import re
import stat
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import aiusage  # noqa: E402
import config  # noqa: E402
import hardware  # noqa: E402
import meds  # noqa: E402
import taskedit  # noqa: E402

HOME = config.HOME
# tasks.md is your own list and stays out of git (taskedit seeds it from tasks.example.md).
TASKS_FILE = taskedit.TASKS_FILE
PROJECTS_DIR = config.PROJECTS_DIR
MEMORY_INDEX = os.path.join(config.MEMORY_DIR, "MEMORY.md")
MONEY_DIR = config.MONEY_DIR
STATUS_NAMES = ("HANDOFF.md", "BUILD_STATUS.md", "PLAN.md", "RETRO-MAC-STATUS.md")
BILL_WINDOW_DAYS = 30


# ---------------------------------------------------------------- tasks.md
def parse_tasks(path=TASKS_FILE):
    """Return [{name, parked, sections: {Now: [item], Next: [...], Waiting: [...]}}].
    Each item: {text, done, flag, note, line}. A "Back Burner" project is parked."""
    projects = []
    try:
        with open(path, encoding="utf-8") as f:
            text = f.read()
    except OSError as e:
        return [{"name": "tasks.md unreadable", "sections": {"Now": [
            {"text": str(e), "done": False, "flag": True, "note": ""}]}}]

    project = None
    section = "Now"
    in_comment = False
    # walk the real lines (comments skipped in place) so line numbers match the file;
    # the dashboard sends them back with tick/delete clicks (taskedit.py)
    for line_no, raw in enumerate(text.splitlines(), 1):
        line = raw.rstrip()
        if in_comment:
            if "-->" in line:
                in_comment = False
                line = line.split("-->", 1)[1]
            else:
                continue
        line = re.sub(r"<!--.*?-->", "", line)
        if "<!--" in line:
            line, in_comment = line.split("<!--", 1)[0].rstrip(), True
        if line.startswith("## "):
            name = line[3:].strip()
            project = {"name": name, "sections": {},
                       "parked": bool(re.match(r"back ?burner", name, re.I))}
            projects.append(project)
            section = "Now"
        elif line.startswith("### ") and project is not None:
            section = line[4:].strip().title() or "Now"
        elif project is not None:
            m = re.match(r"^\s*[-*]\s+\[([ xX])\]\s+(.*)$", line)
            if not m:
                continue
            done = m.group(1).lower() == "x"
            body = m.group(2).strip()
            flag = body.startswith("!")
            if flag:
                body = body[1:].strip()
            note = ""
            if "|" in body:
                body, note = (p.strip() for p in body.split("|", 1))
            # "@12-16" (or @2026-12-16) in the item puts it on the calendar
            due = None
            m = DUE_RE.search(body)
            if m:
                d = _md_date(dt.date.today(), m.group(2), m.group(3), (m.group(1) or "").rstrip("-") or None)
                due = d.isoformat() if d else None
            project["sections"].setdefault(section, []).append(
                {"text": body, "done": done, "flag": flag, "note": note, "line": line_no, "due": due})
    return projects


# --------------------------------------------------------------------- git
def _git(repo, *args):
    try:
        out = subprocess.run(
            ["git", "--no-optional-locks", "-C", repo, *args],
            capture_output=True, text=True, timeout=8)
        return out.stdout if out.returncode == 0 else ""
    except (OSError, subprocess.TimeoutExpired):
        return ""


def git_status():
    repos = []
    try:
        names = sorted(os.listdir(PROJECTS_DIR))
    except OSError:
        return repos
    for name in names:
        path = os.path.join(PROJECTS_DIR, name)
        if not os.path.isdir(os.path.join(path, ".git")):
            continue
        status = _git(path, "status", "--porcelain", "-b").splitlines()
        branch = "?"
        ahead = 0
        if status and status[0].startswith("## "):
            head = status[0][3:]
            fresh = re.match(r"(?:No commits yet on|Initial commit on) (\S+)", head)
            if fresh:
                branch = fresh.group(1)
            elif head.startswith("HEAD (no branch)"):
                branch = "detached"
            else:
                branch = re.split(r"\.\.\.|\s", head)[0]
            m = re.search(r"ahead (\d+)", head)
            ahead = int(m.group(1)) if m else 0
            status = status[1:]
        last = _git(path, "log", "-1", "--format=%ct%x09%s").strip()
        ts, subject = (None, "")
        if "\t" in last:
            t, subject = last.split("\t", 1)
            ts = int(t) if t.isdigit() else None
        repos.append({
            "name": name, "path": path, "branch": branch,
            "dirty": len(status), "ahead": ahead,
            "last_ts": ts, "last_subject": subject[:70],
        })
    return repos


# ------------------------------------------------------------ status files
def status_files():
    found = []
    try:
        names = sorted(os.listdir(PROJECTS_DIR))
    except OSError:
        return found
    for proj in names:
        for fname in STATUS_NAMES:
            p = os.path.join(PROJECTS_DIR, proj, fname)
            if not os.path.isfile(p):
                continue
            heading = ""
            try:
                with open(p, encoding="utf-8", errors="replace") as f:
                    for _ in range(12):
                        ln = f.readline()
                        if ln.startswith("#"):
                            heading = ln.lstrip("# ").strip()
                            break
                mtime = int(os.path.getmtime(p))
            except OSError:
                continue
            found.append({"project": proj, "file": fname, "path": p,
                          "heading": heading[:70], "mtime": mtime})
    found.sort(key=lambda x: x["mtime"], reverse=True)
    return found[:8]


# ------------------------------------------------------------------ memory
def memory_lines():
    items = []
    try:
        with open(MEMORY_INDEX, encoding="utf-8") as f:
            for ln in f:
                m = re.match(r"^- \[(.+?)\]\((.+?)\)\s*[—-]*\s*(.*)$", ln.strip())
                if m:
                    items.append({"title": m.group(1), "file": m.group(2),
                                  "hook": m.group(3)[:110]})
    except OSError:
        pass
    return items


# ------------------------------------------------------------------- bills
# subscriptions.csv is the source of truth for bills (bills.ics is generated
# from it by ~/projects/money/tools/make-calendar.py, so it is NOT read here:
# that would count every bill twice). Same column rules as make-calendar.py:
#   day: 1-28 or "last"; weekly 0=Mon..6=Sun; once: a full date 2026-12-16
#   month: yearly = the month, quarterly = the first month of the cycle
#   start (optional): 2027-01-01 = no due dates before that day (a bill that begins later,
#   or one month that was moved: add a `once` row for the moved one)
#   file (optional): a statement to open on click, relative to the money folder
def _month_add(y, m, n):
    k = y * 12 + (m - 1) + n
    return k // 12, k % 12 + 1


def _day_in(y, m, day):
    last = calendar.monthrange(y, m)[1]
    return dt.date(y, m, last if day == "last" else min(int(day), last))


def bill_rows():
    path = os.path.join(MONEY_DIR, "subscriptions.csv")
    try:
        with open(path, newline="", encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
    except OSError:
        return []
    out = []
    for r in rows:
        name = (r.get("name") or "").strip()
        if not name or name.upper().startswith("EXAMPLE"):
            continue
        f = (r.get("file") or "").strip()
        if f:
            f = os.path.join(MONEY_DIR, os.path.expanduser(f))
        out.append({
            "name": name,
            "amount": (r.get("amount") or "").strip(),
            "freq": (r.get("frequency") or "").strip().lower(),
            "day": (r.get("day") or "").strip().lower(),
            "month": (r.get("month") or "").strip(),
            "start": (r.get("start") or "").strip(),
            "autopay": (r.get("autopay") or "").strip().lower() == "yes",
            "owner": (r.get("owner") or "").strip().lower(),
            "notes": (r.get("notes") or "").strip(),
            "path": f if f and os.path.exists(f) else "",
        })
    return out


def bill_dates(b, start, end):
    """Every due date of bill row `b` in [start, end]. Bad rows give nothing."""
    freq, day = b["freq"], b["day"]
    try:
        if b.get("start"):
            start = max(start, dt.date.fromisoformat(b["start"]))
            if start > end:
                return []
        if freq == "once":
            d = dt.date.fromisoformat(day)
            return [d] if start <= d <= end else []
        if freq == "weekly":
            first = start + dt.timedelta(days=(int(day) - start.weekday()) % 7)
            return [first + dt.timedelta(weeks=k) for k in range(((end - first).days // 7) + 1)
                    if first + dt.timedelta(weeks=k) <= end]
        if day != "last":
            int(day)
        step = {"monthly": 1, "quarterly": 3, "yearly": 12}[freq]
        anchor = 1 if freq == "monthly" else int(b["month"])
    except (ValueError, KeyError):
        return []
    out = []
    y, m = start.year, start.month
    # walk month by month from the cycle's anchor month
    y, m = _month_add(y, m, -((m - anchor) % step))
    while dt.date(y, m, 1) <= end:
        d = _day_in(y, m, day)
        if start <= d <= end:
            out.append(d)
        y, m = _month_add(y, m, step)
    return out


def upcoming_bills(cal=None):
    """Bills in the next BILL_WINDOW_DAYS, from the calendar items."""
    today = dt.date.today()
    cal = cal if cal is not None else calendar_items()
    keep = []
    for it in cal["items"]:
        if it["kind"] not in ("bill", "autopay"):
            continue
        d = dt.date.fromisoformat(it["date"])
        if today <= d <= today + dt.timedelta(days=BILL_WINDOW_DAYS):
            keep.append({"name": it["title"], "amount": it.get("amount", ""),
                         "due": it["date"], "days": (d - today).days,
                         "autopay": it["kind"] == "autopay", "note": it.get("note", ""),
                         "path": it.get("path", ""), "source": it.get("source", "")})
    keep.sort(key=lambda b: (b["due"], b["name"]))
    return keep[:10]


# ------------------------------------------------------------------ orage
# Things typed into the Orage calendar (XFCE's calendar app). Events and to-dos
# both count; a "bills" category makes it a bill, anything else a reminder.
ORAGE_FILE = config.ORAGE_FILE


def _ics_value(block, key):
    m = re.search(rf"^{key}(;[^:]*)?:(.*)$", block, flags=re.M)
    return (m.group(1) or "", m.group(2).strip()) if m else (None, None)


def _ics_when(params, value):
    """-> (date, 'HH:MM' or '') in local time, or (None, '')."""
    m = re.match(r"(\d{4})(\d{2})(\d{2})(?:T(\d{2})(\d{2})(\d{2})(Z?))?", value or "")
    if not m:
        return None, ""
    y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
    if not m.group(4):
        return dt.date(y, mo, d), ""
    t = dt.datetime(y, mo, d, int(m.group(4)), int(m.group(5)))
    if m.group(7):  # UTC -> local
        t = t.replace(tzinfo=dt.timezone.utc).astimezone().replace(tzinfo=None)
    # TZID times are taken as local: Orage writes this machine's own zone
    return t.date(), t.strftime("%H:%M")


def _ics_unescape(s):
    return (s or "").replace("\\n", "\n").replace("\\N", "\n").replace("\\,", ",").replace("\\;", ";").replace("\\\\", "\\")


def _repeat(first, rule, start, end):
    """Dates of a simple RRULE (FREQ, INTERVAL, COUNT, UNTIL) in [start, end]."""
    if not rule:
        return [first] if start <= first <= end else []
    parts = dict(p.split("=", 1) for p in rule.split(";") if "=" in p)
    freq, step = parts.get("FREQ", ""), int(parts.get("INTERVAL", "1") or 1)
    count = int(parts["COUNT"]) if parts.get("COUNT", "").isdigit() else None
    until, _ = _ics_when("", parts.get("UNTIL", ""))
    out, d, n = [], first, 0
    while d <= end and n < 2000:
        if until and d > until or count is not None and n >= count:
            break
        if d >= start:
            out.append(d)
        n += 1
        if freq == "DAILY":
            d = first + dt.timedelta(days=step * n)
        elif freq == "WEEKLY":
            d = first + dt.timedelta(weeks=step * n)
        elif freq in ("MONTHLY", "YEARLY"):
            y, m = _month_add(first.year, first.month, step * n * (12 if freq == "YEARLY" else 1))
            d = _day_in(y, m, first.day)
        else:
            break
    return out


def orage_items(start, end):
    try:
        with open(ORAGE_FILE, encoding="utf-8", errors="replace") as f:
            raw = f.read()
    except OSError:
        return []
    raw = re.sub(r"\r?\n[ \t]", "", raw)  # unfold continuation lines
    raw = re.sub(r"BEGIN:VALARM.*?END:VALARM", "", raw, flags=re.S)
    out = []
    for kind, block in re.findall(r"BEGIN:(VEVENT|VTODO)(.*?)END:\1", raw, flags=re.S):
        _, summary = _ics_value(block, "SUMMARY")
        if not summary:
            continue
        p, v = _ics_value(block, "DUE") if kind == "VTODO" else (None, None)
        if v is None:
            p, v = _ics_value(block, "DTSTART")
        first, hhmm = _ics_when(p, v)
        if first is None:
            continue
        cats = " ".join(c.lower() for c in re.findall(r"^CATEGORIES[^:]*:(.*)$", block, flags=re.M))
        _, status = _ics_value(block, "STATUS")
        done = kind == "VTODO" and ((status or "").upper() == "COMPLETED"
                                    or _ics_value(block, "COMPLETED")[1] is not None)
        _, desc = _ics_value(block, "DESCRIPTION")
        desc = _ics_unescape(desc)
        # a file or folder path in the description becomes the click target
        path = ""
        for tok in re.findall(r"(~?/[^\s,;]+)", desc):
            cand = os.path.expanduser(tok.rstrip("."))
            if os.path.exists(cand):
                path = cand
                break
        note = re.sub(r"\s+", " ", desc.replace(path, "") if path else desc).strip(" -·")
        _, rule = _ics_value(block, "RRULE")
        for d in _repeat(first, rule, start, end):
            out.append({"date": d.isoformat(), "time": hhmm,
                        "kind": "bill" if "bill" in cats else "reminder",
                        "title": _ics_unescape(summary), "note": note[:120], "path": path,
                        "done": done, "source": "orage"})
    return out


# --------------------------------------------------------------- calendar
CAL_MONTHS_BACK, CAL_MONTHS_AHEAD = 2, 3
DUE_RE = re.compile(r"(?:^|\s)@(\d{4}-)?(\d{1,2})-(\d{1,2})\b")
NOTE_DATE_RE = re.compile(r"(?<![\d-])(\d{1,2})-(\d{1,2})(?![\d-])")


def _md_date(today, m, d, year=None):
    """MM-DD with no year: this year, unless that is > 2 months ahead (then last year)."""
    try:
        if year:
            return dt.date(int(year), int(m), int(d))
        cand = dt.date(today.year, int(m), int(d))
        return cand.replace(year=today.year - 1) if (cand - today).days > 62 else cand
    except ValueError:
        return None


def _words(s):
    stop = {"bill", "bills", "payment", "due", "the", "and", "for"}
    return {w for w in re.findall(r"[a-z]{4,}", s.lower()) if w not in stop}


def task_dates(projects, today):
    """Open items with @MM-DD become 'task' entries; ticked items dated in their
    note ("| 11-30, ...") become 'done' entries on that day."""
    out = []
    for p in projects:
        for sec, items in p.get("sections", {}).items():
            for it in items:
                if not it.get("done") and it.get("due"):
                    out.append({"date": it["due"], "kind": "task", "title": it["text"],
                                "note": p["name"], "flag": it.get("flag"),
                                "line": it.get("line"), "source": "tasks"})
                elif it.get("done"):
                    m = NOTE_DATE_RE.search(it.get("note") or "")
                    d = _md_date(today, m.group(1), m.group(2)) if m else None
                    if d:
                        out.append({"date": d.isoformat(), "kind": "done", "title": it["text"],
                                    "note": p["name"], "source": "tasks"})
    return out


def work_days(start, end):
    """Commits per repo per day, as 'work' entries (repos one or two levels down)."""
    out = []
    repos = sorted(set(os.path.dirname(g) for pat in ("*/.git", "*/*/.git")
                       for g in glob.glob(os.path.join(PROJECTS_DIR, pat))))
    since = int(time.mktime(start.timetuple()))
    for repo in repos:
        log = _git(repo, "log", "--all", f"--since=@{since}", "--format=%cd%x09%s",
                   "--date=format:%Y-%m-%d")
        days = {}
        for ln in log.splitlines():
            if "\t" in ln:
                d, s = ln.split("\t", 1)
                days.setdefault(d, []).append(s)
        name = os.path.relpath(repo, PROJECTS_DIR)
        for d, subjects in days.items():
            if d > end.isoformat():
                continue
            n = len(subjects)
            out.append({"date": d, "kind": "work", "title": f"{name} · {n} commit{'s' if n != 1 else ''}",
                        "note": subjects[0][:80], "path": repo, "source": "git"})
    return out


def calendar_items(projects=None):
    today = dt.date.today()
    y, m = _month_add(today.year, today.month, -CAL_MONTHS_BACK)
    start = dt.date(y, m, 1)
    y, m = _month_add(today.year, today.month, CAL_MONTHS_AHEAD + 1)
    end = dt.date(y, m, 1) - dt.timedelta(days=1)

    items = []
    csv_bills = []
    for b in bill_rows():
        for d in bill_dates(b, start, end):
            it = {"date": d.isoformat(), "kind": "autopay" if b["autopay"] else "bill",
                  "title": b["name"], "amount": b["amount"], "note": b["notes"][:120],
                  "path": b["path"], "source": "subscriptions"}
            items.append(it)
            csv_bills.append(it)
    for it in orage_items(start, end):
        # an Orage bill that is already in subscriptions.csv (same day, a shared word) is the same bill
        if it["kind"] == "bill" and any(c["date"] == it["date"] and _words(c["title"]) & _words(it["title"])
                                        for c in csv_bills):
            continue
        items.append(it)
    items += meds.calendar_items(start, end, today)
    items += task_dates(projects if projects is not None else parse_tasks(), today)
    items += work_days(start, today)
    order = {"bill": 0, "autopay": 1, "med": 2, "task": 2, "reminder": 3, "done": 4, "work": 5}
    items.sort(key=lambda i: (i["date"], order.get(i["kind"], 9), i.get("time", ""), i["title"]))
    return {"start": start.isoformat(), "end": end.isoformat(), "today": today.isoformat(),
            "items": items}


# ---------------------------------------------------------------- accounts
STALE_DAYS = 7


def _money(s):
    """'$1,234.50' -> 1234.5; '(12.00)' or '-12' -> negative; '' -> None."""
    t = str(s or "").strip().replace("$", "").replace(",", "")
    if not t:
        return None
    neg = t.startswith("(") and t.endswith(")")
    t = t.strip("()")
    try:
        v = float(t)
    except ValueError:
        return None
    return -v if neg else v


def account_balances():
    """Rows of ~/projects/money/accounts.csv. Balances are typed in by hand:
    name, owner, kind, balance, as_of (YYYY-MM-DD), notes. No account numbers."""
    path = os.path.join(MONEY_DIR, "accounts.csv")
    try:
        with open(path, newline="", encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
    except OSError:
        return {"accounts": [], "total": None, "by_owner": {}}
    today = dt.date.today()
    accounts, total, by_owner, any_bal = [], 0.0, {}, False
    for r in rows:
        name = (r.get("name") or "").strip()
        if not name or name.upper().startswith("EXAMPLE"):
            continue
        bal = _money(r.get("balance"))
        age = None
        try:
            age = (today - dt.date.fromisoformat((r.get("as_of") or "").strip())).days
        except ValueError:
            pass
        owner = (r.get("owner") or "").strip().lower()
        accounts.append({"name": name, "owner": owner, "kind": (r.get("kind") or "").strip().lower(),
                         "balance": bal, "age_days": age, "stale": age is None or age > STALE_DAYS})
        if bal is not None:
            any_bal = True
            total += bal
            by_owner[owner or "other"] = round(by_owner.get(owner or "other", 0.0) + bal, 2)
    return {"accounts": accounts, "total": round(total, 2) if any_bal else None,
            "by_owner": by_owner}


# -------------------------------------------------------------------- main
# ----------------------------------------------------------------- reviews
REVIEWS_DIR = config.REVIEWS_DIR


def reviews():
    """Weekly review files (newest first), written by weekly.py."""
    found = []
    for root, _, files in os.walk(REVIEWS_DIR):
        for f in files:
            if re.match(r"\d{4}-\d{2}-\d{2}-week-\d+\.md$", f):
                found.append(os.path.join(root, f))
    found.sort(key=os.path.basename, reverse=True)
    return {"dir": REVIEWS_DIR, "count": len(found), "latest": found[0] if found else ""}


# ------------------------------------------------------------ extra panes
# A pane file is data only (no code runs): {"schema":1,"id","title","badge","generated",
# "stale_after","rows":[{"label","value","tag"?,"level"?}],"note"}. See examples/panes/.
PANES_DIR = config.PANES_DIR
PANE_MAX_FILES = 4
PANE_MAX_BYTES = 32 * 1024
PANE_MAX_ROWS = 12
PANE_LEVELS = ("", "ok", "warn", "bad")


def _cut(v, n):
    s = "" if v is None else str(v)
    s = "".join(ch for ch in s if ch.isprintable())
    return s if len(s) <= n else s[: n - 1] + "…"


def _read_pane(path, roadmap=False):
    """One pane file, or None. Must be ours, not group/world-writable, small, schema 1."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | getattr(os, "O_NOFOLLOW", 0))
    except OSError:
        return None
    try:
        st = os.fstat(fd)
        if (not stat.S_ISREG(st.st_mode) or st.st_uid != os.getuid()
                or st.st_mode & 0o022 or st.st_size > PANE_MAX_BYTES):
            return None
        with os.fdopen(fd, "rb") as f:
            fd = None
            raw = f.read(PANE_MAX_BYTES + 1)
    except OSError:
        return None
    finally:
        if fd is not None:
            os.close(fd)
    if len(raw) > PANE_MAX_BYTES:
        return None
    try:
        d = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return None
    if not isinstance(d, dict) or d.get("schema") != 1:
        return None
    if roadmap:
        project = {"id": os.path.basename(path), "title": _cut(d.get("title"), 48)}
        for key in ("now", "next", "later", "done", "family"):
            items = d.get(key)
            project[key] = [_cut(item, 180) for item in items[:20]
                            if isinstance(item, str) and item.strip()] if isinstance(items, list) else []
        return project if project["title"] else None
    rows = []
    for r in (d.get("rows") if isinstance(d.get("rows"), list) else [])[:PANE_MAX_ROWS]:
        if not isinstance(r, dict):
            continue
        level = r.get("level") if r.get("level") in PANE_LEVELS else ""
        rows.append({"label": _cut(r.get("label"), 40), "value": _cut(r.get("value"), 16),
                     "tag": _cut(r.get("tag"), 16), "level": level})
    num = lambda v: int(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and v >= 0 else 0
    name = os.path.basename(path)[: -len(".pane.json")]
    return {"id": _cut(d.get("id") or name, 24), "title": _cut(d.get("title") or name, 24),
            "badge": _cut(d.get("badge"), 16), "note": _cut(d.get("note"), 40),
            "generated": num(d.get("generated")), "stale_after": num(d.get("stale_after")),
            "rows": rows}


def extra_panes(folder=None):
    """Up to PANE_MAX_FILES panes from DASH_PANES/*.pane.json, sorted by file name."""
    folder = PANES_DIR if folder is None else folder
    if not folder or not os.path.isdir(folder):
        return []
    out = []
    for path in sorted(glob.glob(os.path.join(folder, "*.pane.json")))[:PANE_MAX_FILES]:
        p = _read_pane(path)
        if p:
            out.append(p)
    return out


# -------------------------------------------------------------------- main
def roadmaps(folder=None):
    folder = config.ROADMAPS_DIR if folder is None else folder
    if not folder:
        return []
    paths = sorted(glob.glob(os.path.join(folder, "*.roadmap.json")))[:32]
    return [project for path in paths if (project := _read_pane(path, roadmap=True))]


def collect():
    tasks = parse_tasks()
    cal = calendar_items(tasks)
    return {
        "generated": int(time.time()),
        "title": config.get("DASH_TITLE", "retromac://dashboard")[:60],
        "tasks": tasks,
        "repos": git_status(),
        "status_files": status_files(),
        "memory": memory_lines(),
        "bills": upcoming_bills(cal),
        "calendar": cal,
        "reviews": reviews(),
        "money": account_balances(),
        "meds": meds.meds_block(),
        "hw": hardware.snapshot(),
        "ai": aiusage.block(),
        "panes": extra_panes(),
        "roadmaps": roadmaps(),
        # for the help tab's clickable file names
        "paths": {"here": HERE, "tasks": TASKS_FILE, "money": MONEY_DIR, "orage": ORAGE_FILE,
                  "reviews": REVIEWS_DIR,
                  "config": config.CONFIG_FILE},
    }


if __name__ == "__main__":
    data = collect()
    if "--once" in sys.argv or sys.stdout.isatty():
        json.dump(data, sys.stdout, indent=2)
        sys.stdout.write("\n")
    else:
        json.dump(data, sys.stdout)
