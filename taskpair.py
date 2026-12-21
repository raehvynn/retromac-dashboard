#!/usr/bin/python3 -I
"""Private two-peer task sync. Only the host initiates SSH."""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import config
import taskedit

STATE = Path(config.CONFIG_DIR) / "pair"
TASKS = Path(taskedit.TASKS_FILE)


def save(name, text):
    STATE.mkdir(mode=0o700, parents=True, exist_ok=True)
    taskedit._write(str(STATE / name), [text])


def status():
    try:
        path = STATE / "status"
        value = path.read_text()
        if value == "paired" and time.time() - path.stat().st_mtime > 180:
            return "offline"
        return value
    except OSError:
        return "local"


def version():
    try:
        return TASKS.stat().st_mtime_ns
    except OSError:
        return None


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


def replace(old, new):
    if old == new:
        return
    save("backup-" + str(time.time_ns()), old)
    taskedit.install(old, new)
    for path in sorted(STATE.glob("backup-*"))[:-30]:
        path.unlink()


def merge(base, local, peer):
    if local == peer or peer == base:
        return local
    if local == base:
        return peer
    with tempfile.TemporaryDirectory() as tmp:
        files = []
        for name, text in zip(("local", "base", "peer"), (local, base, peer)):
            path = Path(tmp) / name
            path.write_text(text)
            files.append(path)
        result = subprocess.run(["git", "merge-file", "-p", *files],
                                capture_output=True, text=True)
        if result.returncode:
            return None
        return result.stdout


def receive():
    if config.get("DASH_PAIR") != "peer":
        raise ValueError("peer disabled")
    req = json.load(sys.stdin)
    old = TASKS.read_text()
    if req.get("read"):
        print(json.dumps(old))
        return
    if digest(old) != req["expected"]:
        raise ValueError("peer changed")
    if req.get("conflict"):
        save("status", "conflict")
        return
    replace(old, req.get("new", old))
    save("status", "paired")
    if "new" in req:
        import re
        subprocess.run(["pkill", "-HUP", "-u", str(os.getuid()), "-f",
                        "^/usr/bin/python3 -I " + re.escape(str(HERE / "dashboard.py")) + "$"])


def remote(request):
    target = config.get("DASH_PAIR_HOST")
    if not target or target.startswith("-"):
        raise ValueError("missing peer")
    return subprocess.run(["ssh", "-oBatchMode=yes", "-oStrictHostKeyChecking=yes",
                           "-oConnectTimeout=5", target,
                           "cd ~/dev/projects/retromac-apps/todolist-dashboard && ./taskpair.py receive"],
                          input=json.dumps(request), capture_output=True, text=True,
                          check=True, timeout=12).stdout


def sync():
    base = (STATE / "base").read_text()
    local = TASKS.read_text()
    peer = json.loads(remote({"read": True}))
    new = merge(base, local, peer)
    request = {"expected": digest(peer)}
    if new is None:
        save("peer-conflict", peer)
        save("local-conflict", local)
        save("status", "conflict")
        remote(dict(request, conflict=True))
        return
    if peer != new:
        request["new"] = new
    remote(request)
    replace(local, new)
    save("base", new)
    save("status", "paired")


if __name__ == "__main__":
    os.umask(0o077)
    if sys.argv[1:] == ["receive"]:
        receive()
    elif config.get("DASH_PAIR") == "host":
        STATE.mkdir(mode=0o700, parents=True, exist_ok=True)
        with (STATE / "lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            try:
                sync()
            except (OSError, ValueError, subprocess.SubprocessError):
                save("status", "offline")
