# Dev log

## Project roadmap · 2026-12-21

Roadmap selects a private local project. AI displays its family tree. See HOW-TO-USE.md. Verify selection and tab wrapping on the desktop after restart.

Newest first. Release notes with the details live on the GitHub releases page and in `CHANGELOG.md`.

## 2026-12-21 — Task editing and Toolbelt

Added task editing, sorting, visible milestones, optional two-way task pairing and a fixed local Deskflow launcher. Updated privacy guidance and demo screenshots.

## 2026-12-17: Mark I.5 (v1.5.0), desktop hardware
The dashboard moved onto a desktop PC (Ryzen, Radeon RX 5700, ASUS X570, NZXT case fans). The hardware tab
now reads its chips and controls them through a second root helper, `retromac-hw`, plus a small fan service.
The CPU fan looked BIOS-only until `nct6775` was loaded: the board's fan chip runs its own curve, so the CPU
fan presets rewrite that curve instead of driving the fan from software, which keeps it safe if the service
stops. Graphics voltage tuning waits for the kernel's overdrive bit (`amdgpu.ppfeaturemask`).

## 2026-12-16: Mark I.4 (v1.4.0), movable, lockable window
Drag the top bar, lock it, double-click to reset. A 1366x768 external screen used to get the short laptop
layout and left a gap; only small built-in panels use it now.

## 2026-12-15: early-refill requests removed
The request feature did not help in practice, so it was removed. Meds is back to dates only: fill day and
earliest fill day. Bills got a `start` column so one extended payment can move without shifting later months.

## 2026-12-12 — Codex usage

The AI tab reads Codex token counts and rate-limit snapshots from active and archived local session logs.
The file cache tracks the last cumulative count to avoid counting repeated snapshots as new responses.
Plan windows use the durations Codex reports and show the age of the latest reading.

## 2026-12-11: Mark I.3 (v1.3.0), AI usage
New `ai` tab. Claude Code already passes the account's rate limits (5-hour and 7-day, percentage used and
reset time) to a status line command, so `aiusage.py --statusline` saves them and the tab reads the file:
no credentials, no network. Token totals come from the session logs (several hundred MB on the reference
machine), read incrementally with a per-folder cache: about 4 s for the first scan, under 0.1 s after.
Found while testing: a cache shared between log folders kept the old folder's totals, so the cache now
records its folder. Also added `tools/release.sh` + `RELEASING.md` so every release runs the same checks.

## 2026-12-09: Mark I.2.2 (v1.2.2), freeze fixed
Root cause of the frozen window found: the "refresh now" `SIGUSR1` handler collided with JavaScriptCore's
GC thread-pause signal. Found by bisecting with a bare WebKit window (feed rate, subprocesses, worker thread,
window flags and the real page were all ruled out) until adding only a `SIGUSR1` handler to a clean harness froze
it in ~130 s. Refresh is now `SIGHUP`. The watchdog caught a real freeze live (and logged the GC threads that
pointed at this), so it stays as a safety net.

## 2026-12-09: Mark I.2.1 (v1.2.1), a self-healing window
The window froze twice (WebKit thread spinning, main loop dead, `SIGTERM` ignored). Stress tests could not
reproduce it, so instead of guessing at the cause the dashboard got a watchdog that restarts it and logs the
spinning thread (`watchdog.py`). Also: screenshots of every tab built from fake data
(`tools/screenshots/`), README refresh, wrapped long lines in the Hardware and Meds panes, and this
developer setup (`HANDOFF.md`, `.vscode/`, `tools/`).

## 2026-12-09: Mark I.2 (v1.2.0), Hardware & Fan Control
New Hardware tab: temperatures, fan speed, CPU, memory, disk, battery, sparklines, specs, read straight
from `/sys` and `/proc` and refreshed only while the tab is showing. Fan presets and a minimum-speed slider
through a small root helper; the slider is a floor so mbpfan keeps the safety logic. Decided against a
manual RPM slider: it would take over from mbpfan on a machine that runs hot.

## 2026-12-09: Mark I.1 (v1.1.0), Meds & Refills
Optional Meds pane: next due date, earliest fill, trip-aware target, one-click "request sooner" message built
only from facts you entered, and a task. Data lives outside the repo. Lesson: a web squash-merge put the
owner's private email on public history; fixed by rewriting `main`, and the rule is now to fast-forward.

## 2026-12-08: optional extra panes
`DASH_PANES/*.pane.json`: data-only panes written by your own scripts (no code is loaded from them).

## 2026-12-06: Mark I (v1.0.0, v1.0.1), public release
First public release, started as a fresh single commit because the earlier private history named personal
accounts and apps (it is kept privately as an archive). MIT licensed. Configurable paths and title.

## 2026-11-28 to 11-30: the private build
Terminal-style corner window on a 2012 MacBook Pro (GTK 3 + WebKit2, XFCE autostart): tasks from one markdown
file, repos, bills, accounts, click to tick/delete, optional Claude sync, calendar tab, weekly reviews, help tab.
