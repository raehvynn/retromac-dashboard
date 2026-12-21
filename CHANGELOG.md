# Changelog

## v1.6.0 — Mark I.6: Task editing and Toolbelt (2026-12)

- Edit task titles, notes and priority in the dashboard. Sort by Priority, Finish or Recent.
- Keep completed milestones visible with a star.
- Optionally pair two task lists over SSH with backups and conflict detection.
- Launch a locally installed Deskflow reconnect script from the .toolbelt tab. No machine settings or scripts are bundled.

## v1.5.0 — Mark I.5: Desktop Hardware (2026-12)

- **Desktop PC hardware tab:** reads k10temp, amdgpu, jc42 (memory sticks), nct6775 (motherboard) and the
  NZXT Smart Device v2, and shows graphics load, power, clocks and VRAM. New root helper
  `fanctl/retromac-hw` with a small fan service: case and graphics fan curves (full speed by 90 °C, graphics
  fan flat out at a 95 °C hotspot), graphics power limit, clocks and profile, CPU boost and governor.
  `install-fan-helper.sh` picks mbpfan or the PC helper by itself, and loads `nct6775` for the motherboard fans.
- **CPU fan presets** (`bios` / `quiet` / `balanced` / `cool` / `max`): rewrite the 5-point curve in the
  motherboard's fan chip (Smart Fan IV), so it runs in hardware even if the dashboard stops. Always 100 % by
  80 °C; the BIOS curve is saved once and comes back with `bios`. The service re-applies the preset after boot.

- **`DASH_GPU=1`** draws the window with the GPU. Fixes the window blanking on hover with WebKitGTK 2.54 on a
  desktop Radeon. Off by default, so old laptops keep software rendering.

## v1.4.0 — Mark I.4: Movable Window (2026-12)

- **Movable window:** drag the top bar to move it, **lock** to hold it in place, double-click the bar to go back
  to the corner. The spot is remembered per screen and resolution (`placement.py`, `window.json`).
- Small external screens (under 1000 px tall) now get the tall panel; only small built-in laptop panels stay short.
- **Codex in the AI tab:** token use for today / 7 / 30 days by model, the 14-day trend and the latest plan limits,
  next to Claude Code. Read from Codex's local session logs (`DASH_CODEX_HOME`, default `CODEX_HOME` or `~/.codex`);
  only usage numbers are kept, never message text.
- **Meds:** removed the early-refill request ("request sooner" button, `reasons.py`, `trips.csv`, holiday and
  trip notes). The pane keeps the fill day, the earliest day the pharmacy may fill, and **filled today**.
- **Bills:** optional `start` column in `subscriptions.csv`: a repeating bill has no due dates before that day.
  Use it with a `once` row when one month's payment is moved (an extension).

## v1.3.0 — Mark I.3: AI Usage (2026-12)

- **New `ai` tab** (`aiusage.py`): how much of your Claude plan is left (5-hour and 7-day limits with reset
  times, saved by Claude Code's status line; `python3 aiusage.py --install` sets it up, `--uninstall` removes
  it, and it never replaces a status line you already have), Claude Code tokens for today / 7 / 30 days by
  model with a 14-day sparkline, and AI plan costs (`subscriptions.csv` rows with category `ai`).
- The session logs are read incrementally (only new bytes, cached per log folder), and only usage numbers
  are kept, never message text. Local files only: no network, no credentials.
- Screenshots now include the AI tab (fake data), and the README covers it.
- **Release flow:** `tools/release.sh check|publish vX.Y.Z` and `RELEASING.md` run every pre-release check
  (tests, private-data scan, no-reply email, changelog entry, fast-forward only) the same way each time.

## v1.2.2 — Mark I.2.2: Freeze Fixed (2026-12)

- **Fixed the frozen window.** Root cause: the "refresh now" handler used `SIGUSR1`, which WebKit's
  JavaScriptCore uses to pause threads for garbage collection. The handler swallowed the pause request and
  the collector waited forever, freezing the window about 2 minutes after the Hardware tab's live feed
  started. **Refresh now is now `kill -HUP <pid>`** (was `kill -USR1`); docs and the help tab are updated, and
  `tests/test_signals.py` keeps `SIGUSR1`/`SIGUSR2` out of the code.
