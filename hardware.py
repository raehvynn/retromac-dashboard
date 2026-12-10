#!/usr/bin/env python3
"""Live hardware readout for the dashboard's hardware tab. Read-only, stdlib only.

Reads /sys and /proc directly (no `sensors`, no root): temperatures and fans from
the Apple SMC driver and coretemp, CPU/RAM/disk/battery usage, plus one-time specs.
Nothing identifying is read: no hostname, serial numbers or MAC addresses.

The fan *presets* and *minimum speed* shown here are applied by fanctl/retromac-fan
(a separate root helper, see install-fan-helper.sh); this module only reads
/etc/mbpfan.conf to say which preset is active. PRESETS must match the helper's
table: tests/test_hardware.py checks that.
"""
import collections
import glob
import os
import re
import subprocess

# Same numbers as fanctl/retromac-fan (a test keeps them in step).
PRESETS = {
    "cool":     {"low_temp": 45, "high_temp": 50, "max_temp": 70},
    "balanced": {"low_temp": 55, "high_temp": 58, "max_temp": 78},
    "quiet":    {"low_temp": 60, "high_temp": 66, "max_temp": 80},
    "max":      {"low_temp": 35, "high_temp": 36, "max_temp": 37},
}
PRESET_ORDER = ["cool", "balanced", "quiet", "max"]
FLOOR_STEP = 200

HELPER = "/usr/local/sbin/retromac-fan"
MBPFAN_CONF = "/etc/mbpfan.conf"
SMC = "/sys/devices/platform/applesmc.768"

# Apple SMC sensor keys -> (label, group). Unknown keys keep their key as the label.
SMC_NAMES = {
    "TC0P": ("CPU proximity", "cpu"), "TC0D": ("CPU die", "cpu"), "TC0E": ("CPU die E", "cpu"),
    "TC0F": ("CPU die F", "cpu"), "TC0C": ("CPU core 0", "cpu"), "TC1C": ("CPU core 1", "cpu"),
    "TC2C": ("CPU core 2", "cpu"), "TC3C": ("CPU core 3", "cpu"), "TCGC": ("CPU graphics", "cpu"),
    "TCSA": ("CPU system agent", "cpu"), "TCTD": ("CPU thermal diode", "cpu"),
    "TM0P": ("memory proximity", "memory"), "TM0S": ("memory slot", "memory"),
    "TB0T": ("battery 1", "battery"), "TB1T": ("battery 2", "battery"), "TB2T": ("battery 3", "battery"),
    "TP0P": ("chipset proximity", "chipset"), "TPCD": ("chipset die", "chipset"),
    "Th1H": ("heatsink", "case"), "Ts0P": ("palm rest", "case"), "Ts0S": ("palm rest S", "case"),
    "TW0P": ("wireless", "case"),
}
GROUP_ORDER = ["cpu", "memory", "chipset", "battery", "case"]
# The SMC reports unused sensors as 0, ~1 or -127. Real readings sit well inside this.
VALID_C = (5.0, 125.0)

HISTORY = collections.deque(maxlen=40)   # (hottest CPU C, fan rpm, cpu %) per sample
_cpu_prev = [None]


def _read(path, default=""):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read().strip()
    except OSError:
        return default


def _num(path, scale=1.0):
    try:
        return float(_read(path)) / scale
    except ValueError:
        return None


# ------------------------------------------------------------ temperatures
def temperatures(root=""):
    """[{key, label, group, c}] for every plausible sensor, hottest CPU first in each group."""
    out = []
    smc = root + SMC
    for f in sorted(glob.glob(smc + "/temp*_input")):
        n = re.search(r"temp(\d+)_input", f).group(1)
        key = _read(f"{smc}/temp{n}_label")
        c = _num(f, 1000.0)
        if c is None or not (VALID_C[0] <= c <= VALID_C[1]):
            continue
        label, group = SMC_NAMES.get(key, (key or "temp" + n, "other"))
        out.append({"key": key, "label": label, "group": group, "c": round(c, 1)})
    for hw in sorted(glob.glob(root + "/sys/class/hwmon/hwmon*")):
        if _read(hw + "/name") != "coretemp":
            continue
        for f in sorted(glob.glob(hw + "/temp*_input")):
            n = re.search(r"temp(\d+)_input", f).group(1)
            c = _num(f, 1000.0)
            if c is None or not (VALID_C[0] <= c <= VALID_C[1]):
                continue
            label = _read(f"{hw}/temp{n}_label") or "coretemp " + n
            out.append({"key": "coretemp" + n, "label": label, "group": "cpu", "c": round(c, 1)})
    rank = {g: i for i, g in enumerate(GROUP_ORDER)}
    out.sort(key=lambda t: (rank.get(t["group"], 99), -t["c"]))
    return out


