#!/usr/bin/env python3
"""Weekly review: one markdown file per finished week (Mon-Sun), kept forever in
DASH_REVIEWS/<year>/<monday>-week-<nn>.md (default ~/documents/weekly-reviews), plus a README.md index.

Gathers the week's activity (same sources as sync.py: git commits, Claude
memory notes, what you typed to Claude; plus items ticked on the list, list
changes from sync-log.md, deleted lines, bills and Orage reminders), asks
Claude (headless, no tools) to write a short sorted review, then appends the
raw lists so nothing is lost to summarising.

  weekly.py                     last finished week (skips it if the file exists)
  weekly.py --week 2026-11-23   the week containing that date
  weekly.py --force             rewrite an existing file
  weekly.py --dry-run           print it, write nothing

The dashboard runs it on its own once a finished week has no file yet, but only
when DASH_CLAUDE=1 (it sends that week's activity to Claude).
Prints one JSON line at the end: {"ok", "summary", "path"}.
Folder: DASH_REVIEWS (default ~/documents/weekly-reviews).
"""
import datetime as dt
import json
import os
import re
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import collect  # noqa: E402
import sync  # noqa: E402
import taskedit  # noqa: E402

REVIEWS = collect.REVIEWS_DIR


def week_of(day):
    monday = day - dt.timedelta(days=day.weekday())
    return monday, monday + dt.timedelta(days=6)


def review_path(monday):
    wk = monday.isocalendar()[1]
    return os.path.join(REVIEWS, f"{monday:%Y}", f"{monday:%Y-%m-%d}-week-{wk:02d}.md")


def last_finished_week(today=None):
    today = today or dt.date.today()
    return week_of(today - dt.timedelta(days=7))[0]


def _ts(d):
    return time.mktime(d.timetuple())


def _in(d, a, b):
    return d is not None and a <= d <= b


# ------------------------------------------------------------ gathering
def ticked(monday, sunday):
    """Ticked items whose note carries a date in the week, by project."""
    out = {}
    for p in collect.parse_tasks():
        for items in p["sections"].values():
            for it in items:
                if not it["done"]:
                    continue
                m = collect.NOTE_DATE_RE.search(it["note"] or "")
                d = collect._md_date(sunday, m.group(1), m.group(2)) if m else None
                if _in(d, monday, sunday):
                    out.setdefault(p["name"], []).append(f"{d:%m-%d}  {it['text']}" + (f"  ({it['note']})" if it["note"] else ""))
    return out


def open_now():
    """Open Now items and flagged items, by project (the carry-over)."""
    out = {}
    for p in collect.parse_tasks():
        if p.get("parked"):
            continue
        for sec, items in p["sections"].items():
            for it in items:
                if not it["done"] and (sec == "Now" or it["flag"]):
                    out.setdefault(p["name"], []).append(("! " if it["flag"] else "") + it["text"])
    return out


def sync_log(monday, sunday):
    try:
        text = open(sync.LOG, encoding="utf-8").read()
    except OSError:
        return ""
    keep = []
    for head, body in re.findall(r"^## (\d{4}-\d{2}-\d{2}) [\d:]+\n(.*?)(?=^## |\Z)", text, flags=re.M | re.S):
        if _in(dt.date.fromisoformat(head), monday, sunday):
            keep.append(f"{head[5:]}: " + "; ".join(ln.strip() for ln in body.splitlines() if ln.strip()))
    return "\n".join(keep)


def deleted(monday, sunday):
    try:
        text = open(taskedit.TRASH_FILE, encoding="utf-8").read()
    except OSError:
        return ""
    keep = []
    for day, proj, line in re.findall(r"<!-- (\d{4}-\d{2}-\d{2}) [\d:]+ · (.*?) -->\n(.*)", text):
        if _in(dt.date.fromisoformat(day), monday, sunday):
            keep.append(f"{day[5:]}  [{proj}] {taskedit.item_text(line) or line.strip()}")
    return "\n".join(keep)


def dated_items(monday, sunday):
    """Bills, reminders and due tasks in the week and the three weeks after it."""
    cal = collect.calendar_items()
    end = sunday + dt.timedelta(days=21)
    out = []
    for it in cal["items"]:
        d = dt.date.fromisoformat(it["date"])
        if it["kind"] in ("bill", "autopay", "reminder", "task") and _in(d, monday, end):
            amt = f" ${it['amount']}" if it.get("amount") else ""
            out.append(f"{d:%a %m-%d}  {it['kind']}: {it['title']}{amt}" + (f"  ({it['note']})" if it.get("note") else ""))
    return "\n".join(out)


def gather(monday, sunday):
    since, until = _ts(monday), _ts(sunday + dt.timedelta(days=1))
    return {
        "ticked": ticked(monday, sunday),
        "open": open_now(),
        "sync_log": sync_log(monday, sunday),
        "deleted": deleted(monday, sunday),
        "dates": dated_items(monday, sunday),
        "git": sync.git_activity(since, until, per_repo=80),
        # current versions of notes touched since the week began (they carry their own dates)
        "memory": sync.memory_activity(since),
        "prompts": sync.prompt_activity(since, limit=400, until=until, width=300),
    }


