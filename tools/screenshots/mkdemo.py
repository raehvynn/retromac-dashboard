#!/usr/bin/env python3
"""Build a fake demo dataset (repos, tasks, bills, accounts, a made-up medication, AI usage) for screenshots.

  mkdemo.py <empty-folder>

Everything is invented and every date is relative to today, so the screenshots can be rebuilt on
any day. Nothing here is read from your real files.
"""
import datetime as dt
import os
import subprocess
import sys

D = sys.argv[1]
today = dt.date.today()


def md(offset):
    d = today + dt.timedelta(days=offset)
    return "%02d-%02d" % (d.month, d.day)


def iso(offset):
    return (today + dt.timedelta(days=offset)).isoformat()


env = dict(os.environ, GIT_AUTHOR_NAME="Demo", GIT_AUTHOR_EMAIL="demo@example.com",
           GIT_COMMITTER_NAME="Demo", GIT_COMMITTER_EMAIL="demo@example.com")


def git(repo, *args, when=None):
    e = dict(env)
    if when:
        e["GIT_AUTHOR_DATE"] = e["GIT_COMMITTER_DATE"] = when
    subprocess.run(["git", "-C", repo, *args], env=e, check=True, capture_output=True)


# name -> days back (0 = today) with a commit
repos = {"photo-site": [7, 6, 3, 1, 0], "garden-planner": [5, 4, 0], "music-tools": [8, 0]}
for name, days in repos.items():
    r = os.path.join(D, "projects", name)
    os.makedirs(r)
    subprocess.run(["git", "init", "-q", "-b", "main", r], check=True)
    for i, back in enumerate(days):
        with open(os.path.join(r, "notes.txt"), "a") as f:
            f.write("%s change %d\n" % (name, i))
        when = (dt.datetime.now() if back == 0 else dt.datetime.combine(today - dt.timedelta(days=back), dt.time(10, 10 + i)))
        git(r, "add", "-A")
        git(r, "commit", "-q", "-m", "%s: update %d" % (name, i), when=when.replace(microsecond=0).isoformat())
site = os.path.join(D, "projects", "photo-site")
open(os.path.join(site, "gallery.html"), "w").write("<h1>draft</h1>\n")          # two uncommitted files
open(os.path.join(site, "PLAN.md"), "w").write("# Plan: launch the photo site\n\n- gallery\n- about page\n")

open(os.path.join(D, "tasks.md"), "w").write("""# Tasks

## Photo site

### Now
- [ ] ! Pick the gallery layout @%s | due Friday
- [ ] Resize the hero images @%s
- [ ] Write the about page
- [ ] Set up the contact form
- [x] Publish the first draft | %s

### Waiting
- [ ] Domain transfer | waiting on the registrar

## Garden planner

### Now
- [ ] Order seeds @%s

### Next
- [ ] Build the watering schedule
- [x] Sketch the spring beds | %s

## Home

### Now
- [ ] Pay the electric bill @%s
- [ ] Back up the laptop

## Back Burner
- [ ] Learn to bake sourdough
""" % (md(2), md(3), md(-1), md(6), md(-5), md(5)))

os.makedirs(os.path.join(D, "money"))
open(os.path.join(D, "money", "accounts.csv"), "w").write("""name,owner,kind,balance,as_of,notes
Checking,personal,bank,1250.00,%s,
Savings,personal,bank,4800.00,%s,
Business checking,business,bank,2310.55,%s,
Card A,personal,credit,-215.40,%s,
""" % ((iso(-4),) * 4))
open(os.path.join(D, "money", "subscriptions.csv"), "w").write("""name,amount,frequency,day,month,account,owner,category,autopay,cancel_url,notes,file
Streaming service,15.49,monthly,%d,,Card A,personal,streaming,yes,,,
Electric,92.10,monthly,%d,,,personal,utilities,no,,,
Phone plan,45.00,monthly,%d,,Card A,personal,phone,yes,,,
Internet,60.00,monthly,%d,,Checking,personal,utilities,yes,,,
AI assistant plan,20.00,monthly,3,,Card A,personal,ai,yes,,,
Chat assistant,20.00,monthly,17,,Card A,personal,ai,yes,,,
""" % ((today + dt.timedelta(days=6)).day, (today + dt.timedelta(days=5)).day,
       (today + dt.timedelta(days=20)).day % 28 + 1, (today + dt.timedelta(days=11)).day))

