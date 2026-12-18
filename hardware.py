#!/usr/bin/env python3
"""Live hardware readout for the dashboard's hardware tab. Read-only, stdlib only.

Reads /sys and /proc directly (no `sensors`, no root): temperatures and fans from
the Apple SMC driver and coretemp (MacBook), or k10temp, amdgpu, jc42, nct6775 and the
NZXT Smart Device v2 (desktop PC); CPU/RAM/disk/battery/GPU usage, plus one-time specs.
Nothing identifying is read: no hostname, serial numbers or MAC addresses.

Two control back ends, both through separate root helpers (see install-fan-helper.sh):
  * "mbpfan" (MacBook): presets and a minimum speed, applied by fanctl/retromac-fan.
    This module only reads /etc/mbpfan.conf to say which preset is active.
  * "pc" (desktop): case/graphics fan curves, graphics power limit, clocks and profile,
    CPU governor and boost, applied by fanctl/retromac-hw. This module only reads
    /etc/retromac-hw.conf and /sys to show the current state.
The preset tables here must match the helpers': tests/test_hardware.py checks that.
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

# Desktop PC back end. Same numbers as fanctl/retromac-hw (a test keeps them in step).
# Below low_temp the fan runs at min_pct; it rises in a straight line to 100 % at max_temp.
CASE_PRESETS = {
    "quiet":    {"min_pct": 30, "low_temp": 60, "max_temp": 90},
    "balanced": {"min_pct": 40, "low_temp": 55, "max_temp": 85},
    "cool":     {"min_pct": 55, "low_temp": 45, "max_temp": 80},
    "max":      {"min_pct": 100, "low_temp": 30, "max_temp": 31},
}
GPU_FAN_PRESETS = {
    "quiet":    {"min_pct": 25, "low_temp": 65, "max_temp": 90},
    "balanced": {"min_pct": 30, "low_temp": 55, "max_temp": 85},
    "cool":     {"min_pct": 40, "low_temp": 45, "max_temp": 80},
    "max":      {"min_pct": 100, "low_temp": 30, "max_temp": 31},
}
FAN_PRESET_ORDER = ["quiet", "balanced", "cool", "max"]
# CPU fan: five (temp C, fan %) points written into the motherboard fan chip's own curve.
CPU_FAN_PRESETS = {
    "quiet":    [(45, 25), (60, 35), (70, 55), (76, 80), (80, 100)],
    "balanced": [(40, 30), (55, 45), (65, 65), (72, 85), (78, 100)],
    "cool":     [(35, 40), (50, 55), (60, 75), (68, 100), (72, 100)],
    "max":      [(30, 100), (40, 100), (50, 100), (60, 100), (70, 100)],
}
CPU_FAN_HEADER = 2   # pwm2 = CPU_FAN on ASUS boards; `cpu_fan_pwm = N` in /etc/retromac-hw.conf overrides it
GPU_PROFILES = {"default": "BOOTUP_DEFAULT", "3d": "3D_FULL_SCREEN", "powersave": "POWER_SAVING",
                "video": "VIDEO", "vr": "VR", "compute": "COMPUTE"}
GPU_PROFILE_ORDER = ["default", "3d", "powersave", "video", "vr", "compute"]
GPU_CLOCKS = ["auto", "low", "high"]
PC_HELPER = "/usr/local/sbin/retromac-hw"
PC_CONF = "/etc/retromac-hw.conf"
PC_KEYS = ("case_preset", "gpu_fan", "cpu_fan", "cpu_fan_pwm", "gpu_power_w", "gpu_clocks", "gpu_profile", "cpu_governor", "cpu_boost")
OD_BIT = 0x4000   # amdgpu.ppfeaturemask bit that unlocks clock/voltage tuning (pp_od_clk_voltage)

# hwmon chips on a desktop: label -> (shown name, group). Unlisted labels keep their own text.
HWMON_TEMPS = {
    "k10temp": ({"Tctl": "CPU", "Tdie": "CPU die", "Tccd1": "CPU CCD1", "Tccd2": "CPU CCD2"}, "cpu"),
    "zenpower": ({"Tdie": "CPU die", "Tctl": "CPU", "Tccd1": "CPU CCD1", "Tccd2": "CPU CCD2"}, "cpu"),
    "amdgpu": ({"edge": "GPU edge", "junction": "GPU hotspot", "mem": "GPU memory"}, "gpu"),
    "nvme": ({"Composite": "NVMe drive"}, "storage"),
}
# nct67xx has many inputs; on most boards only these two are wired to something real.
NCT_TEMPS = {"SYSTIN": "motherboard", "CPUTIN": "CPU socket"}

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
GROUP_ORDER = ["cpu", "gpu", "memory", "chipset", "board", "storage", "battery", "case"]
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


def _natural(path):
    return [int(x) if x.isdigit() else x for x in re.split(r"(\d+)", path)]


def _hwmons(root=""):
    """[(folder, driver name)] for every hwmon chip, in numeric order."""
    return [(h, _read(h + "/name")) for h in sorted(glob.glob(root + "/sys/class/hwmon/hwmon*"), key=_natural)]


def _int(path, default=0):
    v = _num(path)
    return int(v) if v is not None else default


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
    dimm = 0
    for hw, name in _hwmons(root):
        for f in sorted(glob.glob(hw + "/temp*_input"), key=_natural):
            n = re.search(r"temp(\d+)_input", f).group(1)
            c = _num(f, 1000.0)
            if c is None or not (VALID_C[0] <= c <= VALID_C[1]):
                continue
            raw = _read(f"{hw}/temp{n}_label")
            key = "%s%s" % (name, n)
            if name == "coretemp":
                label, group = raw or "coretemp " + n, "cpu"
            elif name in HWMON_TEMPS:
                names, group = HWMON_TEMPS[name]
                label = names.get(raw, raw or name + " " + n)
            elif name == "jc42":          # one chip per memory stick
                dimm += 1
                label, group, key = "DIMM %d" % dimm, "memory", "dimm%d" % dimm
            elif name.startswith("nct6"):
                if raw not in NCT_TEMPS:
                    continue
                label, group = NCT_TEMPS[raw], "board"
            elif name.startswith("asus"):
                label, group = raw or name + " " + n, "board"
            elif name.startswith("iwlwifi"):
                label, group = "Wi-Fi card", "other"
            else:
                continue
            out.append({"key": key, "label": label, "group": group, "c": round(c, 1)})
    rank = {g: i for i, g in enumerate(GROUP_ORDER)}
    out.sort(key=lambda t: (rank.get(t["group"], 99), -t["c"]))
    return out


def hottest_cpu(temps):
    cpu = [t["c"] for t in temps if t["group"] == "cpu"]
    return max(cpu) if cpu else None


def temp_of(temps, label):
    return next((t["c"] for t in temps if t["label"] == label), None)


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
                    "manual": _read(f"{smc}/fan{n}_manual") == "1", "key": "smc" + n, "group": "case",
                    "pct": None,
                    "mode": "mbpfan" if _read(f"{smc}/fan{n}_manual") == "1" else "automatic"})
    out += pc_fans(root)
    return out


def _pct(pwm_path):
    v = _num(pwm_path)
    return None if v is None else int(round(v / 2.55))


def _cpu_header(root=""):
    v = parse_pc_conf(_read(root + PC_CONF)).get("cpu_fan_pwm", "")
    return int(v) if v.isdigit() else CPU_FAN_HEADER


def pc_fans(root=""):
    """Desktop fans: motherboard headers (nct6775, read-only here: the BIOS curve runs them),
    NZXT Smart Device v2 case channels, and the graphics card fan."""
    board, case, gpu = [], [], []
    cpu_n = _cpu_header(root)
    for hw, name in _hwmons(root):
        if name == "amdgpu" and os.path.exists(hw + "/fan1_input"):
            en = _read(hw + "/pwm1_enable")
            gpu.append({"key": "gpu", "label": "GPU fan", "group": "gpu", "rpm": _int(hw + "/fan1_input"),
                        "min": _int(hw + "/fan1_min"), "max": _int(hw + "/fan1_max"),
                        "target": _int(hw + "/fan1_target"), "pct": _pct(hw + "/pwm1"),
                        "manual": en == "1",
                        "mode": {"2": "card curve", "1": "our curve", "0": "full speed"}.get(en, "")})
        elif name == "nzxtsmart2":
            for f in sorted(glob.glob(hw + "/fan[0-9]_input")):
                n = re.search(r"fan(\d)_input", f).group(1)
                rpm, cur = _int(f), _num(f"{hw}/curr{n}_input")
                if rpm == 0 and (cur is None or cur < 30):
                    continue            # nothing plugged into this channel
                en = _read(f"{hw}/pwm{n}_enable")
                case.append({"key": "case" + n, "label": "case fan " + n, "group": "case", "rpm": rpm,
                             "min": 0, "max": 0, "target": 0, "pct": _pct(f"{hw}/pwm{n}"), "manual": en == "1",
                             "mode": "set" if en == "1" else "full speed"})
        elif name.startswith("nct6") or name.startswith("asus"):
            for f in sorted(glob.glob(hw + "/fan*_input"), key=_natural):
                n = re.search(r"fan(\d+)_input", f).group(1)
                rpm = _int(f)
                if rpm <= 0:
                    continue            # empty header
                raw = _read(f"{hw}/fan{n}_label")
                is_cpu = name.startswith("nct6") and int(n) == cpu_n
                label = "CPU fan" if is_cpu else (raw if raw and not raw.startswith("fan") else "board fan " + n)
                en = _read(f"{hw}/pwm{n}_enable")
                mode = {"5": "chip curve", "1": "manual", "0": "full speed"}.get(en, "BIOS curve")
                entry = {"key": "board" + n, "label": label, "group": "cpu" if is_cpu else "board", "rpm": rpm,
                         "min": 0, "max": 0, "target": 0, "pct": _pct(f"{hw}/pwm{n}"), "manual": False, "mode": mode}
                if is_cpu:
                    board.insert(0, entry)
                else:
                    board.append(entry)
    out = board + case + gpu
    for i, f in enumerate(out, 1):
        f["n"] = i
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


# -------------------------------------------------------- desktop controls
def backend(root=""):
    """'mbpfan' on the MacBook, 'pc' where there is something the PC helper can drive, else None."""
    if os.path.exists(root + MBPFAN_CONF) or os.path.isdir(root + SMC):
        return "mbpfan"
    names = {n for _, n in _hwmons(root)}
    if names & {"amdgpu", "nzxtsmart2"} or os.path.exists(root + "/sys/devices/system/cpu/cpufreq/boost"):
        return "pc"
    return None


def parse_pc_conf(text):
    out = {}
    for ln in (text or "").splitlines():
        m = re.match(r"^\s*([a-z_]+)\s*=\s*([A-Za-z0-9_]+)", ln)
        if m and m.group(1) in PC_KEYS:
            out[m.group(1)] = m.group(2)
    return out


def pc_service_running(root=""):
    """True if the retromac-hw fan service is running (its pid file names a live process)."""
    pid = _read(root + "/run/retromac-hw.pid")
    return bool(pid.isdigit() and os.path.exists(root + "/proc/" + pid))


def _gpu(root=""):
    return next((h for h, n in _hwmons(root) if n == "amdgpu"), None)


def gpu_status(root=""):
    g = _gpu(root)
    if not g:
        return None
    dev = g + "/device"
    w = lambda f: (lambda v: None if v is None else round(v / 1e6))(_num(g + "/" + f))
    profile = None
    for ln in _read(dev + "/pp_power_profile_mode").splitlines():
        m = re.match(r"^\s*\d+\s+([A-Z0-9_]+)\s*\*", ln)
        if m:
            profile = next((k for k, v in GPU_PROFILES.items() if v == m.group(1)), m.group(1).lower())
    try:
        od = bool(int(_read(root + "/sys/module/amdgpu/parameters/ppfeaturemask") or "0", 0) & OD_BIT)
    except ValueError:
        od = False
    mhz = lambda lbl: next((round(_num(f.replace("_label", "_input")) / 1e6) for f in glob.glob(g + "/freq*_label")
                            if _read(f) == lbl and _num(f.replace("_label", "_input")) is not None), None)
    vram_used, vram_total = _num(dev + "/mem_info_vram_used"), _num(dev + "/mem_info_vram_total")
    return {"power_w": w("power1_average") if os.path.exists(g + "/power1_average") else w("power1_input"),
            "cap_w": w("power1_cap"), "cap_min_w": w("power1_cap_min"), "cap_max_w": w("power1_cap_max"),
            "cap_default_w": w("power1_cap_default"),
            "clocks": _read(dev + "/power_dpm_force_performance_level") or None,
            "profile": profile, "busy_pct": _num(dev + "/gpu_busy_percent"),
            "vram_used_mb": int(vram_used // 1048576) if vram_used is not None else None,
            "vram_total_mb": int(vram_total // 1048576) if vram_total is not None else None,
            "sclk_mhz": mhz("sclk"), "mclk_mhz": mhz("mclk"),
            "volts": (lambda v: None if v is None else round(v / 1000, 3))(_num(g + "/in0_input")),
            "overdrive": od}


def cpu_status(root=""):
    base = root + "/sys/devices/system/cpu"
    govs = [x for x in _read(base + "/cpu0/cpufreq/scaling_available_governors").split() if x != "userspace"]
    boost = _read(base + "/cpufreq/boost")
    return {"governor": _read(base + "/cpu0/cpufreq/scaling_governor") or None, "governors": govs,
            "boost": None if boost == "" else boost == "1",
            "driver": _read(base + "/cpu0/cpufreq/scaling_driver") or None}


def cpu_fan_curve(root="", header=None):
    """The 5 (temp C, fan %) points the motherboard fan chip is running for the CPU fan, or None."""
    n = header or _cpu_header(root)
    for hw, name in _hwmons(root):
        if not name.startswith("nct6"):
            continue
        pts = []
        for i in range(1, 6):
            t, p = _num(f"{hw}/pwm{n}_auto_point{i}_temp"), _num(f"{hw}/pwm{n}_auto_point{i}_pwm")
            if t is None or p is None:
                return None
            pts.append([int(t // 1000), int(round(p / 2.55))])
        return pts
    return None


def pc_controls(fan_list, temps, root="", conf_text=None, helper_ok=None):
    conf = parse_pc_conf(_read(root + PC_CONF) if conf_text is None else conf_text)
    curve = cpu_fan_curve(root, int(conf["cpu_fan_pwm"]) if conf.get("cpu_fan_pwm", "").isdigit() else None)
    has = {f["group"] for f in fan_list}
    cpu_t, gpu_edge = hottest_cpu(temps), temp_of(temps, "GPU edge")
    hot = [t for t in (cpu_t, gpu_edge) if t is not None]
    return {"kind": "pc",
            "helper": os.path.exists(root + PC_HELPER) if helper_ok is None else helper_ok,
            "service": pc_service_running(root),
            "case": {"preset": conf.get("case_preset", "off"), "fans": "case" in has,
                     "source_c": max(hot) if hot else None},
            "gpu_fan": {"preset": conf.get("gpu_fan", "auto"), "fans": "gpu" in has,
                        "hotspot_c": temp_of(temps, "GPU hotspot")},
            "cpu_fan": {"preset": conf.get("cpu_fan", "bios"), "curve": curve, "fans": curve is not None},
            "cpu_fan_presets": [{"name": n, "points": [list(x) for x in CPU_FAN_PRESETS[n]]} for n in FAN_PRESET_ORDER],
            "case_presets": [{"name": n, **CASE_PRESETS[n]} for n in FAN_PRESET_ORDER],
            "gpu_presets": [{"name": n, **GPU_FAN_PRESETS[n]} for n in FAN_PRESET_ORDER],
            "gpu_profiles": GPU_PROFILE_ORDER, "gpu_clock_levels": GPU_CLOCKS,
            "board_sensors": any(n.startswith("nct6") or (n.startswith("asus") and n != "asus") for _, n in _hwmons(root)),
            "gpu": gpu_status(root), "cpu": cpu_status(root)}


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
    kind = backend(root)
    return {"temps": temps, "cpu_c": hot, "fans": fl, "usage": use, "battery": battery(root),
            "fan_settings": fan_settings(fl, conf_text, helper_ok, root) if kind == "mbpfan" else None,
            "controls": pc_controls(fl, temps, root, None, None) if kind == "pc" else None,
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
    model = _read(root + "/sys/class/dmi/id/product_name")
    if not model or model.lower() in ("system product name", "to be filled by o.e.m.", "default string"):
        model = _read(root + "/sys/class/dmi/id/board_name")   # desktops: the motherboard says more
    out = {"model": model, "cpu": cpu,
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
