"""AI tab: Claude and Codex plan limits, token use and AI subscription costs.

Three sources, all optional (anything missing just leaves its part of the tab empty):

1. Plan limits ("what's left"). Claude Code passes the account's rate limits to a status
   line command: the 5-hour window and the 7-day window, each as a percentage used plus the
   time it resets. `aiusage.py --install` sets this file as that command
   (`aiusage.py --statusline`; `--uninstall` takes it out again). It saves the numbers to
   LIMITS_FILE and prints a short status line.
   The numbers are only as fresh as the last time an interactive Claude Code session drew
   its status line, so the tab shows their age.
2. Token use. Claude Code writes every reply's token counts to its session logs
   (DASH_TRANSCRIPTS, *.jsonl). The logs are large, so they are read incrementally: each
   file's read position is kept in CACHE_FILE and only new bytes are parsed. Only the
   `usage` numbers, model, time and session id are kept, never message text.
3. Codex logs store both token counts and plan-limit snapshots. Read active and archived
   sessions incrementally, retaining only aggregate usage, scan state and limit numbers.
4. Costs. Rows of DASH_MONEY/subscriptions.csv with category `ai`.

No network calls and no credentials: everything comes from local files.
"""
import csv
import datetime as dt
import glob
import hashlib
import json
import math
import os
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import config  # noqa: E402

CACHE_DIR = os.path.join(config.HOME, ".cache", "retromac-dashboard")
LIMITS_FILE = os.path.join(CACHE_DIR, "claude-limits.json")
CACHE_FILE = os.path.join(CACHE_DIR, "aiusage-cache.json")
CODEX_CACHE_FILE = os.path.join(CACHE_DIR, "codex-usage-cache.json")
CACHE_VERSION = 1
KEEP_DAYS = 45            # per-day totals kept in the cache
SCAN_DAYS = 35            # logs untouched for longer than this are not opened
MIN_SCAN_SECONDS = 120    # collect() runs every minute; the log scan does not need to
TOKEN_KEYS = ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens", "output_tokens")
SHORT = {"input_tokens": "in", "cache_creation_input_tokens": "cw", "cache_read_input_tokens": "cr",
         "output_tokens": "out"}

_last_scan = 0.0
_last_usage = None
_last_codex_scan = 0.0
_last_codex = None


