# RetroMac Dashboard (todolist-dashboard)

An always-on, terminal-style window in the corner of the biggest screen: active
tasks, project/repo state, recent notes, upcoming bills. A reference point for
the overall scope of everything in flight. Writes only `tasks.md` (clicks + sync),
its side files (`tasks-trash.md`, `sync-log.md`) and the weekly reviews
in `~/documents/weekly-reviews` (weekly.py).

## Picking the project up

- Open this folder in VS Code (`code .`). `.vscode/` has the Python interpreter, test discovery, and
  tasks (run tests, restart the dashboard, rebuild screenshots, fan-helper status).
- **Read `HANDOFF.md` first**: current state, the open freeze issue, decisions and why, the release
  checklist, pitfalls. Update it at the end of every session. `docs/DEVLOG.md` is the history.
- Context lives in the repo (`HANDOFF.md`, `docs/DEVLOG.md`, `CHANGELOG.md`, this file). A coding agent's
  own private memory (e.g. Claude Code's `~/.claude/memory`) holds personal and machine-specific notes:
  never copy those into this public repo.
- Developer tools: `tools/` (see `tools/README.md`): safe restart, screenshot generator (fake data),
  WebKit freeze diagnostics.

## Files

Pairing is optional. taskpair.py uses SSH and taskedit.py for guarded writes. Keep peer settings and backup lists outside Git. The .toolbelt handler accepts only the fixed Deskflow action. Never pass page-provided commands to the shell.


| File                    | Job |
|-------------------------|-----|
| `tasks.md`              | The one hand-edited file. `## Project` / `### Now\|Next\|Waiting` / `- [ ]` items. Format is in its header comment. |
| `collect.py`            | Data layer. Builds one JSON blob from tasks.md (`@MM-DD` due dates), git repos in `~/dev/projects`, status files, the memory index, and `~/projects/money` (subscriptions.csv = all bills incl. `once`, optional `file` column; hand-typed `accounts.csv`), the Orage calendar (`~/.local/share/orage/orage.ics`, `DASH_ORAGE`), and a `calendar` block (bills, reminders, due/done tasks, commits per day, 2 months back to 3 ahead). Never reads money/bills.ics: it's generated from the CSV, reading it double-counts. `--once` prints it. `DASH_MONEY=<dir>` points it at another money folder (for tests). |
| `dashboard.html`        | The UI: list, calendar, hardware, ai and help tabs (help is a static `<template>`) (view kept in localStorage). Pure render of the JSON (`render(data)`), no network, no animation. The panel must stay opaque: WebKit's software renderer doesn't clear old frames, so a see-through panel shows the previous tab through it. Built with `textContent` only. |
| `dashboard.py`          | GTK3 + WebKit2 window. Placement, refresh timer (60 s, worker thread), click-to-open. |
| `placement.py`          | Default size/corner per screen, plus the dragged spot and lock (`~/.config/retromac-dashboard/window.json`). Stdlib only. The window manager does the move (`begin_move_drag`); dashboard.py saves once the button is up. |
| `taskedit.py`           | Tick/untick and delete for one task line, sent from dashboard clicks. Checks line number + text before editing; deleted lines go to `tasks-trash.md`. |
| `sync.py`               | Reconciles tasks.md with recent activity (git commits, changed memory notes, prompts typed into Claude Code) via headless `claude -p --model sonnet --tools ""`. Skips the call when nothing is new. Refuses answers that drop an open item, aborts if tasks.md changed mid-run, backs up to `~/.cache/retromac-dashboard/backups`, logs to `sync-log.md`. Run by the top-bar button and every `DASH_SYNC_HOURS` (default 4), only when `DASH_CLAUDE=1`. |
| `weekly.py`             | Weekly review: last finished week (Mon-Sun) -> `~/documents/weekly-reviews/<year>/<monday>-week-<nn>.md` + `README.md` index. Same activity sources as sync.py plus ticked items, sync-log, trash, bills; `claude -p` writes the summary, the raw lists are appended. The dashboard runs it when last week's file is missing (30-min check, 6-h retry). `DASH_REVIEWS` overrides the folder. |
| `meds.py`               | Optional Meds pane (`DASH_HEALTH`: `meds.csv`). Date math (due, earliest fill), calendar entries, `mark_filled()`, `is_private()` (sync/weekly drop medication prompts). Data is private: never in the repo, never in memory files or Claude prompts. |
| `watchdog.py`           | Frozen-window self-heal. A GLib timeout beats from the main loop; a thread notices when the beats stop (`DASH_HANG_SECONDS`, default 60, 0 = off), logs which thread was spinning, kills WebKit's helper processes, exits and relaunches via `launch.sh`. Stdlib only. Never `pkill -f` with text that is in your own command line. |
| `HANDOFF.md`, `docs/DEVLOG.md` | Project memory kept in the repo: current state, open issues, decisions, release checklist, pitfalls (HANDOFF); dated history (DEVLOG). Keep both current. |
| `RELEASING.md`, `tools/release.sh` | The release flow: `check vX.Y.Z` runs every pre-release check and prints what would go public; `publish` (only with `PUBLIC_PUSH_OK=1`, after the owner's yes) pushes by fast-forward, creates the release and verifies the public commit emails. |
| `tools/`, `.vscode/`, `.editorconfig` | Developer setup: restart script, fake-data screenshot generator, freeze diagnostics; VS Code settings/tasks/launch. `*.code-workspace` files are git-ignored (personal). |
| `hardware.py`           | Hardware tab data: reads `/sys` (applesmc, coretemp, power_supply; on a desktop k10temp, amdgpu, jc42, nct6775, nzxtsmart2, cpufreq) and `/proc` directly, read-only, no root. `sample()` = one live reading (+ text-sparkline history) with `fan_settings` (MacBook) or `controls` (desktop, `backend()` decides), `specs()` = static facts with no hostname/serial/MAC. `PRESETS`, `CASE_PRESETS`, `GPU_FAN_PRESETS` mirror the helpers' tables (a test keeps them equal). |
| `fanctl/`, `install-fan-helper.sh` | Root fan helper `retromac-fan` (installed to `/usr/local/sbin`, polkit rule `org.retromac.fan.policy`). Standalone on purpose: root never runs code from this user-writable folder. Only fixed preset names or one clamped RPM; edits `/etc/mbpfan.conf` (mbpfan stays in charge); `max_temp` ceiling 80 C; never caps `max_fan1_speed`; backs up + restores on failed restart. Don't widen what it accepts. On a desktop the installer puts in `retromac-hw` instead (polkit `org.retromac.hw.policy`, service `/etc/init.d/retromac-hw`, settings `/etc/retromac-hw.conf`): fan curves for the case and graphics fans (every curve at 100 % by 90 C, graphics fan 100 % at a 95 C hotspot, card's own curve back if the hotspot can't be read or the service stops), graphics power limit clamped to the card's range, amdgpu clocks/profile, CPU governor/boost. CPU fan: only rewrites the 5 points of the nct67xx chip's own curve (100 % by 80 C, rising, never below 20 %), saves the BIOS curve once to `/etc/retromac-hw.cpufan-orig`. Same rules: fixed words or one clamped number only. |
| `aiusage.py`           | AI tab: Claude plan limits left (5-hour / 7-day, saved by Claude Code's status line: `aiusage.py --install` sets `statusLine` in `~/.claude/settings.json`, `--uninstall` removes it, never replaces a foreign one), Claude Code tokens by day/model from `DASH_TRANSCRIPTS` (incremental scan, cache in `~/.cache/retromac-dashboard`, usage numbers only, never message text), Codex limits and tokens from `DASH_CODEX_HOME` (same rules), AI plan costs (`subscriptions.csv` rows with category `ai`). Local files only, no network, no credentials. |
| `billmemory.py`         | Optional (`DASH_BILL_MEMORY=1`): keeps `<memory>/upcoming-bills.md` + a MEMORY.md pointer so Claude can remind about bills. Name, amount, due date, autopay only: never account, notes, files or balances. Called after each refresh, rewrites only on change; turning it off removes the note. |
| `tests/`               | `python3 -m unittest discover tests`. `test_panes.py` covers the `DASH_PANES` reader (`extra_panes()` in collect.py: owner/mode/size/symlink checks, truncation, max 4 files). |
| `config.py`             | Reads `~/.config/retromac-dashboard/config.env` (KEY=value); env vars win. Written by install-autostart.sh. Holds every data path (`DASH_PROJECTS`, `DASH_MONEY`, `DASH_MEMORY_DIR`, `DASH_TRANSCRIPTS`, `DASH_ORAGE`, `DASH_REVIEWS`, `DASH_PANES`); `config.example.env` documents them all. New paths go here, never hard-coded in a module. |
| `launch.sh`             | Autostart entry point: waits for xfdesktop, sleeps 20 s, runs dashboard.py with system python. |
| `install-autostart.sh`  | Writes/removes `~/.config/autostart/retromac-todolist-dashboard.desktop`. On first install asks the opt-in questions (Claude features, bill reminders) and stores the answers in config.env; `--claude on\|off` and `--bill-memory on\|off` change them later. |

## Rules

- Never register a handler for `SIGUSR1` or `SIGUSR2`: WebKit's JavaScriptCore uses them to pause threads for
  garbage collection, and a handler freezes the window within minutes. "Refresh now" is `SIGHUP`
  (`tests/test_signals.py` guards this).
- Keep it light. This is a 2012 MacBook Pro with a known thermal problem: no
  animation loops, no polling faster than the refresh timer (one exception: the hardware tab's
  `DASH_HW_SECONDS` sensor read, which runs only while that tab is showing), software rendering
  (`WEBKIT_DISABLE_COMPOSITING_MODE`, hardware acceleration off) unless `DASH_GPU=1`, which Enduro, the desktop PC, needs.
- `tasks.md` is the source of truth for tasks. Only `taskedit.py` (single-line,
  verified edits: tick, delete, and `add` from the command line) and `sync.py` (validated, backed up) write to it from code.
  Don't rewrite the user's items when editing it, only add or tick what they ask.
- A `## Back Burner` project is parked: folded at the bottom, not counted as open.
- The UI must never use `innerHTML` with file-derived text. Keep the CSP `<meta>` in dashboard.html.
- Extra panes (`DASH_PANES/*.pane.json`) are data only: never load code from them, and keep them click-free unless clicks go through `safe_to_open()`.
- Click-to-open goes through `safe_to_open()` in dashboard.py: folders and the
  `OPEN_TYPES` document extensions only, never executables or `.desktop` files
  (XFCE's opener runs those). Don't widen it to "anything that exists".
- Anything that calls Claude (sync.py, weekly.py) must check `sync.claude_ready()`
  first: it is off unless `DASH_CLAUDE=1`.
- Public repo: no names, clients, accounts or personal paths in code, docs or examples.
- Run the system `/usr/bin/python3` (it has `gi`/WebKit2). `uv`/`nvm` pythons don't.
- Use `~`/`$HOME` in code and docs. The one exception is the generated `.desktop`
  file, which needs an absolute `Exec=` path (written by install-autostart.sh).

## Environment notes (the reference machine)

- XFCE on X11, sysvinit (no systemd: autostart is a `.desktop` file only).
- HDMI-1 is 1920x1080 at +1280+0, LVDS-1 is 1280x800 at +0+0. Conky sits
  top-right of LVDS-1 (about 200x220, 40 px gap), so the laptop fallback goes
  bottom-right.
- Tall panel on external screens and anything >= 1000 px tall; short panel on small built-in ones (`placement.py`).

## Debugging

```
python3 collect.py --once | python3 -m json.tool   # data layer alone
pgrep -f '^/usr/bin/python3 -I .*/dashboard\.py$'                   # find it (anchored: don't match your own shell)
kill -HUP <pid>                                    # refresh now (never USR1/USR2: WebKit uses them)
DASH_PREFERRED=NOPE DASH_DELAY=0 ./launch.sh       # simulate HDMI unplugged
cat ~/.cache/retromac-todolist-dashboard.log       # last start's output
```

Careful with `pkill -f dashboard.py` from a shell whose own command line
contains that text: it kills the shell. Anchor the pattern or use a PID.
