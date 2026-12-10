# Handoff: where the project stands

Read this first when you (or a coding agent) pick the project up. `AGENTS.md` says how the code works and
what the rules are; this file says **what state it is in and what to do next**. Update it at the end of
every working session. The history of how it got here is in `docs/DEVLOG.md`.

## State (v1.2.1, "Mark I.2.1")

Shipped and public: tasks, repos, bills, accounts, calendar, weekly reviews, optional Claude sync (Mark I),
the optional **Meds pane** (v1.1.0), the **Hardware tab + fan control** (v1.2.0), and the **frozen-window
watchdog**, all-tab screenshots and the developer setup (v1.2.1).

Everything is committed on `main`. Tests: `python3 -m unittest discover tests` (49 at the time of writing).

## Open issue: the rare frozen window (root cause not found)

- **Symptom:** the window stops painting and ignores clicks; one thread inside the dashboard process spins at
  ~100% CPU calling `sched_yield`, the main thread waits on a futex, and `SIGTERM` is ignored (needs
  `kill -9`). WebKit's helper processes stay idle. Seen twice in one evening, both with the Hardware tab open
  and the fan controls used a few minutes earlier. No freeze was ever seen before the Hardware tab existed.
- **Ruled out (could not reproduce with `tools/diagnostics/webkit_stress.py`):** `evaluate_javascript` pushes
  every 100 ms for 150 s (1,488 pushes), script-message floods (2,942 messages) and 747 full-size repaints.
- **Mitigation:** `watchdog.py` restarts the window after `DASH_HANG_SECONDS` (default 60) and logs which
  thread was spinning. If you see `watchdog:` lines in `~/.cache/retromac-todolist-dashboard.log` or `.log.prev`,
  that is the evidence: capture it in this file.
- **Next steps, cheapest first:**
  1. Run with `DASH_HANG_SECONDS=0` and `tools/diagnostics/freeze_monitor.sh <pid> <report>` until it freezes,
     then read the report (which thread, what it is doing) before killing it.
  2. A/B test: add a switch that turns the live feed off (`DASH_HW_SECONDS=0`) and see whether freezes stop.
  3. Replace the pushed `evaluate_javascript` feed with a pull model (a custom URI scheme the page polls),
     so the UI process creates no JavaScript values per tick.

## Decisions worth keeping (and why)

- **The fan slider is a floor, not a manual RPM.** mbpfan must stay in charge so the fan still ramps up when
  hot. The root helper only edits `/etc/mbpfan.conf` (fixed presets or one clamped `min_fan1_speed`), never
  caps the top speed, and keeps `max_temp` at or below 80 C. It is a standalone copy in `/usr/local/sbin`
  because root must never run code from a user-writable folder.
- **Private data stays out of the repo.** Medication data lives in `DASH_HEALTH` (a folder outside the
  repo); the repo ships only fake examples. Prompts that mention medication are dropped before they reach
  `claude -p`. The refill message generator (`reasons.py`) only uses facts the user entered and returns nothing
  when there are none; it never invents a reason.
- **Reads, not pushes, where it matters:** the hardware tab reads `/sys` and `/proc` directly (no root, no
  `sensors`) and only runs while the tab is showing.
- **Public history is clean.** Every commit uses the GitHub no-reply address. Never squash-merge through the
  web UI (GitHub may credit the account's primary email on the merge commit): fast-forward `main` instead.

## Release checklist

1. `python3 -m unittest discover tests`, and run the window (`tools/restart-dashboard.sh`).
2. Scan the diff for anything private: names, accounts, medication, trips, personal paths, email addresses.
3. Update `CHANGELOG.md` (dated heading `## vX.Y.Z — Mark I.N: <name>`), `README.md`, this file and
   `docs/DEVLOG.md`. Rebuild screenshots if the UI changed (`tools/screenshots/make-screenshots.sh`).
4. Check the repo's git email is the no-reply address (`git config user.email`).
5. With the owner's OK: `PUBLIC_PUSH_OK=1 git push origin HEAD:main` (a fast-forward; the pre-push hook
   refuses without the variable).
6. `gh release create vX.Y.Z --target main --title "RetroMac Dashboard — Mark I.N (vX.Y.Z): <name>" --notes ...`
7. Verify the public commits: `gh api "repos/<owner>/retromac-dashboard/commits?sha=main&per_page=5" -q '.[].commit.author.email'`.

## Pitfalls that already cost time

- `pkill -f dashboard.py` (or any pattern that appears in your own command) kills your own shell. Use the
  anchored `pgrep -f '^/usr/bin/python3 -I .*/dashboard\.py$'` and kill by PID, or `tools/restart-dashboard.sh`.
- A frozen window ignores `SIGTERM`; a second launch then prints "dashboard already running". Use `kill -9`.
- The window id changes on every restart, and synthetic clicks (`xdotool`) hit whatever window is on top.
- Use the system `/usr/bin/python3` (it has `gi`/WebKit2). WebKit's software renderer ghosts old frames
  through a see-through panel: keep the panel opaque and use the `redraw()` trick after big changes.
- zsh treats `$var:r` as a modifier: write `${var}` before a colon.

## Backlog (ideas, not promises)

- Pull-model transport for the live feed (see above).
- A thermal alert: flag the top bar when the CPU stays at 95 C or more for a few minutes.
- Pause the live feed while the window is hidden or the screen is locked.
- Headless render tests for `dashboard.html` using the screenshot harness.
- Custom fan curves in the Hardware tab (still through the root helper's clamps).

## Where things live

| What | Where |
|---|---|
| Code, tests, docs | this folder (public repo `retromac-dashboard`) |
| Your tasks, trash, sync log | `tasks.md`, `tasks-trash.md`, `sync-log.md` (git-ignored, local only) |
| Private data | `DASH_MONEY`, `DASH_HEALTH` folders and `~/.config/retromac-dashboard/config.env` (outside the repo) |
| Fan helper | `fanctl/` in the repo; installed copy in `/usr/local/sbin/retromac-fan` |
| Last start's log | `~/.cache/retromac-todolist-dashboard.log` (+ `.log.prev`) |