# --------------------------------------------------------------- prompt
INSTRUCTIONS = """You write a weekly review for one person: a record they will skim later to
remember what happened. They usually have several projects going at once. Below is everything
logged for ONE week.

Write markdown, plain words, short bullets, no filler or praise. Exactly this shape:

# Week {wk} · {span}
> one sentence: what this week was mostly about

## Highlights
3-6 bullets: the things they would most want to remember (shipped, decided, started, fixed).

## By project
One `### Project` per project that had activity, busiest first. Under each, only the
lines that apply, each a short bullet:
- **Done:** ...
- **Moved forward:** ...
- **Started / new:** ...
- **Decided / parked / dropped:** ...

## Money
Bills, payments, accounts, pricing. Skip the section if nothing happened.

## Coming up
What is open and what is due in the next three weeks (from OPEN NOW and DATES), most urgent first.

Rules: only use what the logs show; dates as "Mon 11-23"; keep project names as the list has
them; no guessing about people's feelings; under 700 words. The "what they typed" lines are
raw prompts: use them for context, never quote them at length. Output only the markdown."""


def _block(title, body):
    if isinstance(body, dict):
        body = "\n".join(f"[{k}]\n" + "\n".join("- " + x for x in v) for k, v in body.items())
    return f"=== {title} ===\n" + (body.strip() if body and body.strip() else "(none)")


def build_prompt(monday, sunday, g):
    wk = monday.isocalendar()[1]
    span = f"{monday:%b} {monday.day} – {sunday:%b} {sunday.day}, {sunday.year}"
    return "\n\n".join([
        INSTRUCTIONS.replace("{wk}", str(wk)).replace("{span}", span),
        f"The week: Mon {monday} to Sun {sunday}.",
        _block("TICKED OFF ON THE LIST", g["ticked"]),
        _block("LIST CHANGES (sync log)", g["sync_log"]),
        _block("REMOVED FROM THE LIST", g["deleted"]),
        _block("OPEN NOW (current list)", g["open"]),
        _block("DATES (bills, reminders, due tasks)", g["dates"]),
        _block("GIT COMMITS", g["git"]),
        _block("ASSISTANT NOTES (current versions)", g["memory"]),
        _block("WHAT THEY TYPED TO CLAUDE", g["prompts"]),
    ])


def appendix(g):
    out = ["", "---", "", "## Appendix (raw, not summarised)", ""]
    if g["ticked"]:
        out.append("### Ticked off")
        for proj, items in g["ticked"].items():
            out.append(f"**{proj}**")
            out += [f"- {x}" for x in items]
            out.append("")
    if g["sync_log"]:
        out += ["### List changes (sync)", ""] + [f"- {x}" for x in g["sync_log"].splitlines()] + [""]
    if g["deleted"]:
        out += ["### Removed from the list", ""] + [f"- {x}" for x in g["deleted"].splitlines()] + [""]
    if g["git"]:
        out += ["### Commits", "", "```", g["git"], "```", ""]
    return "\n".join(out)


# ---------------------------------------------------------------- index
def write_index():
    rows = []
    for root, _, files in os.walk(REVIEWS):
        for f in files:
            if not re.match(r"\d{4}-\d{2}-\d{2}-week-\d+\.md$", f):
                continue
            p = os.path.join(root, f)
            title, gist = f[:-3], ""
            with open(p, encoding="utf-8") as fh:
                for ln in fh:
                    if ln.startswith("# ") and title == f[:-3]:
                        title = ln[2:].strip()
                    elif ln.startswith("> "):
                        gist = ln[2:].strip()
                        break
            rows.append((f, os.path.relpath(p, REVIEWS), title, gist))
    rows.sort(reverse=True)
    lines = ["# Weekly reviews", "",
             "One file per week, newest first. Written by the dashboard's `weekly.py`",
             "(RetroMac Dashboard). Regenerated on each run: don't edit this list.", ""]
    year = None
    for f, rel, title, gist in rows:
        if f[:4] != year:
            year = f[:4]
            lines += [f"## {year}", ""]
        lines.append(f"- [{title}]({rel})" + (f" — {gist}" if gist else ""))
    with open(os.path.join(REVIEWS, "README.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")


# ----------------------------------------------------------------- main
def result(ok, summary, path=""):
    print(json.dumps({"ok": ok, "summary": summary, "path": path}))
    return 0 if ok else 1


def main():
    args = sys.argv[1:]
    force, dry = "--force" in args, "--dry-run" in args
    if "--week" in args:
        monday = week_of(dt.date.fromisoformat(args[args.index("--week") + 1]))[0]
    else:
        monday = last_finished_week()
    sunday = monday + dt.timedelta(days=6)
    if sunday >= dt.date.today():
        return result(False, f"week of {monday} is not over yet")
    path = review_path(monday)
    if os.path.exists(path) and not (force or dry):
        return result(True, "already written", path)

    why_not = sync.claude_ready()
    if why_not:
        return result(False, why_not)
    g = gather(monday, sunday)
    if not any(g[k] for k in ("ticked", "sync_log", "git", "memory", "prompts")):
        return result(True, "nothing logged that week")
    try:
        text = sync.ask_claude(build_prompt(monday, sunday, g)).strip()
    except (RuntimeError, OSError, subprocess.TimeoutExpired) as e:
        return result(False, "claude: " + str(e)[:120])
    text = re.sub(r"^```(?:markdown)?\n|\n```$", "", text).strip()
    if not text.startswith("# Week"):
        return result(False, "claude's answer did not start with '# Week'")
    doc = text + "\n" + appendix(g) + f"\n_Generated {dt.datetime.now():%Y-%m-%d %H:%M}._\n"
    if dry:
        sys.stderr.write(doc)
        return result(True, "dry run", path)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        fh.write(doc)
    os.replace(tmp, path)
    write_index()
    return result(True, f"week {monday.isocalendar()[1]} written", path)


if __name__ == "__main__":
    sys.exit(main())
