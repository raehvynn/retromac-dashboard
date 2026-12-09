#!/usr/bin/env python3
"""Sync tasks.md with what has actually happened since the last sync.

Gathers recent activity (git commits in DASH_PROJECTS, changed Claude memory
notes, and what you typed into Claude Code sessions), asks Claude (headless,
no tools) to tick finished items and add new ones, checks the answer, backs
up tasks.md and writes the new version.

Safety rules, enforced in code, not just asked for:
  - never drops an open item: every open item's text must still be there
    (ticked, moved or with a new note is fine)
  - never re-adds something you deleted (tasks-trash.md is passed in)
  - aborts if tasks.md changed while Claude was thinking (you clicked/edited)
  - skips the Claude call entirely when there is no new activity
  - backup of the old file in ~/.cache/retromac-dashboard/backups (last 30 kept)

  sync.py            sync now (no-op if nothing new)
  sync.py --force    ask Claude even if nothing new happened
  sync.py --dry-run  print the proposed tasks.md, write nothing

Off unless DASH_CLAUDE=1 (asked by install-autostart.sh): it sends your recent
activity to Claude and spends tokens. Needs Claude Code (`claude`) installed.

Prints one JSON line at the end: {"ok", "changed", "summary", "log"}.
Model: DASH_SYNC_MODEL (default sonnet).
"""
import datetime as dt
import glob
import json
import os
import re
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import collect  # noqa: E402
import config  # noqa: E402
import meds  # noqa: E402
import taskedit  # noqa: E402

HOME = os.path.expanduser("~")
TASKS = taskedit.TASKS_FILE
TRASH = taskedit.TRASH_FILE
CACHE = os.path.join(HOME, ".cache", "retromac-dashboard")
STATE = os.path.join(CACHE, "sync-state.json")
BACKUPS = os.path.join(CACHE, "backups")
LOG = os.path.join(HERE, "sync-log.md")
MEMORY_DIR = config.MEMORY_DIR
TRANSCRIPTS = config.TRANSCRIPTS_DIR
MODEL = config.get("DASH_SYNC_MODEL", "sonnet")
CLAUDE = shutil.which("claude") or os.path.join(HOME, ".local", "bin", "claude")
FIRST_LOOKBACK = 2 * 86400  # first ever run looks back two days


def load_state():
    try:
        with open(STATE) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def save_state(st):
    os.makedirs(CACHE, exist_ok=True)
    with open(STATE, "w") as f:
        json.dump(st, f)


# ------------------------------------------------------------ activity
def git_activity(since, until=None, per_repo=15):
    out = []
    roots = glob.glob(os.path.join(collect.PROJECTS_DIR, "*", ".git")) + \
        glob.glob(os.path.join(collect.PROJECTS_DIR, "*", "*", ".git"))
    for g in sorted(roots):
        repo = os.path.dirname(g)
        log = collect._git(repo, "log", "--all", f"--since=@{int(since)}",
                           *([f"--until=@{int(until)}"] if until else []),
                           "--format=%cd  %s", "--date=format:%m-%d %H:%M")
        lines = [ln for ln in log.splitlines() if ln.strip()][:per_repo]
        if lines:
            out.append("== " + os.path.relpath(repo, collect.PROJECTS_DIR) + "\n" + "\n".join(lines))
    return "\n".join(out)


def memory_activity(since, until=None):
    out = []
    for p in sorted(glob.glob(os.path.join(MEMORY_DIR, "*.md"))):
        if os.path.basename(p) == "MEMORY.md" or os.path.getmtime(p) <= since:
            continue
        if until and os.path.getmtime(p) > until:
            continue
        with open(p, encoding="utf-8", errors="replace") as f:
            body = f.read()
        out.append(f"== {os.path.basename(p)}\n{body[:4000]}")
    return "\n\n".join(out)


def _prompt_text(msg):
    c = (msg.get("message") or {}).get("content")
    if isinstance(c, str):
        return c
    if isinstance(c, list):
        return "\n".join(p.get("text", "") for p in c if isinstance(p, dict) and p.get("type") == "text")
    return ""


