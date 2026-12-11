# tools

Developer helpers. None of them run as part of the dashboard.

| Tool | What it does |
|---|---|
| `release.sh` | The release flow (see `RELEASING.md`): `check vX.Y.Z` runs tests, the private-data scan, email and fast-forward checks and lists what would go public; `publish vX.Y.Z` (needs `PUBLIC_PUSH_OK=1`) pushes, releases and verifies. |
| `restart-dashboard.sh` | Restarts the window safely, including a frozen one (falls back to `kill -9`). |
| `screenshots/make-screenshots.sh` | Rebuilds `docs/screenshot*.png` (list, calendar, hardware, ai, help) from **fake demo data** in a throwaway folder. Needs `node` with `playwright-core` and a Chromium: set `PLAYWRIGHT_NODE_MODULES` (a `node_modules` folder holding `playwright-core`) and `CHROME_PATH`. The hardware shot scales this machine's readings to a calm example; `REAL_HW=1` keeps the real values. It refuses to save a shot that shows a home path. |
| `screenshots/mkdemo.py` | The fake dataset (repos, tasks, bills, accounts, a made-up medication, made-up AI usage and plan limits). Dates are relative to today. |
| `diagnostics/webkit_stress.py` | Hammers a bare WebKit window the way the dashboard does and reports if the GTK main loop stops answering. `--real-window` copies the dashboard's window setup; `--handle-signal usr1` reproduces the freeze that `SIGUSR1` handlers cause (see `HANDOFF.md`), `hup` is the safe control. |
| `diagnostics/freeze_monitor.sh` | Watches a running dashboard; when a thread spins it records which thread and a short strace, then leaves the window alone for inspection. Run the dashboard with `DASH_HANG_SECONDS=0` first so the watchdog doesn't restart it. |
