# Handoff: where the project stands

Read this first when you (or a coding agent) pick the project up. `AGENTS.md` says how the code works and
what the rules are; this file says **what state it is in and what to do next**. Update it at the end of
every working session. The history of how it got here is in `docs/DEVLOG.md`.

## State (v1.2.2, "Mark I.2.2")

Shipped and public: tasks, repos, bills, accounts, calendar, weekly reviews, optional Claude sync (Mark I),
the optional **Meds pane** (v1.1.0), the **Hardware tab + fan control** (v1.2.0), and the **frozen-window
watchdog**, all-tab screenshots and the developer setup (v1.2.1), and the **fix for the freeze** (v1.2.2).

**v1.2.2 is public** (pushed and released 2026-12-09). Optional next: a Dev update entry for Mark I.2.1 / I.2.2
on the deadlevel-site card.

Everything is committed on `main`. Tests: `python3 -m unittest discover tests` (51 at the time of writing).

## In progress: AI tab (2026-12-11, committed locally, not pushed)

New `ai` tab (`aiusage.py`, `tests/test_aiusage.py`, 59 tests pass): plan limits left from Claude Code's
status line, token totals by day/model from the session logs, AI plan costs from `subscriptions.csv`
(category `ai`). Installed on the reference machine with `aiusage.py --install`. Next: a
fake-data AI block for `tools/screenshots`, then release as v1.3.0 with the owner's OK.

## Solved: the frozen window (root cause found 2026-12-09, fixed in v1.2.2)

- **Symptom:** the window stopped painting and ignored clicks; one thread spun at ~100% CPU in
  `sched_yield`, the main thread waited on a futex, and `SIGTERM` was ignored (needed `kill -9`). With the
  Hardware tab's live feed on it froze about 2 minutes after every start.
- **Cause:** `dashboard.py` had a GLib handler on `SIGUSR1` ("refresh now"). JavaScriptCore (inside WebKit)
  stops threads for garbage collection **with `SIGUSR1`**. The handler swallowed the pause request, so the
  collector spun forever waiting for an acknowledgement. It was latent since v1.0 because the window process
  rarely ran a GC; the live feed (v1.2.0) made one happen every couple of minutes.
- **Proof:** `tools/diagnostics/webkit_stress.py --real-window --handle-signal usr1` froze in ~130 s every time;
  the same run with `hup` (or no handler) stayed clean for 220 s; the real dashboard ran 7+ minutes on the
  Hardware tab after the change.
- **Fix and rules:** refresh-now is now `kill -HUP <pid>`. Never handle `SIGUSR1`/`SIGUSR2` in this process
  (`tests/test_signals.py` guards it).
- **Ruled out on the way (all still froze or were clean without the signal handler):** push rate (2 s and 4 s
  both froze at ~2 min, so it is GC/time driven, not count driven), git subprocesses, a worker thread for the
  sensor read, the transparent / keep-below window setup, and the real page in a bare window. Turning the live
  feed off avoided the freeze only because no GC ran.
- `watchdog.py` stays as a safety net for any other wedge. If `watchdog:` lines ever appear in the log, record
  them here.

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
- Never register a handler for `SIGUSR1` or `SIGUSR2` (WebKit/JavaScriptCore use them to pause threads): it
  freezes the window within minutes. Use `SIGHUP` for "refresh now".
- zsh treats `$var:r` as a modifier: write `${var}` before a colon.

## Backlog (ideas, not promises)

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
