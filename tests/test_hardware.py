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


if __name__ == "__main__":
    unittest.main()
