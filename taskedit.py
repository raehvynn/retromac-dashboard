#!/usr/bin/env python3
"""Small, safe edits to tasks.md from the dashboard: tick/untick and delete.

Every edit names the line number the dashboard saw AND the item text, so a
file that changed in the meantime is never edited blind: if the line no longer
matches, the item is looked up by its text, and the edit is refused when that
text is missing or appears more than once.

Deleted lines are appended to tasks-trash.md (date-stamped), so nothing is lost.

  taskedit.py toggle <line> <text>
  taskedit.py delete <line> <text>
  taskedit.py add <project> <section> <text> [note]
"""
import datetime as dt
import os
import re
import sys
import tempfile
import fcntl
import functools
import inspect

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import config  # noqa: E402

TASKS_FILE = config.path("DASH_TASKS", os.path.join(HERE, "tasks.md"))
EXAMPLE_FILE = os.path.join(HERE, "tasks.example.md")


def seed():
    """A fresh clone has no tasks.md (it is git-ignored): start one from the example,
    private to you, so clicks and sync have a real file to edit."""
    if os.path.exists(TASKS_FILE) or not os.path.exists(EXAMPLE_FILE):
        return
    with open(EXAMPLE_FILE, encoding="utf-8") as f:
        text = f.read()
    fd = os.open(TASKS_FILE, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(text)


try:
    seed()
except OSError:
    pass

TRASH_FILE = os.path.join(os.path.dirname(TASKS_FILE), "tasks-trash.md")

ITEM_RE = re.compile(r"^(\s*[-*]\s+\[)([ xX])(\]\s+)(.*)$")


def item_text(line):
    """The text the dashboard shows for a task line (no flag, no note), else None."""
    m = ITEM_RE.match(line.rstrip("\n"))
    if not m:
        return None
    body = m.group(4).strip()
    if body.startswith("!"):
        body = body[1:].strip()
    return body.split("|", 1)[0].strip()


def _find(lines, line_no, text):
    """Index of the line to edit, or raise ValueError."""
    i = line_no - 1
    if 0 <= i < len(lines) and item_text(lines[i]) == text:
        return i
    hits = [k for k, ln in enumerate(lines) if item_text(ln) == text]
    if len(hits) == 1:
        return hits[0]
    raise ValueError("task not found" if not hits else "task text is not unique")


def _write(path, lines):
    d = os.path.dirname(path)
    fd, tmp = tempfile.mkstemp(prefix=".tasks.", dir=d)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.writelines(lines)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _read(path):
    with open(path, encoding="utf-8") as f:
        return f.readlines()


def locked(fn):
    """Serialize short edits and peer installs, never network calls."""
    @functools.wraps(fn)
    def run(*args, **kwargs):
        bound = inspect.signature(fn).bind(*args, **kwargs)
        bound.apply_defaults()
        path = bound.arguments["path"]
        with open(str(path) + ".lock", "a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            return fn(*args, **kwargs)
    return run


@locked
def install(expected, replacement, path=TASKS_FILE):
    lines = _read(path)
    if "".join(lines) != expected:
        raise ValueError("tasks changed, retry")
    if not replacement.startswith("# Tasks") or "## " not in replacement:
        raise ValueError("invalid task list")
    _write(path, replacement.splitlines(True))


@locked
def edit(line_no, text, old_note, old_flag, new_text, note, flag, path=TASKS_FILE):
    lines = _read(path)
    i = _find(lines, line_no, text)
    m = ITEM_RE.match(lines[i].rstrip("\n"))
    body = m.group(4).strip()
    if body.partition("|")[2].strip() != old_note or body.startswith("!") != old_flag or "<!--" in body:
        raise ValueError("task changed or contains a comment, check tasks.md")
    new_text, note = new_text.strip(), note.strip()
    if (not new_text or new_text.startswith("!") or "|" in new_text
            or any(c in new_text + note for c in ("\r", "\n", "<!--", "\x00"))):
        raise ValueError("use a single title without a leading ! or |")
    lines[i] = (m.group(1) + m.group(2) + m.group(3) + ("! " if flag else "")
                + new_text + (" | " + note if note else "") + "\n")
    _write(path, lines)


@locked
def toggle(line_no, text, path=TASKS_FILE):
    lines = _read(path)
    i = _find(lines, line_no, text)
    m = ITEM_RE.match(lines[i].rstrip("\n"))
    mark = " " if m.group(2).lower() == "x" else "x"
    lines[i] = m.group(1) + mark + m.group(3) + m.group(4) + "\n"
    _write(path, lines)
    return mark == "x"


@locked
def delete(line_no, text, path=TASKS_FILE):
    lines = _read(path)
    i = _find(lines, line_no, text)
    removed = lines.pop(i)
    # remember which project it came from, for the trash log
    project = next((ln[3:].strip() for ln in reversed(lines[:i]) if ln.startswith("## ")), "?")
    stamp = dt.datetime.now().strftime("%Y-%m-%d %H:%M")
    new_trash = not os.path.exists(TRASH_FILE)
    with open(TRASH_FILE, "a", encoding="utf-8") as f:
        if new_trash:
            f.write("# Deleted tasks\n\nLines removed from the dashboard. Paste one back into tasks.md to restore it.\n\n")
        f.write(f"<!-- {stamp} · {project} -->\n{removed.rstrip()}\n")
    _write(path, lines)


@locked
def add(project, section, text, note="", path=TASKS_FILE):
    """Append one open item under `## project` / `### section` (both created if missing;
    a new project goes above `## Back Burner`). Refuses an item whose text already exists."""
    text = " ".join(str(text).split()).replace("|", "/")
    note = " ".join(str(note).split()).replace("|", "/")
    if not text:
        raise ValueError("empty task")
    lines = _read(path)
    if any(item_text(ln) == text for ln in lines):
        raise ValueError("task already on the list")
    new = "- [ ] " + text + (" | " + note if note else "") + "\n"
    head = next((i for i, ln in enumerate(lines) if ln.startswith("## ") and ln[3:].strip() == project), None)
    if head is None:
        at = next((i for i, ln in enumerate(lines) if re.match(r"##\s+back ?burner", ln, re.I)), len(lines))
        block = ["## %s\n" % project, "\n", "### %s\n" % section, new, "\n"]
        if at == len(lines) and lines and not lines[-1].endswith("\n"):
            lines[-1] += "\n"
        if at == len(lines) and lines and lines[-1].strip():
            block.insert(0, "\n")
        lines[at:at] = block
    else:
        end = next((i for i in range(head + 1, len(lines)) if lines[i].startswith("## ")), len(lines))
        sec = next((i for i in range(head + 1, end)
                    if lines[i].startswith("### ") and lines[i][4:].strip().lower() == section.lower()), None)
        if sec is None:
            at = end
            while at > head + 1 and not lines[at - 1].strip():
                at -= 1
            lines[at:at] = ["\n", "### %s\n" % section, new]
        else:
            stop = next((i for i in range(sec + 1, end) if lines[i].startswith("### ")), end)
            at = stop
            while at > sec + 1 and not lines[at - 1].strip():
                at -= 1
            lines[at:at] = [new]
    _write(path, lines)


if __name__ == "__main__":
    if len(sys.argv) in (5, 6) and sys.argv[1] == "add":
        add(*sys.argv[2:])
        sys.exit(0)
    if len(sys.argv) != 4 or sys.argv[1] not in ("toggle", "delete"):
        sys.exit(__doc__)
    fn = toggle if sys.argv[1] == "toggle" else delete
    fn(int(sys.argv[2]), sys.argv[3])