def prompt_activity(since, limit=60, until=None, width=500):
    """What the user typed into Claude Code sessions since `since`."""
    found = []
    for p in glob.glob(os.path.join(TRANSCRIPTS, "*", "*.jsonl")):
        try:
            if os.path.getmtime(p) <= since:
                continue
            with open(p, encoding="utf-8", errors="replace") as f:
                for ln in f:
                    if '"type":"user"' not in ln:
                        continue
                    try:
                        m = json.loads(ln)
                    except ValueError:
                        continue
                    if m.get("type") != "user" or m.get("isMeta") or m.get("isSidechain"):
                        continue
                    ts = m.get("timestamp") or ""
                    try:
                        t = dt.datetime.fromisoformat(ts.replace("Z", "+00:00")).timestamp()
                    except ValueError:
                        continue
                    if t <= since or (until and t > until):
                        continue
                    text = _prompt_text(m).strip()
                    # skip tool results, slash-command wrappers and system notes
                    if not text or text.startswith("<") or text.startswith("[Request interrupted"):
                        continue
                    if meds.is_private(text):  # health details never go to `claude -p`
                        continue
                    found.append((t, re.sub(r"\s+", " ", text)[:width]))
        except OSError:
            continue
    found.sort()
    return "\n".join(dt.datetime.fromtimestamp(t).strftime("%m-%d %H:%M") + "  " + s
                     for t, s in found[-limit:])


# ------------------------------------------------------------- checks
def open_items(text):
    """Texts of unticked items (what sync must never lose)."""
    out = set()
    for ln in text.splitlines():
        m = taskedit.ITEM_RE.match(ln)
        if m and m.group(2) == " ":
            out.add(taskedit.item_text(ln).lower())
    return out


def all_items(text):
    return {taskedit.item_text(ln).lower() for ln in text.splitlines() if taskedit.ITEM_RE.match(ln)}


def validate(old, new):
    if not new.startswith("# Tasks"):
        return "answer does not start with '# Tasks'"
    if "<!--" not in new:
        return "header comment was dropped"
    lost = open_items(old) - all_items(new)
    if lost:
        return "would drop open items: " + "; ".join(sorted(lost)[:5])
    if len(new) > 3 * len(old) + 4000:
        return "answer is suspiciously long"
    return None


# ------------------------------------------------------------- prompt
INSTRUCTIONS = """You maintain a personal to-do list file (tasks.md) for one person.
Below: the current file, lines they deleted on purpose, and their activity since the last sync
(git commits, notes saved by their Claude assistant, and things they typed to Claude).

Update the file so it reflects reality:
- Tick ([x]) items that the activity clearly shows are finished, and add a short dated note
  after `|` like "| 11-30". Only tick when the evidence is clear.
- Add new open items for new work, plans or follow-ups that the activity clearly shows and the
  list does not have yet. Put them in the right `## Project` / `### Now|Next|Waiting`.
  New projects are fine. Keep items short (under ~90 chars) with detail after `|`.
- If they said something is parked, scrapped or "back burner", move it under `## Back Burner`.
- Never remove or reword existing open items (you may tick them, move them, or change the note).
- Never re-add anything listed in DELETED.
- Keep the header comment, the format and their wording exactly. Do not reorder for style.
- When in doubt, leave it alone. No change at all is a fine answer.

Reply with exactly two blocks and nothing else:
<<<TASKS
(the complete new tasks.md)
TASKS>>>
<<<LOG
(one line per change, e.g. "ticked: X" / "added: Y (Project/Next)" / "moved: Z -> Back Burner"; or "no changes")
LOG>>>
"""


def build_prompt(tasks, trash, git, mem, prompts):
    today = dt.date.today().strftime("%a %Y-%m-%d")
    parts = [INSTRUCTIONS, f"Today is {today}.",
             "=== tasks.md ===\n" + tasks,
             "=== DELETED (do not re-add) ===\n" + (trash or "(none)"),
             "=== git commits ===\n" + (git or "(none)"),
             "=== assistant notes changed ===\n" + (mem or "(none)"),
             "=== what they typed to Claude ===\n" + (prompts or "(none)")]
    return "\n\n".join(parts)


