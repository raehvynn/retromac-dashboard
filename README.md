# RetroMac Dashboard — Mark I.6

An always-on, terminal-style window for the corner of your Linux desktop. It
starts at login and shows everything you have going on in one place: your task
list, git repos, bills, account balances, a calendar, a live view of the machine's temperatures
and fans, and how much of your Claude and Codex plans is left. Drag it where you
want it and lock it in place.

Click a task title to edit its text, note or priority. Use **Finish** to find
projects with one or two actionable tasks left. **Recent** uses dates in notes.
Completed tasks in a Milestones project stay visible with a star.

[Pair two task lists or configure the .toolbelt tab](HOW-TO-USE.md#optional-tools).

<table>
<tr>
<td align="center"><img src="docs/screenshot.png" width="172" alt="List tab with example data: accounts, meds, bills, tasks, projects"><br><sub><b>list</b></sub></td>
<td align="center"><img src="docs/screenshot-calendar.png" width="172" alt="Calendar tab: month grid with bills, tasks, refills and commits"><br><sub><b>calendar</b></sub></td>
<td align="center"><img src="docs/screenshot-hardware.png" width="172" alt="Hardware tab: fans, fan control, temperatures"><br><sub><b>hardware</b></sub></td>
<td align="center"><img src="docs/screenshot-ai.png" width="172" alt="AI tab: Claude and Codex plan limits, token use by model, AI plan costs"><br><sub><b>ai</b></sub></td>
<td align="center"><img src="docs/screenshot-help.png" width="172" alt="Help tab: the one-screen guide"><br><sub><b>help</b></sub></td>
</tr>
</table>

<sub>Example data. The screenshots are rebuilt from a fake dataset by `tools/screenshots/make-screenshots.sh`.</sub>

Built for an old MacBook Pro running XFCE, so it stays light: about 0–1% CPU,
no animation, software rendering, refreshes once a minute.

## What it shows

- **Tasks** from one plain-text file, `tasks.md`, grouped by project (Now / Next / Waiting, plus a folded Back Burner). Click `[ ]` to tick, `×` twice to delete
- **Projects**: every git repo in your projects folder (branch, uncommitted files, last commit age)
- **Recent notes**: newest `HANDOFF.md` / `BUILD_STATUS.md` / `PLAN.md` files in those repos
- **Accounts**: balances you type into `accounts.csv` (no bank logins). Click the header to hide the numbers
- **Bills** due in the next 30 days, from `subscriptions.csv` and the XFCE Orage calendar
- **Meds** (optional): next refill date and the earliest day your pharmacy may fill it. Your data stays in a private folder outside the repo (`DASH_HEALTH`)
- **Calendar tab**: month grid with bills, reminders, due tasks (`@12-16`), refills, ticked items and commits
- **Hardware tab**: live temperatures, fan speed, CPU, memory, swap, disk and battery with small history sparklines, plus the machine's specs. It reads `/sys` and `/proc` directly and only refreshes while the tab is showing
- **Fan control** (Apple laptops running `mbpfan`; one-time `./install-fan-helper.sh`): presets `cool` / `balanced` / `quiet` / `max` and a **minimum fan speed** slider. `mbpfan` stays in charge, so the fan still ramps up when it is hot and is at full speed by 80 °C
- **Desktop PC controls** (same installer): the CPU fan curve (written into the motherboard's fan chip, full speed by 80 °C), temperature curves for the case fans (NZXT Smart Device v2) and the Radeon's fan, the graphics power limit, clocks and profile, CPU boost and governor. Case and graphics curves are at full speed by 90 °C. See [HOW-TO-USE.md](HOW-TO-USE.md#hardware-tab)
- **Movable**: drag the top bar, click **lock** to hold it in place, double-click the bar to send it back to its corner. The spot is remembered per screen and resolution
- **Self-healing**: if the window ever stops answering (a rare WebKit hang) it restarts itself after about a minute and logs why
- **Help tab**: the one-screen version of the guide

- **AI tab** shows Codex and Claude Code token usage for today, 7 days and 30 days, with a model
  breakdown and a 14-day trend. Codex limits and usage come from active and archived local session
  logs under `CODEX_HOME` (default `~/.codex`, override with `DASH_CODEX_HOME`). The tab shows when
  Codex last reported its plan limits. The monthly AI plan total comes from rows with category
  `ai` in `subscriptions.csv`. The dashboard keeps token counts and limit numbers locally.

Optional, if you use [Claude Code](https://claude.com/claude-code) (all off by default):

- **⟳ sync**: Claude ticks finished tasks and adds new ones from your recent commits, notes and prompts. It can never drop one of your open items, and every change is logged and backed up
- **Weekly reviews**: a short written review of each week in `~/documents/weekly-reviews`
- **Memory pane** and **bill reminders** in Claude Code's memory
- **Claude plan limits** in the AI tab. Run `python3 aiusage.py --install` to add the status line
  that captures the 5-hour and 7-day windows while Claude Code is open. The installer preserves
  existing custom status lines. Use `--uninstall` to remove the dashboard's status line.

## Install

Needs Linux with X11 (made for XFCE), system Python 3, GTK 3 and WebKit2GTK 4.1.
On Debian / Ubuntu / MX:

```
sudo apt install python3-gi gir1.2-gtk-3.0 gir1.2-webkit2-4.1
git clone https://github.com/raehvynn/retromac-dashboard.git
cd retromac-dashboard
DASH_DELAY=0 ./launch.sh          # try it now
./install-autostart.sh            # start at every login (asks two opt-in questions)
```

On the first start, `tasks.md` is created from `tasks.example.md`. Edit it in any
editor and the window picks it up within a minute. `tasks.md` is git-ignored, so
your real list never gets committed.

## Task format

```
## Project name
### Now            (or Next, Waiting)
- [ ] open item
- [ ] ! flagged item (shown in amber)
- [ ] item | short dimmed note
- [ ] item with a due date @12-16
- [x] done item
## Back Burner     (folded, not counted)
```

## Settings

Everything lives in `~/.config/retromac-dashboard/config.env` (`KEY=value`; an
environment variable with the same name wins). `config.example.env` lists every key.

| Key | Default | What |
|---|---|---|
| `DASH_CLAUDE` | `0` | Sync button + weekly reviews through Claude Code |
| `DASH_BILL_MEMORY` | `0` | Upcoming-bills note in Claude Code's memory |
| `DASH_TASKS` | `./tasks.md` | Your task list |
| `DASH_PROJECTS` | `~/dev/projects` | Git repos for the Projects pane |
| `DASH_MONEY` | `~/projects/money` | `subscriptions.csv` + `accounts.csv` (starters in `examples/money/`) |
| `DASH_MEMORY_DIR` | `~/.claude/memory` | Claude Code memory folder |
| `DASH_TRANSCRIPTS` | `~/.claude/projects` | Claude Code session logs (read by sync and the AI tab) |
| `DASH_CODEX_HOME` | `CODEX_HOME` or `~/.codex` | Codex session logs (AI tab) |
| `DASH_ORAGE` | `~/.local/share/orage/orage.ics` | Orage calendar |
| `DASH_REVIEWS` | `~/documents/weekly-reviews` | Where weekly reviews go |
| `DASH_TITLE` | `retromac://dashboard` | Text in the top bar |
| `DASH_PREFERRED` | biggest screen | Monitor name, e.g. `HDMI-1` |
| `DASH_SYNC_HOURS` | `4` | Hours between automatic syncs (`0` = only on click) |
| `DASH_HEALTH` | `~/projects/health` | `meds.csv` for the Meds pane (starter in `examples/health/`) |
| `DASH_HW_SECONDS` | `4` | Seconds between hardware readings while that tab is open (2 to 30) |
| `DASH_HANG_SECONDS` | `60` | Restart the window if it stops responding this long (`0` = off) |
| `DASH_GPU` | `0` | Draw with the GPU; turn on if the window blanks when you hover over it |

Panes with no data just stay empty. Restart the dashboard after changing a path.

## Privacy

By default the dashboard reads local files. Optional pairing exchanges the full task list over SSH. Its page runs
under a strict Content Security Policy, and clicking a row only opens folders and
documents, never programs or `.desktop` launchers.

Medication data stays in your own folder and is never sent anywhere: prompts that mention it are dropped
before sync and weekly reviews read them. The fan control installs one small root helper (read
`fanctl/retromac-fan` first, or `fanctl/retromac-hw` on a desktop): it only accepts fixed presets or one
clamped number, and `./install-fan-helper.sh --remove` undoes it.

The AI tab only reads local files: the plan-limit numbers Claude Code hands its status line, and the token
counts in its session logs. It never reads or keeps message text and uses no credentials.

The .toolbelt button runs a separately installed Deskflow script with your user permissions.
Only install a script you trust. It may connect to another computer.

You can also opt into Claude features
(`DASH_CLAUDE=1`). Sync and weekly reviews send your task list, git commit
subjects, changed Claude memory notes and the prompts you typed into Claude Code
to Claude through the `claude` command, using your own Claude plan.

## Developing

Open the folder in VS Code (`code .`): `.vscode/` sets up the interpreter, test discovery and tasks.

```
python3 -m unittest discover tests            # the test suite
tools/restart-dashboard.sh                    # restart the window (handles a frozen one)
tools/screenshots/make-screenshots.sh         # rebuild the screenshots from fake data
tools/release.sh check vX.Y.Z                 # every pre-release check (see RELEASING.md)
```

Start with [HANDOFF.md](HANDOFF.md): where the project stands, the open issue, decisions and a release checklist.

## More

- [HOW-TO-USE.md](HOW-TO-USE.md): the full guide
- [AGENTS.md](AGENTS.md): notes for anyone (or any coding agent) working on the code
- [HANDOFF.md](HANDOFF.md) and [docs/DEVLOG.md](docs/DEVLOG.md): current state and history
- [SECURITY.md](SECURITY.md): reporting a problem
- [RELEASING.md](RELEASING.md): the release flow
- [CHANGELOG.md](CHANGELOG.md)

MIT licensed. See [LICENSE](LICENSE).

If it's useful to you, you can [buy me a coffee on Ko-fi](https://ko-fi.com/raehvyn).
