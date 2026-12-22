# How to use your dashboard / to-do list

The dashboard is the little terminal-style window that sits in the corner of
your biggest screen. It shows everything you have going on in one place so you
don't have to remember it. You don't "run" it day to day. It starts itself when
you log in, and the only thing you ever edit is one text file.

---

## The one thing to remember

**Your to-do list is a plain text file: `tasks.md`.**

Open it, change it, save it. The dashboard picks up the change within a minute.

It lives in the dashboard folder (the folder you cloned), unless you point
`DASH_TASKS` somewhere else. On the first start it is created from
`tasks.example.md`. Click **tasks.md** on the help tab to open it.

If you use Claude Code, you can also tell it "add a task: ..." or "what's on my
list?" and point it at that same file.

---

## How to write tasks

Tasks are grouped by **project**, then by **when**: Now, Next, or Waiting.

```
## Kitchen reno                  <- a project (becomes a block on the dashboard)

### Now                          <- doing it now
- [ ] Pick the countertop

### Next                         <- coming up
- [ ] Order the cabinets

### Waiting                      <- stuck on somebody else
- [ ] Contractor: quote
```

### Item tricks

| You type                                  | What you get                           |
|-------------------------------------------|----------------------------------------|
| `- [ ] Call the bank`                     | A normal open task                     |
| `- [ ] ! Call the bank`                   | **Flagged**: shows in amber            |
| `- [ ] Pick the countertop \| still comparing` | Text after the `\|` shows small and dim (a note) |
| `- [x] Call the bank`                     | Done: shows dimmed, then hides once a project has more than 2 done items |
| `- [ ] Pay the electric @12-16`           | A **due date**: shows as a coloured `@12-16 16d` chip and on the calendar (`@2027-01-05` works too) |
| `- [x] Call the bank \| 11-30`            | A done item with a date in its note shows as "done" on that day in the calendar |

(In the file, type a plain `|`. The backslash above is only there so this
table displays properly.)

### Common jobs

- **Add a task:** add a new `- [ ] ...` line under the right project and
  Now/Next/Waiting heading.
- **Finish a task:** change `[ ]` to `[x]`. (You can delete the line later.)
- **Move something from Next to Now:** cut the line and paste it under `### Now`.
- **New project:** add a new `## Project name` line, then a `### Now` (or
  Next/Waiting) heading, then your items.
- **Flag something urgent:** put `!` right after the checkbox.

Tips:
- Keep the dash and the brackets exactly like `- [ ]` (space inside the brackets).
- The big comment block at the top of `tasks.md` is a reminder of this format.
  Leave it in place.
- If something doesn't show up, it's almost always a missing `## Project` or
  `### Now/Next/Waiting` heading above it.

---

## What's on the dashboard

| Section          | Where it comes from                                         |
|------------------|-------------------------------------------------------------|
| **Accounts**     | `accounts.csv` in your money folder: balances you type in, with a total (top of the window) |
| **Tasks**        | `tasks.md` (what you edit)                                  |
| **Projects**     | Every git repo in your projects folder (`DASH_PROJECTS`, default `~/dev/projects`): branch, uncommitted files, how long since the last commit |
| **Recent notes** | Newest HANDOFF / BUILD_STATUS / PLAN files                  |
| **Bills**        | Due in the next 30 days: `subscriptions.csv` in your money folder + Orage entries in a "bills" category. Click one to open its statement |
| **Extra panes**  | Optional, below bills: one block per `*.pane.json` file in `DASH_PANES` (see below) |
| **Memory**       | The titles in Claude Code's memory index (if you use it)    |

**Tasks** and **Accounts** are the two things you write by hand. The rest fill in on their own.

**Clicking:** click a project or a note row and it opens in your file manager /
default app. For safety it only opens folders and documents (text, markdown,
PDF, CSV, images), never programs, scripts or `.desktop` launchers. There is no
right-click menu.

**Missing a pane?** Each one only shows when its data exists. The money folder
is `DASH_MONEY` (default `~/projects/money`); copy `examples/money/` there to
start. Every path is listed in `config.example.env`.

