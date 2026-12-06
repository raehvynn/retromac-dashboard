#!/usr/bin/env python3
"""Small, safe edits to tasks.md from the dashboard: tick/untick and delete.

Every edit names the line number the dashboard saw AND the item text, so a
file that changed in the meantime is never edited blind: if the line no longer
matches, the item is looked up by its text, and the edit is refused when that
text is missing or appears more than once.

Deleted lines are appended to tasks-trash.md (date-stamped), so nothing is lost.

  taskedit.py toggle <line> <text>
  taskedit.py delete <line> <text>
"""
import datetime as dt
import os
import re
import sys
import tempfile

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


def toggle(line_no, text, path=TASKS_FILE):
    lines = _read(path)
    i = _find(lines, line_no, text)
    m = ITEM_RE.match(lines[i].rstrip("\n"))
    mark = " " if m.group(2).lower() == "x" else "x"
    lines[i] = m.group(1) + mark + m.group(3) + m.group(4) + "\n"
    _write(path, lines)
    return mark == "x"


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


if __name__ == "__main__":
    if len(sys.argv) != 4 or sys.argv[1] not in ("toggle", "delete"):
        sys.exit(__doc__)
    fn = toggle if sys.argv[1] == "toggle" else delete
    fn(int(sys.argv[2]), sys.argv[3])
