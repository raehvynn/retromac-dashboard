# Changelog

## Unreleased

- Optional extra panes: point `DASH_PANES` at a folder and any `*.pane.json` file there
  (title, badge, up to 12 rows, note) shows as a block under bills. Data only, no code runs;
  files must be yours, not group/world-writable, under 32 KB; at most 4. Stale files are marked.
  Example in `examples/panes/`, tests in `tests/`.

## v1.0.0 — Mark I (2026-12)

First public release of RetroMac Dashboard.

- Always-on, terminal-style corner window (GTK 3 + WebKit2) for XFCE/X11.
- Panes: accounts, tasks, projects (git repos), recent notes, bills, Claude Code memory titles.
- Tabs: list, calendar (bills, reminders, due tasks, ticked items, commits), help, weekly reviews.
- Click to tick or delete tasks; deleted lines are kept in `tasks-trash.md`.
- Optional Claude Code features (off by default, `--claude on`): ⟳ sync that ticks finished
  work and adds new items, with checks so it can never drop an open item; weekly reviews.
- Optional bill reminders in Claude Code's memory (name, amount, due date only).
- Every data path is configurable in `~/.config/retromac-dashboard/config.env`
  (see `config.example.env`); panes with no data stay empty.
- Click-to-open only opens folders and documents, never programs or `.desktop` launchers.
- Starter data in `examples/money/` and `tasks.example.md`.
- Top-bar title `retromac://dashboard`, changeable with `DASH_TITLE`.