- `DASH_HW_SECONDS=0` switches the live feed off.
- `tools/diagnostics/webkit_stress.py` gained `--real-window` (the dashboard's transparent, keep-below window)
  and `--handle-signal usr1|usr2|hup`, which reproduces the freeze on demand.
- The watchdog stays as a safety net.

## v1.2.1 — Mark I.2.1: Self-Healing Window (2026-12)

- **Frozen-window watchdog** (`watchdog.py`): the window runs WebKit, and in rare cases WebKit wedges (one of its
  threads spins at ~100% CPU and the window stops answering, even to `kill`). A heartbeat from the GTK main loop
  is checked by a plain thread; if it stops for `DASH_HANG_SECONDS` (default 60, minimum 20, 0 = off) the
  dashboard kills WebKit's helper processes, exits and relaunches itself. Before restarting it logs which
  thread was spinning. `launch.sh` now keeps the previous run's log as `retromac-todolist-dashboard.log.prev`,
  and fan and tab changes leave one-line breadcrumbs in the log.
- Screenshots of **every tab** (list, calendar, hardware, help) in the README, rebuilt from a fake dataset by
  `tools/screenshots/make-screenshots.sh` (it refuses to save a shot that shows a home path). README refreshed
  for the Meds pane, hardware tab, fan control, new settings and a Developing section.
- Long notes in the Hardware and Meds panes now wrap instead of being cut off with an ellipsis.
- Developer setup: `HANDOFF.md` (state, open issue, decisions, release checklist, pitfalls), `docs/DEVLOG.md`,
  `.vscode/` (interpreter, test discovery, tasks), `.editorconfig`, `tools/restart-dashboard.sh` (safe restart,
  handles a frozen window) and `tools/diagnostics/` (WebKit stress harness, freeze monitor).
- Known issue: the freeze was seen twice on one machine after using the fan controls; heavy-push, message and
  repaint stress tests could not reproduce it, so the root cause is not found yet. The watchdog makes it
  self-healing; if you see `watchdog:` lines in the log, they are the evidence.

## v1.2.0 — Mark I.2: Hardware & Fan Control (2026-12)

- **Hardware tab**: live temperatures (Apple SMC + coretemp, junk sensors hidden), fan speed, CPU, memory,
  swap, disk, battery/power, sparkline history and one-time specs. Read straight from `/sys` and `/proc`
  (no root, no `sensors`). It refreshes every few seconds (`DASH_HW_SECONDS`, default 4) only while the tab is
  showing; leaving the tab stops it. Specs never include hostname, serials or network IDs.
- **Fan control** (needs mbpfan, one-time `./install-fan-helper.sh`): presets cool / balanced / quiet / max move
  mbpfan's temperature thresholds, and a **minimum fan speed** slider sets the lowest speed it may run. mbpfan
  stays in charge, so the fan still ramps up when it is hot: nothing can cap the top speed, and full speed
  is always reached by 80 C. A small root helper (`fanctl/retromac-fan`, installed to `/usr/local/sbin`) does the
  writing: it accepts only fixed preset names or one clamped number, keeps a backup of the original
  `mbpfan.conf` and restores it if mbpfan fails to restart. `./install-fan-helper.sh --remove` undoes it.
- Tests in `tests/test_hardware.py` (fake sysfs tree, helper clamping, tables kept in step).

## v1.1.0 — Mark I.1: Meds & Refills (2026-12)

- Optional Meds pane (`DASH_HEALTH`, default `~/projects/health`): `meds.csv` (last fill, days supply,
  how many days early the pharmacy may fill) gives the next due date and the earliest fill day, plus
  calendar entries. A trip in `trips.csv` that starts before the window opens moves the target to the
  day before you leave. **request sooner** drafts an early-refill message from the trip or holiday you
  entered (wording rotates, nothing is invented, nothing is sent), copies it and adds one task.
  **filled today** (click twice) moves the dates. Medication prompts are kept out of sync and weekly
  reviews. Example data in `examples/health/`, tests in `tests/test_meds.py`.
- `taskedit.py add`: verified single-line append under a project and section.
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