def hottest_cpu(temps):
    cpu = [t["c"] for t in temps if t["group"] == "cpu"]
    return max(cpu) if cpu else None


# -------------------------------------------------------------------- fans
def fans(root=""):
    out = []
    smc = root + SMC
    for f in sorted(glob.glob(smc + "/fan*_input")):
        n = re.search(r"fan(\d+)_input", f).group(1)
        rpm = _num(f)
        if rpm is None:
            continue
        out.append({"n": int(n), "label": _read(f"{smc}/fan{n}_label") or "Fan " + n,
                    "rpm": int(rpm), "min": int(_num(f"{smc}/fan{n}_min") or 0),
                    "max": int(_num(f"{smc}/fan{n}_max") or 0),
                    "target": int(_num(f"{smc}/fan{n}_output") or 0),
                    "manual": _read(f"{smc}/fan{n}_manual") == "1"})
    return out


# ------------------------------------------------------------ fan settings
def parse_conf(text):
    """The active (uncommented) key = value pairs of mbpfan.conf, as ints."""
    vals = {}
    for ln in (text or "").splitlines():
        m = re.match(r"^\s*([a-z_0-9]+)\s*=\s*(\d+)", ln)
        if m:
            vals[m.group(1)] = int(m.group(2))
    return vals


def active_preset(conf):
    for name in PRESET_ORDER:
        if all(conf.get(k) == v for k, v in PRESETS[name].items()):
            return name
    return "custom"


def fan_settings(fan_list, conf_text=None, helper_ok=None, root=""):
    conf = parse_conf(_read(root + MBPFAN_CONF) if conf_text is None else conf_text)
    lo = fan_list[0]["min"] if fan_list else 2000
    hi = fan_list[0]["max"] if fan_list else 6200
    return {"helper": os.path.exists(root + HELPER) if helper_ok is None else helper_ok,
            "preset": active_preset(conf), "floor": conf.get("min_fan1_speed", lo),
            "floor_min": lo, "floor_max": hi, "floor_step": FLOOR_STEP,
            "low_temp": conf.get("low_temp"), "high_temp": conf.get("high_temp"),
            "max_temp": conf.get("max_temp"),
            "presets": [{"name": n, **PRESETS[n]} for n in PRESET_ORDER]}


# ------------------------------------------------------------------- usage
def _cpu_percent(root="", record=True):
    """Busy % of all CPUs since the previous call (None on the first call)."""
    line = _read(root + "/proc/stat").splitlines()[:1]
    if not line:
        return None
    nums = [int(x) for x in line[0].split()[1:9]]
    idle = nums[3] + nums[4]
    total = sum(nums)
    prev = _cpu_prev[0]
    if record:
        _cpu_prev[0] = (idle, total)
    if not prev or total <= prev[1]:
        return None
    return round(100.0 * (1 - (idle - prev[0]) / (total - prev[1])), 1)


def _meminfo(root=""):
    m = {}
    for ln in _read(root + "/proc/meminfo").splitlines():
        k, _, v = ln.partition(":")
        m[k] = int(v.split()[0]) if v.split() else 0
    return m


def usage(root="", record=True):
    mi = _meminfo(root)
    total, avail = mi.get("MemTotal", 0), mi.get("MemAvailable", 0)
    stotal, sfree = mi.get("SwapTotal", 0), mi.get("SwapFree", 0)
    freqs = [_num(f, 1000.0) for f in glob.glob(root + "/sys/devices/system/cpu/cpu[0-9]*/cpufreq/scaling_cur_freq")]
    freqs = [x for x in freqs if x]
    try:
        la = os.getloadavg()
    except OSError:
        la = (0.0, 0.0, 0.0)
    try:
        st = os.statvfs(root + "/")
        d_total, d_free = st.f_blocks * st.f_frsize, st.f_bavail * st.f_frsize
    except OSError:
        d_total = d_free = 0
    up = _read(root + "/proc/uptime").split()
    return {"cpu_pct": _cpu_percent(root, record), "load": [round(x, 2) for x in la],
            "mhz": round(sum(freqs) / len(freqs)) if freqs else None,
            "governor": _read(root + "/sys/devices/system/cpu/cpu0/cpufreq/scaling_governor"),
            "mem_total_mb": total // 1024, "mem_used_mb": (total - avail) // 1024,
            "swap_total_mb": stotal // 1024, "swap_used_mb": (stotal - sfree) // 1024,
            "disk_total_gb": round(d_total / 1e9, 1), "disk_used_gb": round((d_total - d_free) / 1e9, 1),
            "uptime_s": int(float(up[0])) if up else None}