---

## Accounts (balances at the top)

The top of the dashboard lists your accounts (bank, cards, payment apps) with a
total. It reads `accounts.csv` in your money folder. Nothing connects to your
banks: you type the numbers, so there are no logins stored anywhere.

To update one, open the file, change `balance` and `as_of` (today's date), save:

```
name,owner,kind,balance,as_of,notes
Checking,personal,bank,2314.55,2026-11-29,
```

- Balance is a plain number (`2314.55`); a negative is `-15.25`.
- The age on the right turns amber after 7 days, so you can see what's stale.
- **Click the "accounts" header** to hide the numbers (shows `••••`). Click again to show.
  It remembers your choice.
- Never put account numbers or logins in the file.

---

## Clicking things

- **Tick a task off:** click its `[ ]` box. Click `[x]` again to untick.
- **Delete a task:** hover the line, click the `×` on the right, then click
  `del?` within 3 seconds. Deleted lines are saved in `tasks-trash.md`, so you
  can paste one back.
- **"+N more next":** click it to show the whole Next list (click "show less" to fold).
- **Back Burner:** parked stuff lives in a `## Back Burner` project at the bottom
  of `tasks.md`. It's folded on the dashboard; click its name to open it.
- **Milestones:** ticked items in a `## Milestones` project always stay visible,
  starred instead of crossed out.

## Optional tools

**Deskflow.** Install your own trusted executable named `deskflow` in
`~/.toolbelt` or the directory set by `DASH_TOOLBELT`. Keep that directory
writable only by you. Click **.toolbelt → Reconnect Deskflow** to run it
in xfce4-terminal. [See the tab](docs/screenshot-toolbelt.png). The release
contains no connection script, addresses or keys.

**Pairing.** Back up and reconcile both task lists first. The host and peer
need Git and matching copies of the dashboard. The SSH receiver expects the
peer checkout at `~/dev/projects/retromac-apps/todolist-dashboard`.
Verify the SSH host key and noninteractive login before enabling pairing.
In each private config.env set `DASH_CLAUDE=0`. Set `DASH_PAIR=peer` on the
receiver. On the host, put an exact copy of the agreed tasks.md at
`~/.config/retromac-dashboard/pair/base` in a private directory. Set
`DASH_PAIR=host` and `DASH_PAIR_HOST` to the trusted SSH alias. Restart both.

The host checks at refresh and after edits. Both machines retain up to 30
replaced lists. On conflict, compare local-conflict and peer-conflict with
base in the host pair directory. Reconcile the files manually. Remove
DASH_PAIR and restart to disable pairing.

## Sync (⟳ in the top bar)

**Off until you turn it on** (`./install-autostart.sh --claude on`). It needs
[Claude Code](https://claude.com/claude-code) installed and signed in, and it
uses your Claude plan's tokens.

Sync looks at what you've actually done since the last sync (git commits, notes
Claude saved, and what you typed to Claude Code) and asks Claude to tick finished
items and add new ones. It runs by itself every 4 hours, or click **⟳ sync**.

- If nothing new happened, it doesn't call Claude at all (no tokens spent).
- It can tick, add and move items, but never drop one of your open items.
- Every change is listed in `sync-log.md`. Hover the ⟳ button to see the last result.
- Old versions of `tasks.md`: `~/.cache/retromac-dashboard/backups/` (last 30).
- From a terminal: `python3 sync.py --dry-run` shows what it would change.
- Change the interval: `DASH_SYNC_HOURS=6` (0 turns auto sync off) in config.env.
- What it sends to Claude: your current `tasks.md`, deleted lines, git commit
  subjects, changed Claude memory notes and prompts you typed into Claude Code
  since the last sync. Nothing else leaves your machine.

---

## Refreshing

It updates itself every **60 seconds**. To force an update right now:

```
kill -HUP $(pgrep -f '^/usr/bin/python3 -I .*/dashboard\.py$')
```

---

## Bills (the Money section)

The Bills section stays empty until you give it real data. Two sources (the
money folder is `DASH_MONEY`, default `~/projects/money`; `examples/money/`
has a starter file):

1. **`subscriptions.csv`**: every bill, recurring or one-off. Rows that start
   with `EXAMPLE` are ignored. Columns: `name, amount, frequency, day, month,
   account, owner, category, autopay, cancel_url, notes, file, start`.
   `frequency` is weekly / monthly / quarterly / yearly / once (for `once`,
   `day` is a full date like `2026-12-16`). `file` is the statement PDF, relative
   to the money folder (`bills/recurring/...`): clicking the bill opens it.
   `start` (optional, a full date) hides due dates before that day: for an extension, add a
   `once` row on the new date and set `start` on the repeating row.
2. **The Orage calendar** (Applications → Office → Orage Globaltime/Calendar): anything
   you add there shows on the dashboard's calendar tab. Give it the category
   `bills` and it counts as a bill. Put a file or folder path in the description
   and clicking it opens that. (If the same bill is also in the CSV on the same
   day, the dashboard shows it once.)

A `bills.ics` file in the money folder is never read (so a calendar export
made from the CSV doesn't count bills twice).

---

## Extra panes (optional)

Any script of yours can add a small block to the list view. Point `DASH_PANES`
in `config.env` at a folder and have the script write `<name>.pane.json` files
there, in the format of `examples/panes/example.pane.json`: a title, an optional
badge, up to 12 label/value rows (with an optional tag and a level of `ok`,
`warn` or `bad` for colour) and a note. The dashboard only reads the numbers;
no code runs. At most 4 files are shown, each under 32 KB. A file must belong
to you and not be writable by others, or it's skipped. If `generated` is older
than `stale_after` seconds, the block is marked stale.

## Meds (optional)

Refill dates for medication you take. Off until `meds.csv` exists in your health folder
(`DASH_HEALTH`, default `~/projects/health`). Copy `examples/health/` there and edit.
Keep that folder out of git: it is private.

- `meds.csv`: `name,dose,prescriber,pharmacy,last_fill,days_supply,early_days,portal,notes`.
  Next due = last fill + days supply. Earliest fill = due minus `early_days` (0 if your pharmacy
  can't fill early). Rows starting `EXAMPLE` are ignored.
- **[filled today]** (click twice) sets last fill to today.
- Medication prompts you type to Claude are dropped before sync and weekly reviews, so health
  details are not handed to `claude -p`.

## Hardware tab

Live readout of the machine: temperatures (CPU cores, memory, chipset, battery, case), fan speed, CPU,
memory, swap, disk, battery and power, a short history as text sparklines, and the specs. It reads
`/sys` and `/proc` directly, needs no root, and refreshes every few seconds only while the tab is
showing (`DASH_HW_SECONDS`, default 4). Leave the tab and it stops.

Red means 85 C or more, amber 70 C or more. A fan stuck at full speed with the CPU hot is a cooling
problem (dust, old thermal paste), not something a setting fixes.

**Fan control** works on Apple laptops running `mbpfan`. Run `./install-fan-helper.sh` once (one password
prompt) to turn it on; `--remove` undoes it.

- **Presets** `cool`, `balanced`, `quiet`, `max` move mbpfan's three temperature thresholds. `balanced` is
  mbpfan's usual setting.
- **Min speed** slider sets the *lowest* speed mbpfan may run. It is a floor: mbpfan still raises the fan when
  it is hot, and nothing here can cap the top speed.
- Safety is enforced by the root helper, not the window: full speed is always reached by 80 C, only fixed
  preset names or one clamped number are accepted, and the original `/etc/mbpfan.conf` is kept as
  `/etc/mbpfan.conf.retromac-orig` and restored if mbpfan fails to restart.
- Without the helper the tab still works; the fan controls show as off.
- The helper installs a polkit rule so *you, at your own desktop* can run only that helper without a
  password. Read `fanctl/retromac-fan` and `fanctl/org.retromac.fan.policy` first.

**Desktop PC controls** (tested on a Ryzen with a Radeon RX 5700, an ASUS X570 board and an NZXT Smart
Device v2). The same `./install-fan-helper.sh` sees there is no mbpfan and installs the PC helper instead:
`/usr/local/sbin/retromac-hw`, a small fan service (`/etc/init.d/retromac-hw`, started at boot), its polkit
rule, and `/etc/retromac-hw.conf` for your choices. It also loads `nct6775` so the motherboard fans and
temperatures show up. Nothing changes until you click something.

- **case fans** `quiet` / `balanced` / `cool` / `max` follow the hotter of the CPU and the graphics card.
  `leave` hands them back (they keep their last speed: these fans have no automatic mode of their own).
- **gpu fan** `auto` is the card's own curve. The presets follow the hotspot temperature; a hotspot of
  95 C or more always runs the fan flat out, and if the hotspot can't be read the card gets its own curve back.
- Every curve reaches 100 % by 90 C. Fans go up at once and down slowly, so they don't hunt.
- **power limit** slider: within the card's own range (for an RX 5700, 75 to 150 W). Lower is cooler and
  quieter, and costs a little speed.
- **clocks** `auto` / `low` / `high` and **profile** (default, 3d, powersave, video, vr, compute) are the
  amdgpu driver's own settings.
- **boost** on/off and **governor** (whatever the kernel offers) for the CPU.
- **cpu fan** `quiet` / `balanced` / `cool` / `max` rewrite the five-point curve inside the motherboard's fan
  chip (the same curve the BIOS Q-Fan page sets). The chip runs it, so it keeps working if the dashboard or the
  service stops. Every preset is at 100 % by 80 C on the chip's CPU sensor; `bios` puts the BIOS's curve back
  (saved the first time you pick a preset). The BIOS writes its own curve at every boot, so the service
  re-applies yours. The CPU header is `pwm2` (ASUS); set `cpu_fan_pwm = N` in `/etc/retromac-hw.conf` for
  another board. PBO and memory profiles are BIOS settings.
- **Voltage and clock tuning** for the graphics card is locked by the kernel until you add
  `amdgpu.ppfeaturemask=0xfff7ffff` to the kernel line and reboot; the tab says which state you're in.
- When the service stops, the graphics fan goes back to the card's curve and the case fans to 60 %.
- Choices are re-applied at boot by the service. Read `fanctl/retromac-hw` and `fanctl/retromac-hw.init`
  first. `--remove` stops the service and deletes all of it.

## Help tab

Click **help** under the title bar for a one-screen version of this guide: how it
works, the task format, the calendar colours and the commands. Green names in it
open the file or folder.

---

## Bill reminders in Claude's memory (optional)

When this is on, the dashboard keeps a note called `upcoming-bills` in Claude's
memory (`DASH_MEMORY_DIR`, default `~/.claude/memory`) listing the bills due in the next 30 days, so Claude can
remind you about pay-by-hand ones in any chat. It holds **only** each bill's name,
amount, due date and autopay yes/no: never account numbers, notes, statement files
or balances. It updates itself as bills change.

The installer asks about it once. Change it any time:

```
./install-autostart.sh --bill-memory on     # or off (off also deletes the note)
```

The setting lives in `~/.config/retromac-dashboard/config.env`.

---

## Calendar tab

Click **calendar** under the title bar (click **list** to go back; it remembers).

- A month grid with a coloured dot per entry. ‹ › change month; click the month
  name to jump back to today. Hover a day for its list; click a day to show it below.
- Colours: **red** bill you pay by hand · **amber** autopay · **violet** task with
  an `@date` · **blue** Orage reminder · **green** ticked off that day · **teal**
  work (git commits, one dot per day).
- Below the grid: **coming up** (next 30 days) and **recent work** (last 7 days).
  Click a row to open its file, folder or repo.

---

## Weekly reviews

Needs the Claude features on (`--claude on`), same as sync.

Every week (Mon–Sun) gets a written review in `DASH_REVIEWS` (default `~/documents/weekly-reviews/`):
`README.md` lists them all, newest first, one line each; the files are in
year folders (`2026/2026-11-23-week-48.md`). Each review has highlights, a
section per project (done / moved forward / started / parked), money, and
what's coming up, then the raw ticked items and commits at the bottom.

The dashboard writes last week's review on its own (checks every 30 minutes,
so on Monday it appears without you doing anything). Click **reviews** at the
top right to open the folder. By hand:

```
cd <dashboard folder>
/usr/bin/python3 weekly.py                     # last week (skips if already written)
/usr/bin/python3 weekly.py --week 2026-11-16   # any week, by a date inside it
/usr/bin/python3 weekly.py --week 2026-11-23 --force   # rewrite one
```

---

## Starting, stopping, and autostart

After `./install-autostart.sh` it starts at every login (about 20 seconds after
you log in, so it appears after the desktop and wallpaper).

```
cd <dashboard folder>

./launch.sh                       # start it now (DASH_DELAY=0 ./launch.sh to skip the 20 s wait)
./install-autostart.sh --status   # is autostart on?
./install-autostart.sh            # turn autostart on
./install-autostart.sh --remove   # turn autostart off
```

To close it for now, find its process and stop it:

```
kill $(pgrep -f '^/usr/bin/python3 -I .*/dashboard\.py$')
```

(Use that exact command. Running `pkill -f dashboard.py` from a terminal kills
your own terminal because the command contains the text it's searching for.)

It sits on the biggest screen (or `DASH_PREFERRED`, e.g. `HDMI-1`). On an
external or big screen it is a tall panel top-right; on a small laptop screen it
is a short panel bottom-right, out of the way of desktop widgets like conky.

**Move it:** drag the top bar. It remembers the spot for that screen and
resolution. Click **lock** in the top bar to hold it in place (click **locked**
to unlock). Double-click the bar to put it back in its corner.

---

## If something looks wrong

| Problem                           | Try this |
|-----------------------------------|----------|
| Task doesn't appear               | Check the format above (heading above it? `- [ ]` exact?), then refresh with `kill -HUP ...` |
| Dashboard isn't there after login | `./install-autostart.sh --status`. Then read `~/.cache/retromac-todolist-dashboard.log` to see what happened on the last start. |
| Window blanks or flickers on hover | Set `DASH_GPU=1` in `~/.config/retromac-dashboard/config.env` and restart the dashboard. |
| Window frozen / not answering     | It restarts itself after about a minute (`DASH_HANG_SECONDS`, 0 = off). The log (`~/.cache/retromac-todolist-dashboard.log`, previous run in `.log.prev`) has `watchdog:` lines saying which thread was stuck. Normal `kill` does not work on a frozen window: use `kill -9`. |
| Want to see the raw data          | `python3 collect.py --once \| python3 -m json.tool` (from the dashboard folder) |
| Computer running hot              | The dashboard is built to be light (about 0-1% CPU, no animation). If you suspect it, close it with the `kill` command above and see if temps drop. |

---

## Where everything lives

```
<dashboard folder>/
  tasks.md            <- YOUR to-do list (the only file you edit; private, never committed)
  tasks.example.md    <- sample list; tasks.md starts as a copy of it
  config.example.env  <- every setting, explained (real one: ~/.config/retromac-dashboard/config.env)
  examples/money/     <- starter subscriptions.csv and accounts.csv
  HOW-TO-USE.md       <- this guide
  README.md           <- short project overview
  AGENTS.md           <- notes for Claude/agents working on the code
  dashboard.py / dashboard.html / collect.py / launch.sh / install-autostart.sh
  taskedit.py / sync.py / weekly.py
                      <- the program itself (no need to touch)
```

## Roadmap

Put one file per project in ~/.config/retromac-dashboard/roadmaps (override with DASH_ROADMAPS). Use a filename like demo.roadmap.json and chmod 600. The collector reads up to 32 owner-controlled files of 32 KiB each. Keep milestones current manually. Select a project in Roadmap to change its reference card under AI as well.

```json
{"schema":1,"title":"Example","now":["Test the reader"],"next":["Check recovery"],"later":["Add audio"],"done":["Build the prototype"],"family":["Reviewer · check proposed edits"]}
```