os.makedirs(os.path.join(D, "memory"))
open(os.path.join(D, "memory", "MEMORY.md"), "w").write("""- [Photo site](photo-site.md) - launch plan and gallery notes
- [Garden planner](garden-planner.md) - seed order and bed layout
- [Prefers short answers](prefers-short-answers.md) - keep replies brief
""")

os.makedirs(os.path.join(D, "health"))
open(os.path.join(D, "health", "meds.csv"), "w").write("""name,dose,prescriber,pharmacy,last_fill,days_supply,early_days,portal,notes
Vitamin D,2000 IU,Dr. Example,Example Pharmacy,%s,30,2,Portal,demo data
""" % iso(-19))
os.makedirs(os.path.join(D, "home"))

# AI tab: a made-up 14 days of Claude Code session logs, a saved plan-limit reading and a status line
# setting in the throwaway HOME (the numbers are invented; only the shape matches the real files)
import json, time  # noqa: E402
tdir = os.path.join(D, "transcripts", "demo-project")
os.makedirs(tdir)
with open(os.path.join(tdir, "demo.jsonl"), "w") as f:
    n = 0
    for back in range(13, -1, -1):
        day = dt.datetime.combine(today - dt.timedelta(days=back), dt.time(14, 0)).astimezone(dt.timezone.utc)
        for model, k in (("claude-opus-5-5", 9), ("claude-sonnet-5-5", 4), ("claude-haiku-5-5", 1)):
            for i in range(((back * 7 + k * 3) % 11 + 2) * k):
                n += 1
                f.write(json.dumps({"type": "assistant", "sessionId": "demo-%d-%d" % (back, i % 3),
                                    "timestamp": (day + dt.timedelta(minutes=i)).strftime("%Y-%m-%dT%H:%M:%S.000Z"),
                                    "message": {"id": "msg_demo_%d" % n, "model": model, "usage": {
                                        "input_tokens": 40, "cache_read_input_tokens": 52000,
                                        "cache_creation_input_tokens": 1800, "output_tokens": 900 + (n * 37) % 1400}}}) + "\n")
now = int(time.time())
os.makedirs(os.path.join(D, "home", ".cache", "retromac-dashboard"))
json.dump({"as_of": now - 240, "model": "opus 5.5",
           "five_hour": {"used": 38.0, "left": 62.0, "resets_at": now + 2 * 3600 + 25 * 60},
           "seven_day": {"used": 21.0, "left": 79.0, "resets_at": now + 4 * 86400 + 3 * 3600}},
          open(os.path.join(D, "home", ".cache", "retromac-dashboard", "claude-limits.json"), "w"))
os.makedirs(os.path.join(D, "home", ".claude"))
json.dump({"statusLine": {"type": "command", "command": "python3 -I aiusage.py --statusline"}},
          open(os.path.join(D, "home", ".claude", "settings.json"), "w"))

# Codex: one made-up session log per day, with a plan-limit snapshot in each token event
total = 0
for back in range(13, -1, -1):
    day = dt.datetime.combine(today - dt.timedelta(days=back), dt.time(0, 0)).astimezone(dt.timezone.utc)
    cdir = os.path.join(D, "codex", "sessions", day.strftime("%Y"), day.strftime("%m"), day.strftime("%d"))
    os.makedirs(cdir, exist_ok=True)
    with open(os.path.join(cdir, "rollout-demo-%d.jsonl" % back), "w") as f:
        total = 0
        for model, count in (("gpt-5-codex", (back * 5) % 9 + 6), ("gpt-5-mini", back % 4 + 2)):
            ts = day.strftime("%Y-%m-%dT%H:%M:%S.000Z")
            f.write(json.dumps({"type": "turn_context", "timestamp": ts, "payload": {"model": model}}) + "\n")
            for i in range(count):
                last = {"input_tokens": 42000, "cached_input_tokens": 36000, "output_tokens": 700 + i * 90}
                last["total_tokens"] = last["input_tokens"] + last["output_tokens"]
                total += last["total_tokens"]
                f.write(json.dumps({"type": "event_msg", "timestamp": ts, "payload": {
                    "type": "token_count",
                    "info": {"total_token_usage": {"total_tokens": total}, "last_token_usage": last},
                    "rate_limits": {"limit_id": "codex",
                                    "primary": {"window_minutes": 300, "used_percent": 27, "resets_at": now + 3 * 3600},
                                    "secondary": {"window_minutes": 10080, "used_percent": 34,
                                                  "resets_at": now + 5 * 86400}}}}) + "\n")
print("demo data built in", D)
