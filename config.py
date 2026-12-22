"""Settings for the dashboard: ~/.config/retromac-dashboard/config.env.

Plain KEY=value lines (# comments allowed, ~ is expanded in paths). An
environment variable with the same name wins over the file.
install-autostart.sh asks the questions and writes the file; edit it by hand
any time. See config.example.env for every key.

Paths are read once when the dashboard starts (restart it after changing
them). The on/off switches are re-read on every use.
"""
import os

HOME = os.path.expanduser("~")
CONFIG_DIR = os.path.join(HOME, ".config", "retromac-dashboard")
CONFIG_FILE = os.path.join(CONFIG_DIR, "config.env")


def load():
    vals = {}
    try:
        with open(CONFIG_FILE, encoding="utf-8") as f:
            for ln in f:
                ln = ln.strip()
                if ln and not ln.startswith("#") and "=" in ln:
                    k, v = ln.split("=", 1)
                    vals[k.strip()] = v.strip().strip('"').strip("'")
    except OSError:
        pass
    return vals


def get(key, default=""):
    return os.environ.get(key) or load().get(key) or default


def on(key):
    return get(key, "0").lower() in ("1", "yes", "true", "on")


def path(key, default):
    """A folder or file setting, with ~ expanded."""
    return os.path.expanduser(get(key, default))


# Where the data comes from. Anything missing just leaves its pane empty.
PROJECTS_DIR = path("DASH_PROJECTS", "~/dev/projects")        # git repos (one level, or two deep)
MONEY_DIR = path("DASH_MONEY", "~/projects/money")            # subscriptions.csv, accounts.csv
MEMORY_DIR = path("DASH_MEMORY_DIR", "~/.claude/memory")      # Claude Code memory folder
TRANSCRIPTS_DIR = path("DASH_TRANSCRIPTS", "~/.claude/projects")  # Claude Code session logs
CODEX_HOME = path("DASH_CODEX_HOME", os.environ.get("CODEX_HOME") or "~/.codex")
HEALTH_DIR = path("DASH_HEALTH", "~/projects/health")          # meds.csv (private, optional)
ORAGE_FILE = path("DASH_ORAGE", "~/.local/share/orage/orage.ics")
REVIEWS_DIR = path("DASH_REVIEWS", "~/documents/weekly-reviews")
# Optional extra panes: a folder of *.pane.json files written by your own scripts. Empty = off.
ROADMAPS_DIR = path("DASH_ROADMAPS", "~/.config/retromac-dashboard/roadmaps")
PANES_DIR = path("DASH_PANES", "")

TOOLBELT_DIR = path("DASH_TOOLBELT", "~/.toolbelt")
