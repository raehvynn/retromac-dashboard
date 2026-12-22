# Handoff: where the project stands

## Project roadmap · 2026-12-21

Roadmap selects a private local project. AI displays its family tree. See HOW-TO-USE.md. Verify selection and tab wrapping on the desktop after restart.

Read this first when you (or a coding agent) pick the project up. `AGENTS.md` says how the code works and
what the rules are; this file says **what state it is in and what to do next**. Update it at the end of
every working session. The history of how it got here is in `docs/DEVLOG.md`.

## v1.6.0 release candidate

Task editing, milestones, optional SSH pairing and the .toolbelt action build on the desktop hardware release. See HOW-TO-USE.md for setup.

## State (v1.5.0, "Mark I.5: Desktop Hardware")

**v1.5.0** adds the desktop PC hardware tab: sensors for Ryzen/Radeon/X570/NZXT, the `retromac-hw` helper and fan
service (case, graphics and CPU fan curves, graphics power limit/clocks/profile, CPU boost/governor), and
`DASH_GPU=1` for desktops whose window blanks on hover. Checked on the reference PC: install, service, case and
graphics fan presets. **Next:** graphics voltage/clock tuning once `amdgpu.ppfeaturemask=0xfff7ffff` is on the
kernel line (read `pp_od_clk_voltage` on the real card first); name the other nct6798 fans (3, 4, 5: fan 5
looks like the chipset fan); a hardware screenshot from the desktop.

### Earlier: v1.4.0, "Mark I.4: Movable Window"

Shipped and public: tasks, repos, bills, accounts, calendar, weekly reviews, optional Claude sync (Mark I),
the optional **Meds pane** (v1.1.0), the **Hardware tab + fan control** (v1.2.0), and the **frozen-window
watchdog**, all-tab screenshots and the developer setup (v1.2.1), the **fix for the freeze** (v1.2.2), and the
**AI tab** (v1.3.0: Claude plan left from Claude Code's status line, token use by model, AI plan costs) with the
scripted release flow (`RELEASING.md`, `tools/release.sh`).

**v1.4.0 (Mark I.4: Movable Window)** adds:
- A movable, lockable window and the tall panel on small external screens (`placement.py`).
- Codex in the AI tab. It reads active and archived local rollouts from `DASH_CODEX_HOME` (defaults to
  `CODEX_HOME` or `~/.codex`) and caches token counts by model and date. Plan windows come from the latest
  Codex rate-limit snapshot. An elapsed window waits for a fresh reading before showing a remaining percentage.
- An optional `start` column in `subscriptions.csv`.
- The early-refill request feature is gone (`reasons.py`, `trips.csv`, the "request sooner" button); Meds
  keeps the fill day, the earliest fill day and **filled today**. Do not bring it back.

**v1.4.0 is public** (pushed and released 2026-12-16 with `tools/release.sh`).
Tests: `python3 -m unittest discover tests` (72 at the time of writing).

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
  `claude -p`.
- **Reads, not pushes, where it matters:** the hardware tab reads `/sys` and `/proc` directly (no root, no
  `sensors`) and only runs while the tab is showing.
- **Public history is clean.** Every commit uses the GitHub no-reply address. Never squash-merge through the
  web UI (GitHub may credit the account's primary email on the merge commit): fast-forward `main` instead.

## Release checklist

Follow [RELEASING.md](RELEASING.md): update the docs, `tools/release.sh check vX.Y.Z`, show the owner what
goes public and get a clear yes, then `PUBLIC_PUSH_OK=1 tools/release.sh publish vX.Y.Z`.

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
- Custom fan curves in the Hardware tab (still through the root helper's clamps). The desktop has presets now.

## Where things live

| What | Where |
|---|---|
| Code, tests, docs | this folder (public repo `retromac-dashboard`) |
| Your tasks, trash, sync log | `tasks.md`, `tasks-trash.md`, `sync-log.md` (git-ignored, local only) |
| Private data | `DASH_MONEY`, `DASH_HEALTH` folders and `~/.config/retromac-dashboard/config.env` (outside the repo) |
| Fan helper | `fanctl/` in the repo; installed copy in `/usr/local/sbin/retromac-fan` (MacBook) or `/usr/local/sbin/retromac-hw` + `/etc/init.d/retromac-hw` + `/etc/retromac-hw.conf` (desktop) |
| Last start's log | `~/.cache/retromac-todolist-dashboard.log` (+ `.log.prev`) |