def ask_claude(prompt):
    cmd = [CLAUDE, "-p", "--model", MODEL, "--tools", "", "--no-session-persistence",
           "--setting-sources", "", "--output-format", "text"]
    r = subprocess.run(cmd, input=prompt, capture_output=True, text=True, timeout=600,
                       cwd=CACHE, env={**os.environ, "CLAUDE_DASHBOARD_SYNC": "1"})
    if r.returncode != 0:
        raise RuntimeError((r.stderr or r.stdout or "claude failed").strip()[:300])
    return r.stdout


def block(text, name):
    m = re.search(rf"<<<{name}\n(.*?)\n?{name}>>>", text, re.S)
    return m.group(1) if m else None


# --------------------------------------------------------------- main
def result(ok, changed, summary, log=""):
    print(json.dumps({"ok": ok, "changed": changed, "summary": summary, "log": log}))
    return 0 if ok else 1


def claude_ready():
    """None when the Claude features may run, else the reason they can't."""
    if not config.on("DASH_CLAUDE"):
        return "Claude features are off (set DASH_CLAUDE=1)"
    if not os.path.exists(CLAUDE):
        return "Claude Code (claude) is not installed"
    return None


def main():
    force = "--force" in sys.argv
    dry = "--dry-run" in sys.argv
    why_not = claude_ready()
    if why_not:
        return result(False, False, why_not)
    os.makedirs(CACHE, exist_ok=True)
    st = load_state()
    now = time.time()
    since = st.get("last_sync", now - FIRST_LOOKBACK)

    git, mem, prompts = git_activity(since), memory_activity(since), prompt_activity(since)
    if not (git or mem or prompts) and not force:
        if not dry:
            st["last_sync"] = now
            save_state(st)
        return result(True, False, "nothing new")

    with open(TASKS, encoding="utf-8") as f:
        old = f.read()
    mtime = os.path.getmtime(TASKS)
    trash = ""
    if os.path.exists(TRASH):
        with open(TRASH, encoding="utf-8") as f:
            trash = "\n".join(ln for ln in f.read().splitlines() if taskedit.ITEM_RE.match(ln))

    try:
        answer = ask_claude(build_prompt(old, trash, git, mem, prompts))
    except (RuntimeError, OSError, subprocess.TimeoutExpired) as e:
        return result(False, False, "claude: " + str(e)[:120])

    new, log = block(answer, "TASKS"), (block(answer, "LOG") or "").strip()
    if new is None:
        return result(False, False, "claude's answer had no TASKS block")
    new = new.rstrip("\n") + "\n"
    why = validate(old, new)
    if why:
        with open(os.path.join(CACHE, "rejected-proposal.md"), "w") as f:
            f.write(new)
        return result(False, False, "rejected: " + why, log)

    if dry:
        sys.stderr.write(new)
        return result(True, new != old, "dry run", log)

    changed = new != old
    if changed:
        if os.path.getmtime(TASKS) != mtime:
            return result(False, False, "tasks.md changed during sync, try again", log)
        os.makedirs(BACKUPS, exist_ok=True)
        stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
        shutil.copy2(TASKS, os.path.join(BACKUPS, f"tasks-{stamp}.md"))
        for old_backup in sorted(glob.glob(os.path.join(BACKUPS, "tasks-*.md")))[:-30]:
            os.unlink(old_backup)
        taskedit._write(TASKS, new.splitlines(keepends=True))
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(f"\n## {dt.datetime.now():%Y-%m-%d %H:%M}\n{log or '(no log)'}\n")

    st["last_sync"] = now
    save_state(st)
    n = len([ln for ln in log.splitlines() if ln.strip() and ln.strip().lower() != "no changes"]) if changed else 0
    return result(True, changed, f"{n} change{'s' if n != 1 else ''}" if changed else "no changes", log)


if __name__ == "__main__":
    sys.exit(main())
