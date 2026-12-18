import importlib.machinery
import importlib.util
import os
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
import hardware  # noqa: E402


def load_helper():
    path = os.path.join(HERE, "fanctl", "retromac-fan")
    loader = importlib.machinery.SourceFileLoader("retromac_fan", path)
    spec = importlib.util.spec_from_loader("retromac_fan", loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


def load_pc_helper():
    path = os.path.join(HERE, "fanctl", "retromac-hw")
    loader = importlib.machinery.SourceFileLoader("retromac_hw", path)
    spec = importlib.util.spec_from_loader("retromac_hw", loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


def put(root, rel, text):
    p = os.path.join(root, rel.lstrip("/"))
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w") as f:
        f.write(text)


CONF = """[general]
# comment
#min_fan1_speed = 2000	# put the lowest value
#max_fan1_speed = 6200
low_temp = 55			# below this: minimum speed
high_temp = 58			# above this: ramp up
max_temp = 78			# above this: full speed
polling_interval = 1	# seconds
"""


class FakeMachine(unittest.TestCase):
    def setUp(self):
        self.r = tempfile.mkdtemp()
        smc = "/sys/devices/platform/applesmc.768/"
        for n, (key, mc) in enumerate([("TC0P", 70000), ("TW0P", -127000), ("TC0J", 1000), ("TB0T", 31000),
                                       ("ZZZZ", 40000)], 1):
            put(self.r, smc + "temp%d_input" % n, str(mc))
            put(self.r, smc + "temp%d_label" % n, key)
        put(self.r, smc + "fan1_input", "4100")
        put(self.r, smc + "fan1_label", "Exhaust  ")
        put(self.r, smc + "fan1_min", "2000")
        put(self.r, smc + "fan1_max", "6200")
        put(self.r, smc + "fan1_output", "4100")
        put(self.r, smc + "fan1_manual", "1")
        put(self.r, "/sys/class/hwmon/hwmon3/name", "coretemp")
        put(self.r, "/sys/class/hwmon/hwmon3/temp2_input", "82000")
        put(self.r, "/sys/class/hwmon/hwmon3/temp2_label", "Core 0")
        put(self.r, "/proc/meminfo", "MemTotal: 16000000 kB\nMemAvailable: 4000000 kB\nSwapTotal: 4000000 kB\nSwapFree: 3000000 kB\n")
        put(self.r, "/proc/stat", "cpu  100 0 100 800 0 0 0 0 0 0\n")
        put(self.r, "/proc/uptime", "3600.5 100.0\n")
        put(self.r, "/proc/cpuinfo", "processor : 0\nmodel name : Test CPU\ncore id : 0\nprocessor : 1\ncore id : 0\nprocessor : 2\ncore id : 1\n")
        put(self.r, "/sys/class/power_supply/BAT0/capacity", "74")
        put(self.r, "/sys/class/power_supply/BAT0/status", "Discharging")
        put(self.r, "/sys/class/power_supply/BAT0/voltage_now", "12000000")
        put(self.r, "/sys/class/power_supply/BAT0/current_now", "1500000")
        put(self.r, "/sys/class/power_supply/ADP1/type", "Mains")
        put(self.r, "/sys/class/power_supply/ADP1/online", "0")
        put(self.r, "/sys/class/dmi/id/product_name", "TestBook1,1")
        put(self.r, "/etc/mbpfan.conf", CONF)
        hardware._cpu_prev[0] = None
        hardware.HISTORY.clear()

    def test_temperatures_drop_junk_and_group(self):
        t = hardware.temperatures(self.r)
        keys = [x["key"] for x in t]
        self.assertNotIn("TW0P", keys)      # -127: sensor not fitted
        self.assertNotIn("TC0J", keys)      # ~1 C: not real
        self.assertIn("coretemp2", keys)
        self.assertEqual(t[0]["group"], "cpu")
        self.assertEqual(hardware.hottest_cpu(t), 82.0)
        self.assertEqual([x for x in t if x["key"] == "ZZZZ"][0]["group"], "other")

    def test_fans(self):
        f = hardware.fans(self.r)[0]
        self.assertEqual((f["label"], f["rpm"], f["min"], f["max"], f["manual"]), ("Exhaust", 4100, 2000, 6200, True))

    def test_usage_and_battery(self):
        u = hardware.usage(self.r)
        self.assertEqual((u["mem_total_mb"], u["mem_used_mb"], u["swap_used_mb"]), (15625, 11718, 976))
        self.assertEqual(u["uptime_s"], 3600)
        self.assertIsNone(u["cpu_pct"])      # first call has nothing to compare to
        put(self.r, "/proc/stat", "cpu  200 0 200 900 0 0 0 0 0 0\n")   # +200 busy, +100 idle
        self.assertEqual(hardware.usage(self.r)["cpu_pct"], 66.7)
        b = hardware.battery(self.r)
        self.assertEqual((b["pct"], b["status"], b["ac"], b["watts"]), (74.0, "Discharging", False, 18.0))

    def test_specs_have_no_identifiers(self):
        s = hardware.specs(self.r)
        self.assertEqual((s["model"], s["cpu"], s["cores"], s["threads"]), ("TestBook1,1", "Test CPU", 2, 3))
        self.assertFalse({"hostname", "serial", "mac"} & set(s))

    def test_sample_history_and_missing_machine(self):
        for _ in range(3):
            hardware.sample(self.r)
        self.assertEqual(len(hardware.HISTORY), 3)
        hardware.sample(self.r, record=False)
        self.assertEqual(len(hardware.HISTORY), 3)
        empty = tempfile.mkdtemp()          # no sensors at all: still returns, never raises
        s = hardware.sample(empty)
        self.assertEqual((s["temps"], s["fans"], s["battery"]), ([], [], None))

    def test_active_preset_detection(self):
        self.assertEqual(hardware.fan_settings(hardware.fans(self.r), root=self.r)["preset"], "balanced")
        custom = CONF.replace("max_temp = 78", "max_temp = 75")
        self.assertEqual(hardware.fan_settings([], custom, True)["preset"], "custom")
        text = "low_temp = 60\nhigh_temp = 66\nmax_temp = 80\nmin_fan1_speed = 3000\n"
        st = hardware.fan_settings([], text, True)
        self.assertEqual((st["preset"], st["floor"]), ("quiet", 3000))


class Helper(unittest.TestCase):
    def setUp(self):
        self.h = load_helper()
        self.h.fan_limits = lambda: (2000, 6200)

    def test_tables_match_dashboard(self):
        self.assertEqual(self.h.PRESETS, hardware.PRESETS)
        self.assertEqual(self.h.STEP, hardware.FLOOR_STEP)

    def test_every_preset_passes_the_safety_check(self):
        for name, p in self.h.PRESETS.items():
            self.h.check(self.h.set_keys(CONF, p))
            self.assertLessEqual(p["max_temp"], 80, name)

    def test_set_keys_keeps_comments_and_other_lines(self):
        out = self.h.set_keys(CONF, self.h.PRESETS["quiet"])
        self.assertIn("low_temp = 60\t\t\t# below this: minimum speed", out)
        self.assertIn("max_temp = 80\t\t\t# above this: full speed", out)
        self.assertIn("polling_interval = 1\t# seconds", out)
        self.assertIn("#min_fan1_speed = 2000", out)      # commented lines untouched

    def test_floor_is_added_after_thresholds_and_removed(self):
        out = self.h.set_keys(CONF, {"min_fan1_speed": 3200})
        self.assertEqual(self.h.values(out)["min_fan1_speed"], 3200)
        self.h.check(out)
        back = self.h.set_keys(out, {}, remove=("min_fan1_speed",))
        self.assertNotIn("min_fan1_speed", self.h.values(back))
        self.assertIn("#min_fan1_speed = 2000", back)

    def test_refuses_unsafe_values(self):
        for bad in (CONF.replace("max_temp = 78", "max_temp = 85"),          # above the 80 C ceiling
                    CONF.replace("high_temp = 58", "high_temp = 40"),         # low >= high
                    CONF.replace("low_temp = 55", "low_temp = 20"),          # below 30
                    self.h.set_keys(CONF, {"min_fan1_speed": 7000}),         # above the fan's max
                    self.h.set_keys(CONF, {"max_fan1_speed": 4000})):        # would cap the fan
            with self.assertRaises(ValueError):
                self.h.check(bad)

    def test_main_needs_root_and_rejects_bad_words(self):
        with mock.patch.object(self.h.os, "geteuid", return_value=1000):
            with self.assertRaises(PermissionError):
                self.h.main(["preset", "quiet"])
        with mock.patch.object(self.h.os, "geteuid", return_value=0), \
                mock.patch.object(self.h, "open", mock.mock_open(read_data=CONF), create=True):
            for argv in (["preset", "turbo"], ["preset"], ["floor", "abc"], ["floor", "30000"],
                         ["floor", "3000", "x"], ["reboot"], []):
                with self.assertRaises(ValueError, msg=str(argv)):
                    self.h.main(argv)
            self.assertIn("low_temp=55", self.h.main(["status"]))

    def test_floor_is_clamped_and_stepped(self):
        written = {}
        with mock.patch.object(self.h.os, "geteuid", return_value=0), \
                mock.patch.object(self.h, "open", mock.mock_open(read_data=CONF), create=True), \
                mock.patch.object(self.h, "write_and_restart", side_effect=lambda t: written.setdefault("t", t) and "ok"):
            for arg, want in (("3000", 3000), ("3100", 3200), ("9999", 6200), ("1000", None), ("2000", None)):
                written.clear()
                self.h.main(["floor", arg])
                got = self.h.values(written["t"]).get("min_fan1_speed")
                self.assertEqual(got, want, arg)


def fake_pc(r):
    """A desktop like the reference PC: Ryzen (k10temp), RX 5700 (amdgpu), two DIMMs (jc42),
    an NZXT Smart Device v2 with fans on channels 2 and 3, and the motherboard chip (nct6798)."""
    hw = "/sys/class/hwmon/"
    put(r, hw + "hwmon0/name", "amdgpu")
    for n, (lbl, mc) in enumerate([("edge", 60000), ("junction", 72000), ("mem", 58000)], 1):
        put(r, hw + "hwmon0/temp%d_input" % n, str(mc))
        put(r, hw + "hwmon0/temp%d_label" % n, lbl)
    for f, v in (("fan1_input", 1900), ("fan1_min", 0), ("fan1_max", 4950), ("fan1_target", 1900), ("pwm1", 102),
                 ("pwm1_enable", 2), ("power1_average", 9000000), ("power1_cap", 150000000),
                 ("power1_cap_min", 75000000), ("power1_cap_max", 150000000), ("power1_cap_default", 150000000),
                 ("in0_input", 775), ("freq1_input", 112000000)):
        put(r, hw + "hwmon0/" + f, str(v))
    put(r, hw + "hwmon0/freq1_label", "sclk")
    dev = hw + "hwmon0/device/"
    put(r, dev + "power_dpm_force_performance_level", "auto")
    put(r, dev + "gpu_busy_percent", "3")
    put(r, dev + "mem_info_vram_used", str(1024 * 1048576))
    put(r, dev + "mem_info_vram_total", str(8192 * 1048576))
    put(r, dev + "pp_power_profile_mode", "PROFILE_INDEX(NAME) CLOCK_TYPE(NAME)\n 0 BOOTUP_DEFAULT*:\n"
        "                    0(       GFXCLK)  0\n 1 3D_FULL_SCREEN :\n 2 POWER_SAVING :\n 3 VIDEO :\n 4 VR :\n"
        " 5 COMPUTE :\n 6 CUSTOM :\n")
    put(r, hw + "hwmon1/name", "k10temp")
    put(r, hw + "hwmon1/temp1_input", "44000")
    put(r, hw + "hwmon1/temp1_label", "Tctl")
    put(r, hw + "hwmon1/temp3_input", "40000")
    put(r, hw + "hwmon1/temp3_label", "Tccd1")
    for n in (2, 3):
        put(r, hw + "hwmon%d/name" % n, "jc42")
        put(r, hw + "hwmon%d/temp1_input" % n, "34000")
    put(r, hw + "hwmon6/name", "nzxtsmart2")
    for n, rpm, cur in ((1, 0, 11), (2, 886, 97), (3, 813, 116)):
        put(r, hw + "hwmon6/fan%d_input" % n, str(rpm))
        put(r, hw + "hwmon6/curr%d_input" % n, str(cur))
        put(r, hw + "hwmon6/pwm%d" % n, "128")
        put(r, hw + "hwmon6/pwm%d_enable" % n, "1" if n > 1 else "0")
    put(r, hw + "hwmon10/name", "nct6798")
    for n, (lbl, mc) in enumerate([("SYSTIN", 31000), ("CPUTIN", 40000), ("AUXTIN0", 27000)], 1):
        put(r, hw + "hwmon10/temp%d_input" % n, str(mc))
        put(r, hw + "hwmon10/temp%d_label" % n, lbl)
    put(r, hw + "hwmon10/fan1_input", "0")
    put(r, hw + "hwmon10/fan2_input", "950")
    for i, (t, pwm) in enumerate([(20, 51), (65, 178), (70, 255), (100, 255), (125, 255)], 1):
        put(r, hw + "hwmon10/pwm2_auto_point%d_temp" % i, str(t * 1000))
        put(r, hw + "hwmon10/pwm2_auto_point%d_pwm" % i, str(pwm))
    put(r, hw + "hwmon10/pwm2", "84")
    put(r, hw + "hwmon10/pwm2_enable", "5")
    cpu = "/sys/devices/system/cpu/"
    put(r, cpu + "cpu0/cpufreq/scaling_available_governors", "ondemand userspace performance")
    put(r, cpu + "cpu0/cpufreq/scaling_governor", "performance")
    put(r, cpu + "cpu0/cpufreq/scaling_driver", "acpi-cpufreq")
    put(r, cpu + "cpufreq/policy0/scaling_governor", "performance")
    put(r, cpu + "cpufreq/policy1/scaling_governor", "performance")
    put(r, cpu + "cpufreq/boost", "1")
    put(r, "/sys/module/amdgpu/parameters/ppfeaturemask", "0xfff7bfff")
    put(r, "/proc/meminfo", "MemTotal: 16000000 kB\nMemAvailable: 8000000 kB\n")
    put(r, "/sys/class/dmi/id/product_name", "System Product Name")
    put(r, "/sys/class/dmi/id/board_name", "TEST BOARD X570")


class Desktop(unittest.TestCase):
    def setUp(self):
        self.r = tempfile.mkdtemp()
        fake_pc(self.r)
        hardware._cpu_prev[0] = None
        hardware.HISTORY.clear()

    def test_temperatures(self):
        t = {x["label"]: x for x in hardware.temperatures(self.r)}
        self.assertEqual(t["CPU"]["c"], 44.0)
        self.assertEqual((t["GPU hotspot"]["c"], t["GPU hotspot"]["group"]), (72.0, "gpu"))
        self.assertEqual({"DIMM 1", "DIMM 2"} & set(t), {"DIMM 1", "DIMM 2"})
        self.assertEqual(t["motherboard"]["group"], "board")
        self.assertNotIn("AUXTIN0", t)          # unwired nct inputs stay hidden
        self.assertEqual(hardware.hottest_cpu(hardware.temperatures(self.r)), 44.0)

    def test_fans_skip_empty_channels(self):
        f = {x["key"]: x for x in hardware.fans(self.r)}
        self.assertEqual(set(f), {"board2", "case2", "case3", "gpu"})
        self.assertEqual((f["case2"]["pct"], f["case2"]["mode"]), (50, "set"))
        self.assertEqual((f["gpu"]["rpm"], f["gpu"]["max"], f["gpu"]["mode"]), (1900, 4950, "card curve"))
        self.assertEqual((f["board2"]["label"], f["board2"]["group"], f["board2"]["mode"]), ("CPU fan", "cpu", "chip curve"))
        self.assertEqual(hardware.cpu_fan_curve(self.r), [[20, 20], [65, 70], [70, 100], [100, 100], [125, 100]])

    def test_controls(self):
        s = hardware.sample(self.r)
        self.assertIsNone(s["fan_settings"])
        c = s["controls"]
        self.assertEqual((c["kind"], c["helper"], c["service"]), ("pc", False, False))
        self.assertEqual((c["case"]["preset"], c["gpu_fan"]["preset"]), ("off", "auto"))
        self.assertEqual(c["case"]["source_c"], 60.0)        # hotter of CPU 44 and GPU edge 60
        g = c["gpu"]
        self.assertEqual((g["power_w"], g["cap_w"], g["cap_min_w"], g["profile"], g["clocks"]), (9, 150, 75, "default", "auto"))
        self.assertEqual((g["vram_used_mb"], g["sclk_mhz"], g["overdrive"]), (1024, 112, False))
        self.assertEqual(c["cpu"], {"governor": "performance", "governors": ["ondemand", "performance"],
                                    "boost": True, "driver": "acpi-cpufreq"})
        self.assertTrue(c["board_sensors"])
        put(self.r, hardware.PC_CONF, "case_preset = cool\ngpu_fan = quiet\nnonsense = 1\n")
        c = hardware.sample(self.r)["controls"]
        self.assertEqual((c["case"]["preset"], c["gpu_fan"]["preset"]), ("cool", "quiet"))
        self.assertEqual(hardware.specs(self.r)["model"], "TEST BOARD X570")

    def test_mac_is_not_pc(self):
        put(self.r, "/etc/mbpfan.conf", CONF)
        self.assertEqual(hardware.backend(self.r), "mbpfan")
        self.assertIsNone(hardware.sample(self.r)["controls"])
        self.assertEqual(hardware.backend(tempfile.mkdtemp()), None)


class PcHelper(unittest.TestCase):
    def setUp(self):
        self.h = load_pc_helper()
        self.r = tempfile.mkdtemp()
        fake_pc(self.r)

    def test_tables_match_dashboard(self):
        self.assertEqual(self.h.CASE_PRESETS, hardware.CASE_PRESETS)
        self.assertEqual(self.h.GPU_FAN_PRESETS, hardware.GPU_FAN_PRESETS)
        self.assertEqual(self.h.GPU_PROFILES, hardware.GPU_PROFILES)
        self.assertEqual(list(self.h.GPU_CLOCKS), hardware.GPU_CLOCKS)
        self.assertEqual(self.h.KEYS, hardware.PC_KEYS)
        self.assertEqual(self.h.CPU_FAN_PRESETS, hardware.CPU_FAN_PRESETS)
        self.assertEqual(self.h.CPU_FAN_HEADER, hardware.CPU_FAN_HEADER)
        self.h.check_tables()

    def test_curves_are_safe(self):
        for table, ceiling in ((self.h.CASE_PRESETS, 90), (self.h.GPU_FAN_PRESETS, 90)):
            for name, p in table.items():
                self.assertEqual(self.h.curve(p, ceiling), 100, name)
                self.assertGreaterEqual(self.h.curve(p, 0), self.h.MIN_PCT, name)
                self.assertEqual(self.h.curve(p, None), 100, name)   # unknown temperature: full speed
        p = self.h.CASE_PRESETS["balanced"]
        self.assertEqual(self.h.curve(p, 70), 70)                    # halfway 55..85: 40 + 60/2

    def test_cpu_fan_curve_checks(self):
        for bad in ([(40, 30), (55, 45), (65, 65), (72, 85), (85, 100)],     # 100 % only at 85 C
                    [(40, 30), (55, 25), (65, 65), (72, 85), (78, 100)],     # speed falls
                    [(40, 30), (40, 45), (65, 65), (72, 85), (78, 100)],     # temperature does not rise
                    [(40, 10), (55, 45), (65, 65), (72, 85), (78, 100)],     # below 20 %
                    [(40, 30), (78, 100)]):
            with self.assertRaises(ValueError, msg=str(bad)):
                self.h.check_points(bad)

    def test_cpu_fan_apply_and_bios_restore(self):
        orig = os.path.join(self.r, "cpufan-orig")
        hw = self.r + "/sys/class/hwmon/hwmon10/"
        self.assertIsNone(self.h.apply_cpu_fan({"cpu_fan": "quiet"}, self.r, orig))
        self.assertEqual(self.h.read_points(hw.rstrip("/"), 2), self.h.CPU_FAN_PRESETS["quiet"])
        self.assertEqual(open(hw + "pwm2_auto_point5_pwm").read(), "255")
        self.assertEqual(self.h.bios_curve(orig), [(20000, 51), (65000, 178), (70000, 255), (100000, 255), (125000, 255)])
        self.h.apply_cpu_fan({"cpu_fan": "cool"}, self.r, orig)           # the saved BIOS curve is not overwritten
        self.assertEqual(self.h.bios_curve(orig)[1], (65000, 178))
        self.h.write_points(hw.rstrip("/"), 2, self.h.bios_curve(orig), raw=True)
        self.assertEqual(hardware.cpu_fan_curve(self.r), [[20, 20], [65, 70], [70, 100], [100, 100], [125, 100]])
        self.assertIn("no motherboard", self.h.apply_cpu_fan({"cpu_fan": "quiet", "cpu_fan_pwm": "6"}, self.r, orig))

    def test_parse_drops_bad_lines(self):
        cfg = self.h.parse("case_preset = turbo\ngpu_fan = quiet\ngpu_power_w = 5\ncpu_governor = userspace\n"
                           "cpu_boost = off\nrm = -rf\ngpu_profile = compute # note\n")
        self.assertEqual(cfg, {"gpu_fan": "quiet", "cpu_boost": "off", "gpu_profile": "compute"})

    def test_fan_service_step(self):
        hw = self.r + "/sys/class/hwmon/"
        f = self.h.Fans(self.r)
        case, gpu = f.step({"case_preset": "balanced", "gpu_fan": "balanced"})
        self.assertEqual(case, 50)                     # 40 + 60 * (60 - 55) / 30
        self.assertEqual(gpu, 70)                      # hotspot 72: 30 + 70 * 17 / 30 = 69.7
        self.assertEqual(open(hw + "hwmon6/pwm2").read(), str(round(50 * 2.55)))
        self.assertEqual(open(hw + "hwmon0/pwm1_enable").read(), "1")
        rel = "/sys/class/hwmon/hwmon0/"
        put(self.r, rel + "temp1_input", "40000")   # cooler: steps down slowly
        put(self.r, rel + "temp2_input", "40000")
        case, gpu = f.step({"case_preset": "balanced", "gpu_fan": "balanced"})
        self.assertEqual((case, gpu), (47, 67))
        put(self.r, rel + "temp2_input", "96000")   # hotspot panic
        self.assertEqual(f.step({"case_preset": "balanced", "gpu_fan": "quiet"})[1], 100)
        os.remove(self.r + "/sys/class/hwmon/hwmon0/temp2_input")   # cannot read: card's own curve
        self.assertIsNone(f.step({"gpu_fan": "quiet"})[1])
        self.assertEqual(open(hw + "hwmon0/pwm1_enable").read(), "2")
        put(self.r, rel + "pwm1_enable", "1")       # left manual by a killed service: auto takes it back
        self.h.Fans(self.r).step({"gpu_fan": "auto"})
        self.assertEqual(open(hw + "hwmon0/pwm1_enable").read(), "2")

    def test_apply_static_clamps_and_writes(self):
        errs = self.h.apply_static({"gpu_power_w": "300", "gpu_clocks": "low", "gpu_profile": "powersave",
                                    "cpu_governor": "ondemand", "cpu_boost": "off"}, self.r)
        self.assertEqual(errs, [])
        hw = self.r + "/sys/class/hwmon/hwmon0/"
        self.assertEqual(open(hw + "power1_cap").read(), "150000000")       # clamped to the card's max
        self.assertEqual(open(hw + "device/power_dpm_force_performance_level").read(), "low")
        self.assertEqual(open(hw + "device/pp_power_profile_mode").read(), "2")
        cpu = self.r + "/sys/devices/system/cpu/cpufreq/"
        self.assertEqual(open(cpu + "policy1/scaling_governor").read(), "ondemand")
        self.assertEqual(open(cpu + "boost").read(), "0")
        self.assertTrue(self.h.apply_static({"cpu_governor": "powersave"}, self.r))   # not offered

    def test_main_needs_root_and_rejects_bad_words(self):
        with mock.patch.object(self.h.os, "geteuid", return_value=1000):
            with self.assertRaises(PermissionError):
                self.h.main(["case", "quiet"])
        with mock.patch.object(self.h.os, "geteuid", return_value=0), \
                mock.patch.object(self.h, "load", return_value={}), \
                mock.patch.object(self.h, "save") as save:
            for argv in (["case", "turbo"], ["gpu-fan", "off"], ["gpu-power", "abc"], ["gpu-power", "5000"],
                         ["gpu-clocks", "manual"], ["gpu-profile", "CUSTOM"], ["cpu-governor", "userspace"],
                         ["cpu-boost", "1"], ["cpu-fan", "silent"], ["reboot", "now"], ["case"], []):
                with self.assertRaises(ValueError, msg=str(argv)):
                    self.h.main(argv)
            save.assert_not_called()


if __name__ == "__main__":
    unittest.main()