# ------------------------------------------------------------- helpers
def _atomic_write(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".tmp-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def model_name(model_id):
    """claude-opus-5-5 -> opus 5.5; claude-3-5-haiku-20241022 -> haiku 3.5."""
    m = (model_id or "").lower()
    if not m or m.startswith("<"):
        return ""
    parts = [p for p in m.replace("claude-", "").split("-") if p and not (p.isdigit() and len(p) >= 8)]
    fam = next((p for p in parts if not p.isdigit()), "claude")
    nums = [p for p in parts if p.isdigit()]
    return (fam + " " + ".".join(nums)).strip()


def _local_day(ts):
    """ISO time (UTC, ...Z) -> local YYYY-MM-DD, or '' when unreadable."""
    try:
        t = dt.datetime.fromisoformat(ts.replace("Z", "+00:00"))
        return t.astimezone().date().isoformat()
    except (ValueError, AttributeError, TypeError):
        return ""


# ------------------------------------------------------ 1. plan limits
def _window(w):
    if not isinstance(w, dict):
        return None
    used = w.get("used_percentage")
    if not isinstance(used, (int, float)) or isinstance(used, bool):
        return None
    reset = w.get("resets_at")
    if isinstance(reset, str):           # tolerate an ISO string as well as epoch seconds
        try:
            reset = dt.datetime.fromisoformat(reset.replace("Z", "+00:00")).timestamp()
        except ValueError:
            reset = None
    if isinstance(reset, (int, float)) and reset > 1e12:   # milliseconds
        reset = reset / 1000
    used = max(0.0, min(100.0, float(used)))
    return {"used": round(used, 1), "left": round(100.0 - used, 1),
            "resets_at": int(reset) if isinstance(reset, (int, float)) else 0}


def save_limits(payload, path=LIMITS_FILE, now=None):
    """Keep only the rate-limit numbers and the model from a status line payload."""
    rl = payload.get("rate_limits") if isinstance(payload, dict) else None
    out = {"as_of": int(now or time.time())}
    model = (payload.get("model") or {}) if isinstance(payload, dict) else {}
    if isinstance(model, dict) and model.get("id"):
        out["model"] = model_name(str(model["id"]))[:24]
    for key in ("five_hour", "seven_day"):
        w = _window((rl or {}).get(key))
        if w:
            out[key] = w
    if "five_hour" not in out and "seven_day" not in out:
        return out                       # API-key login, or an old Claude Code: keep the old file
    _atomic_write(path, out)
    return out


def read_limits(path=LIMITS_FILE, now=None):
    now = now or time.time()
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        return {"installed": statusline_installed()}
    out = {"installed": statusline_installed(), "as_of": int(d.get("as_of") or 0),
           "model": str(d.get("model") or "")[:24]}
    for key in ("five_hour", "seven_day"):
        saved = d.get(key) if isinstance(d.get(key), dict) else {}
        w = _window({"used_percentage": saved.get("used"), "resets_at": saved.get("resets_at")})
        if w:
            if w["resets_at"] and w["resets_at"] < now:
                w = {"used": 0.0, "left": 100.0, "resets_at": 0, "reset_passed": True}
            out[key] = w
    return out


def statusline_line(payload, saved):
    bits = []
    if saved.get("model"):
        bits.append(saved["model"])
    for key, label in (("five_hour", "5h"), ("seven_day", "7d")):
        w = saved.get(key)
        if w:
            bits.append("%s %d%% left" % (label, round(w["left"])))
    cw = payload.get("context_window") if isinstance(payload, dict) else None
    if isinstance(cw, dict) and isinstance(cw.get("used_percentage"), (int, float)):
        bits.append("ctx %d%%" % round(cw["used_percentage"]))
    return " · ".join(bits)


# ---------------------------------------------------- 2. token use
def _empty_cache():
    return {"version": CACHE_VERSION, "files": {}, "days": {}}


def _load_cache(path=CACHE_FILE, root=None):
    try:
        with open(path, encoding="utf-8") as f:
            c = json.load(f)
        if (c.get("version") == CACHE_VERSION and isinstance(c.get("files"), dict) and isinstance(c.get("days"), dict)
                and (root is None or c.get("root") == os.path.abspath(root))):
            return c
    except (OSError, ValueError, AttributeError):
        pass
    return _empty_cache()


def _add(cache, day, model, usage, session):
    d = cache["days"].setdefault(day, {"models": {}, "sessions": []})
    m = d["models"].setdefault(model, {"msgs": 0, "in": 0, "cw": 0, "cr": 0, "out": 0})
    m["msgs"] += 1
    for k in TOKEN_KEYS:
        v = usage.get(k)
        if isinstance(v, int) and v > 0:
            m[SHORT[k]] += v
    s = (session or "")[:8]
    if s and s not in d["sessions"]:
        d["sessions"].append(s)


def _scan_file(cache, path, st):
    """Parse the bytes of `path` added since the last scan. Handles a file that shrank (rewritten)."""
    ent = cache["files"].get(path)
    if ent and ent.get("size", 0) > st.st_size:
        ent = None                       # rewritten: its old totals stay (cannot be split out), start over
    start = ent["pos"] if ent else 0
    last_id = ent.get("last_id", "") if ent else ""
    if start >= st.st_size:
        cache["files"][path] = {"pos": start, "size": st.st_size, "mtime": st.st_mtime, "last_id": last_id}
        return
    pos = start
    with open(path, "rb") as f:
        f.seek(start)
        for raw in f:
            if not raw.endswith(b"\n"):
                break                    # a line still being written: read it next time
            pos += len(raw)
            if b'"usage"' not in raw or b'"assistant"' not in raw:
                continue
            try:
                d = json.loads(raw)
            except ValueError:
                continue
            msg = d.get("message") if isinstance(d, dict) else None
            if d.get("type") != "assistant" or not isinstance(msg, dict) or not isinstance(msg.get("usage"), dict):
                continue
            # one reply is logged once per content block with the same id and usage: count it once
            mid = str(msg.get("id") or d.get("requestId") or "")
            if mid and mid == last_id:
                continue
            last_id = mid
            model = model_name(msg.get("model"))
            day = _local_day(d.get("timestamp"))
            if model and day:
                _add(cache, day, model, msg["usage"], d.get("sessionId"))
    cache["files"][path] = {"pos": pos, "size": st.st_size, "mtime": st.st_mtime, "last_id": last_id}


def cache_path_for(root):
    """One cache per log folder, so a test or demo folder never mixes with the real totals."""
    if os.path.abspath(root) == os.path.abspath(config.TRANSCRIPTS_DIR):
        return CACHE_FILE
    return CACHE_FILE.replace(".json", "-%s.json" % hashlib.sha1(os.path.abspath(root).encode()).hexdigest()[:8])


def update_cache(root=None, cache_path=None, now=None):
    root = config.TRANSCRIPTS_DIR if root is None else root
    cache_path = cache_path or cache_path_for(root)
    now = now or time.time()
    cache = _load_cache(cache_path, root)
    cache["root"] = os.path.abspath(root)   # a cache made for another log folder is started over
    if not root or not os.path.isdir(root):
        return cache
    cutoff = now - SCAN_DAYS * 86400
    seen = set()
    for path in glob.glob(os.path.join(root, "**", "*.jsonl"), recursive=True):
        try:
            st = os.stat(path)
        except OSError:
            continue
        seen.add(path)
        ent = cache["files"].get(path)
        if st.st_mtime < cutoff and not ent:
            continue
        if ent and ent.get("size") == st.st_size and ent.get("mtime") == st.st_mtime:
            continue
        try:
            _scan_file(cache, path, st)
        except OSError:
            continue
    for path in [p for p in cache["files"] if p not in seen]:
        del cache["files"][path]
    oldest = (dt.date.fromtimestamp(now) - dt.timedelta(days=KEEP_DAYS)).isoformat()
    for day in [d for d in cache["days"] if d < oldest]:
        del cache["days"][day]
    try:
        _atomic_write(cache_path, cache)
    except OSError:
        pass
    return cache


def _sum(days, cache):
    tot = {"msgs": 0, "in": 0, "cw": 0, "cr": 0, "out": 0, "sessions": 0}
    by_model = {}
    sessions = set()
    for day in days:
        d = cache["days"].get(day)
        if not d:
            continue
        sessions.update(d.get("sessions", []))
        for model, m in d.get("models", {}).items():
            bm = by_model.setdefault(model, {"msgs": 0, "in": 0, "cw": 0, "cr": 0, "out": 0})
            for k in bm:
                v = m.get(k, 0)
                bm[k] += v
                tot[k] += v
    tot["sessions"] = len(sessions)
    tot["models"] = [dict(name=k, **v) for k, v in sorted(by_model.items(), key=lambda kv: -kv[1]["out"])]
    return tot


def summarize(cache, today=None):
    today = today or dt.date.today()
    span = lambda n: [(today - dt.timedelta(days=i)).isoformat() for i in range(n)]
    daily = []
    for day in reversed(span(14)):
        d = cache["days"].get(day, {})
        daily.append({"date": day,
                      "out": sum(m.get("out", 0) for m in d.get("models", {}).values()),
                      "msgs": sum(m.get("msgs", 0) for m in d.get("models", {}).values())})
    return {"today": _sum(span(1), cache), "week": _sum(span(7), cache),
            "month": _sum(span(30), cache), "daily": daily}


def token_usage(force=False):
    """Cached summary; the logs are rescanned at most every MIN_SCAN_SECONDS."""
    global _last_scan, _last_usage
    if force or _last_usage is None or time.time() - _last_scan >= MIN_SCAN_SECONDS:
        _last_usage = summarize(update_cache())
        _last_scan = time.time()
    return _last_usage


# ------------------------------------------------------ 3. Codex usage
def _codex_limits(raw, timestamp):
    if not isinstance(raw, dict) or raw.get("limit_id") not in (None, "codex"):
        return None
    windows = []
    for key in ("primary", "secondary"):
        row = raw.get(key)
        if not isinstance(row, dict):
            continue
        used, reset, minutes = (row.get(k) for k in ("used_percent", "resets_at", "window_minutes"))
        if type(used) not in (int, float) or not math.isfinite(used):
            continue
        if type(reset) not in (int, float) or not math.isfinite(reset):
            reset = None
        window = _window({"used_percentage": used, "resets_at": reset})
        if type(minutes) is int and minutes > 0:
            window["minutes"] = minutes
        windows.append(window)
    if not windows:
        return None
    return {"as_of": dt.datetime.fromisoformat(timestamp.replace("Z", "+00:00")).timestamp(),
            "windows": windows}


def _scan_codex_file(entry, path, st):
    identity = [st.st_dev, st.st_ino]
    if entry.get("identity") == identity and entry.get("size") == st.st_size and entry.get("mtime") == st.st_mtime:
        return entry
    if entry.get("identity") != identity or entry.get("size", 0) >= st.st_size:
        entry = {"pos": 0, "model": "", "total": None, "days": {}, "limits": {}}

    pos, model, total = entry["pos"], entry["model"], entry["total"]
    with open(path, "rb") as f:
        f.seek(pos)
        for raw in f:
            if not raw.endswith(b"\n"):
                break
            pos += len(raw)
            if b'"turn_context"' not in raw and b'"token_count"' not in raw:
                continue
            try:
                event = json.loads(raw)
            except ValueError:
                continue
            if not isinstance(event, dict) or not isinstance(event.get("payload"), dict):
                continue
            payload = event["payload"]
            if event.get("type") == "turn_context":
                name = payload.get("model")
                model = name[:80] if isinstance(name, str) else ""
                continue
            if event.get("type") != "event_msg" or payload.get("type") != "token_count":
                continue
            timestamp = event.get("timestamp")
            day = _local_day(timestamp)
            if not day:
                continue
            limits = _codex_limits(payload.get("rate_limits"), timestamp)
            if limits and limits["as_of"] >= entry["limits"].get("as_of", 0):
                entry["limits"] = limits
            info = payload.get("info")
            if not isinstance(info, dict):
                continue
            cumulative = info.get("total_token_usage")
            current = cumulative.get("total_tokens") if isinstance(cumulative, dict) else None
            last = info.get("last_token_usage")
            # Limit refreshes can repeat the previous response's counts. Use the
            # per-response counts once, even if the cumulative counter resets on resume.
            if type(current) is not int or current == total or not isinstance(last, dict):
                continue
            total = current
            if type(last.get("total_tokens")) is not int or last["total_tokens"] <= 0:
                continue
            _add(entry, day, model or "unknown model", {
                "input_tokens": last.get("input_tokens"),
                "cache_read_input_tokens": last.get("cached_input_tokens"),
                "cache_creation_input_tokens": last.get("cache_write_input_tokens"),
                "output_tokens": last.get("output_tokens"),
            }, "")
    entry.update(pos=pos, model=model, total=total, identity=identity, size=st.st_size, mtime=st.st_mtime)
    return entry


def scan_codex(root, cache_path=CODEX_CACHE_FILE, now=None):
    now = time.time() if now is None else now
    previous = _load_cache(cache_path, root)
    cache = _empty_cache()
    cache["root"] = os.path.abspath(root)
    limits = {}
    today = dt.date.fromtimestamp(now)
    oldest = (today - dt.timedelta(days=KEEP_DAYS)).isoformat()
    cutoff = now - KEEP_DAYS * 86400
    for folder in ("sessions", "archived_sessions"):
        for path in glob.iglob(os.path.join(root, folder, "**", "rollout-*.jsonl"), recursive=True):
            # Archived rollouts keep their filename as they move between directories.
            name = os.path.basename(path)
            if name in cache["files"]:
                continue
            try:
                st = os.stat(path)
                if st.st_mtime < cutoff:
                    continue
                entry = _scan_codex_file(previous["files"].get(name, {}), path, st)
            except OSError:
                continue
            cache["files"][name] = entry
            if entry["limits"].get("as_of", 0) > limits.get("as_of", 0):
                limits = entry["limits"]
            entry["days"] = {day: data for day, data in entry["days"].items() if day >= oldest}
            for day, data in entry["days"].items():
                daily = cache["days"].setdefault(day, {"models": {}, "sessions": []})
                daily["sessions"].append(name)
                for model, counts in data["models"].items():
                    totals = daily["models"].setdefault(model, dict.fromkeys(counts, 0))
                    for key, value in counts.items():
                        totals[key] += value
    try:
        # The combined totals are derived from the per-file counts on every scan.
        _atomic_write(cache_path, dict(cache, days={}))
    except OSError:
        pass
    return {"limits": limits, "usage": summarize(cache, today)}


def codex_block():
    global _last_codex, _last_codex_scan
    if _last_codex is None or time.time() - _last_codex_scan >= MIN_SCAN_SECONDS:
        _last_codex = scan_codex(config.CODEX_HOME)
        _last_codex_scan = time.time()
    return _last_codex


# ----------------------------------------------------------- 4. costs
PER_MONTH = {"monthly": 1.0, "yearly": 1 / 12.0, "annual": 1 / 12.0, "quarterly": 1 / 3.0,
             "weekly": 52 / 12.0}


def ai_costs(money_dir=None):
    money_dir = config.MONEY_DIR if money_dir is None else money_dir
    try:
        with open(os.path.join(money_dir, "subscriptions.csv"), newline="", encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
    except OSError:
        return {"plans": [], "monthly": 0.0}
    plans, total = [], 0.0
    for r in rows:
        name = (r.get("name") or "").strip()
        if not name or name.upper().startswith("EXAMPLE") or (r.get("category") or "").strip().lower() != "ai":
            continue
        freq = (r.get("frequency") or "").strip().lower()
        try:
            amount = float((r.get("amount") or "").replace("$", "").replace(",", ""))
        except ValueError:
            amount = 0.0
        per_month = round(amount * PER_MONTH.get(freq, 0.0), 2)
        total += per_month
        plans.append({"name": name[:40], "amount": round(amount, 2), "freq": freq[:12], "per_month": per_month})
    return {"plans": plans, "monthly": round(total, 2)}


# ------------------------------------------------------ status line setup
SETTINGS_FILE = os.path.join(config.HOME, ".claude", "settings.json")


def statusline_command():
    return "python3 -I %s --statusline" % os.path.abspath(__file__)


def statusline_installed(settings=SETTINGS_FILE):
    try:
        with open(settings, encoding="utf-8") as f:
            sl = json.load(f).get("statusLine") or {}
    except (OSError, ValueError, AttributeError):
        return False
    return "aiusage.py" in str(sl.get("command", ""))


def install_statusline(settings=SETTINGS_FILE, remove=False):
    """Point Claude Code's status line at this file. Never replaces someone else's status line."""
    try:
        with open(settings, encoding="utf-8") as f:
            raw = f.read()
        data = json.loads(raw) if raw.strip() else {}
    except FileNotFoundError:
        raw, data = "", {}
    current = data.get("statusLine")
    ours = isinstance(current, dict) and "aiusage.py" in str(current.get("command", ""))
    if remove:
        if not ours:
            return "no aiusage status line to remove"
        del data["statusLine"]
    else:
        if current and not ours:
            return ("a different status line is already set in %s; not touching it. To use this one, set "
                    "statusLine.command to: %s" % (settings, statusline_command()))
        data["statusLine"] = {"type": "command", "command": statusline_command(), "padding": 0}
    if raw:
        with open(settings + ".bak-aiusage", "w", encoding="utf-8") as f:
            f.write(raw)
    os.makedirs(os.path.dirname(settings), exist_ok=True)
    with open(settings + ".tmp", "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
        f.write("\n")
    os.replace(settings + ".tmp", settings)
    return ("removed the status line from " if remove else "status line set in ") + settings


def block():
    """Everything the AI tab shows."""
    try:
        usage = token_usage()
    except Exception as e:               # a bad log line must not break the whole dashboard
        usage = {"error": str(e)[:120]}
    try:
        codex = codex_block()
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        codex = {"usage": {"error": "could not read Codex usage logs"}}
    return {"limits": read_limits(), "usage": usage, "codex": codex, "costs": ai_costs(),
            "statusline_cmd": statusline_command()}


def main(argv):
    if "--statusline" in argv:
        try:
            payload = json.load(sys.stdin)
        except ValueError:
            payload = {}
        try:
            saved = save_limits(payload)
        except OSError:
            saved = {}
        print(statusline_line(payload, saved))
        return 0
    if "--install" in argv or "--uninstall" in argv:
        print(install_statusline(remove="--uninstall" in argv))
        return 0
    json.dump(block(), sys.stdout, indent=2)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
