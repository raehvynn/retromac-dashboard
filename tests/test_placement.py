import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import placement  # noqa: E402


class Placement(unittest.TestCase):
    def test_small_external_screen_gets_the_tall_panel(self):
        self.assertEqual(placement.default_rect("HDMI-1", 768, (1280, 0, 1366, 768)), (2162, 24, 460, 720))

    def test_small_laptop_panel_keeps_the_short_layout(self):
        for name in ("LVDS-1", "eDP-1"):
            self.assertEqual(placement.default_rect(name, 800, (0, 28, 1280, 772)), (856, 306, 400, 470))

    def test_big_screen_unchanged(self):
        self.assertEqual(placement.default_rect("HDMI-1", 1080, (1280, 0, 1920, 1080)), (2716, 24, 460, 980))

    def test_clamp_keeps_the_window_on_screen(self):
        area = (1280, 0, 1366, 768)
        self.assertEqual(placement.clamp((2600, 700, 460, 720), area), (2186, 48, 460, 720))
        self.assertEqual(placement.clamp((900, -50, 460, 980), area), (1280, 0, 460, 768))

    def test_round_trip_and_bad_files(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "sub", "window.json")
            self.assertEqual(placement.load(p), {"locked": False, "spot": None})
            state = {"locked": True, "spot": {"monitor": "HDMI-1", "screen_w": 1366, "screen_h": 768,
                                              "x": 10, "y": 20, "w": 460, "h": 720}}
            placement.save(state, p)
            self.assertEqual(placement.load(p), state)
            for bad in ("nope", "[]", '{"spot": {"x": 1}}'):
                with open(p, "w") as f:
                    f.write(bad)
                self.assertEqual(placement.load(p), {"locked": False, "spot": None})


if __name__ == "__main__":
    unittest.main()
