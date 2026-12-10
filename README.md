# RetroMac Dashboard — Mark I

An always-on, terminal-style window for the corner of your Linux desktop. It
starts at login and shows everything you have going on in one place: your task
list, git repos, bills, account balances and a calendar.

![RetroMac Dashboard with example data](docs/screenshot.png)

Built for an old MacBook Pro running XFCE, so it stays light: about 0–1% CPU,
no animation, software rendering, refreshes once a minute.

## What it shows

- **Tasks** from one plain-text file, `tasks.md`, grouped by project (Now / Next / Waiting, plus a folded Back Burner). Click `[ ]` to tick, `×` twice to delete
- **Projects**: every git repo in your projects folder (branch, uncommitted files, last commit age)
- **Recent notes**: newest `HANDOFF.md` / `BUILD_STATUS.md` / `PLAN.md` files in those repos
- **Accounts**: balances you type into `accounts.csv` (no bank logins). Click the header to hide the numbers
- **Bills** due in the next 30 days, from `subscriptions.csv` and the XFCE Orage calendar
- **Calendar tab**: month grid with bills, reminders, due tasks (`@12-16`), ticked items and commits
- **Hardware tab**: live temperatures, fan speed, CPU, memory, disk and battery. On Apple laptops with
  `mbpfan` it also has fan presets and a minimum-speed slider (one-time `./install-fan-helper.sh`)
- **Help tab**: the one-screen version of the guide

Optional, if you use [Claude Code](https://claude.com/claude-code) (all off by default):

- **⟳ sync**: Claude ticks finished tasks and adds new ones from your recent commits, notes and prompts. It can never drop one of your open items, and every change is logged and backed up
- **Weekly reviews**: a short written review of each week in `~/documents/weekly-reviews`
- **Memory pane** and **bill reminders** in Claude Code's memory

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
| `DASH_TRANSCRIPTS` | `~/.claude/projects` | Claude Code session logs (read by sync) |
| `DASH_ORAGE` | `~/.local/share/orage/orage.ics` | Orage calendar |
| `DASH_REVIEWS` | `~/documents/weekly-reviews` | Where weekly reviews go |
| `DASH_TITLE` | `retromac://dashboard` | Text in the top bar |
| `DASH_PREFERRED` | biggest screen | Monitor name, e.g. `HDMI-1` |
| `DASH_SYNC_HOURS` | `4` | Hours between automatic syncs (`0` = only on click) |

Panes with no data just stay empty. Restart the dashboard after changing a path.

## Privacy

The dashboard reads local files and makes no network connections. Its page runs
under a strict Content Security Policy, and clicking a row only opens folders and
documents, never programs or `.desktop` launchers.

The one thing that sends data anywhere is the optional Claude features
(`DASH_CLAUDE=1`). Sync and weekly reviews send your task list, git commit
subjects, changed Claude memory notes and the prompts you typed into Claude Code
to Claude through the `claude` command, using your own Claude plan.

## More

- [HOW-TO-USE.md](HOW-TO-USE.md): the full guide
- [AGENTS.md](AGENTS.md): notes for anyone (or any coding agent) working on the code
- [SECURITY.md](SECURITY.md): reporting a problem
- [CHANGELOG.md](CHANGELOG.md)

MIT licensed. See [LICENSE](LICENSE).

If it's useful to you, you can [buy me a coffee on Ko-fi](https://ko-fi.com/raehvyn).