def battery(root=""):
    base = root + "/sys/class/power_supply"
    bat = next((b for b in sorted(glob.glob(base + "/BAT*"))), None)
    ac = next((a for a in sorted(glob.glob(base + "/A*")) if _read(a + "/type") == "Mains"), None)
    if not bat:
        return None
    cur, volt = _num(bat + "/current_now", 1e6), _num(bat + "/voltage_now", 1e6)
    pw = _num(bat + "/power_now", 1e6)
    if pw is None and cur is not None and volt is not None:
        pw = cur * volt
    return {"pct": _num(bat + "/capacity"), "status": _read(bat + "/status"),
            "volts": round(volt, 2) if volt else None,
            "watts": round(pw, 1) if pw else None,
            "cycles": _num(bat + "/cycle_count"),
            "ac": (_read(ac + "/online") == "1") if ac else None}


# ----------------------------------------------------------------- samples
def sample(root="", conf_text=None, helper_ok=None, record=True):
    """One live reading: what the tab redraws every few seconds."""
    temps = temperatures(root)
    fl = fans(root)
    use = usage(root, record)
    hot = hottest_cpu(temps)
    if record:
        HISTORY.append((hot, fl[0]["rpm"] if fl else None, use["cpu_pct"]))
    return {"temps": temps, "cpu_c": hot, "fans": fl, "usage": use, "battery": battery(root),
            "fan_settings": fan_settings(fl, conf_text, helper_ok, root),
            "history": {"cpu_c": [h[0] for h in HISTORY], "rpm": [h[1] for h in HISTORY],
                        "cpu_pct": [h[2] for h in HISTORY]}}


_specs_cache = []


def specs(root=""):
    """Static facts, read once. No hostname, serial or network identifiers."""
    if _specs_cache and not root:
        return _specs_cache[0]
    cpu = next((ln.split(":", 1)[1].strip() for ln in _read(root + "/proc/cpuinfo").splitlines()
                if ln.startswith("model name")), "")
    threads = sum(1 for ln in _read(root + "/proc/cpuinfo").splitlines() if ln.startswith("processor"))
    cores = {ln.split(":", 1)[1].strip() for ln in _read(root + "/proc/cpuinfo").splitlines()
             if ln.startswith("core id")}
    disks = []
    for d in sorted(glob.glob(root + "/sys/block/*")):
        name = os.path.basename(d)
        if re.match(r"(loop|ram|zram|dm-|sr|md)", name):
            continue
        size = (_num(d + "/size") or 0) * 512 / 1e9
        disks.append({"name": name, "model": _read(d + "/device/model"), "gb": round(size),
                      "ssd": _read(d + "/queue/rotational") == "0"})
    gpu = ""
    if not root:
        try:
            r = subprocess.run(["lspci"], capture_output=True, text=True, timeout=5)
            gpu = next((re.sub(r"^\S+\s+[^:]+:\s*", "", ln) for ln in r.stdout.splitlines()
                        if re.search(r"VGA|3D|Display", ln)), "")
            gpu = re.sub(r"\s*\(rev [0-9a-f]+\)", "", gpu)
        except (OSError, subprocess.SubprocessError):
            pass
    os_name = next((ln.split("=", 1)[1].strip('"') for ln in _read(root + "/etc/os-release").splitlines()
                    if ln.startswith("PRETTY_NAME=")), "")
    out = {"model": _read(root + "/sys/class/dmi/id/product_name"), "cpu": cpu,
           "cores": len(cores) or None, "threads": threads or None,
           "ram_gb": round(_meminfo(root).get("MemTotal", 0) / 1048576, 1),
           "gpu": gpu, "disks": disks, "os": os_name, "kernel": os.uname().release}
    if not root:
        _specs_cache[:] = [out]
    return out


def snapshot():
    """For collect.py: specs plus a first reading so the tab is never empty."""
    return {"specs": specs(), "sample": sample(record=False)}


if __name__ == "__main__":
    import json
    json.dump(snapshot(), __import__("sys").stdout, indent=2)
    print()
