"""python3 -m unittest discover tests   (run from the repo root)"""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import collect  # noqa: E402

EXAMPLE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "examples", "panes", "example.pane.json")


class PaneTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, name, data, mode=0o600):
        path = os.path.join(self.dir, name)
        with open(path, "w", encoding="utf-8") as f:
            f.write(data if isinstance(data, str) else json.dumps(data))
        os.chmod(path, mode)
        return path

    def test_off_when_unset_or_missing(self):
        self.assertEqual(collect.extra_panes(""), [])
        self.assertEqual(collect.extra_panes(os.path.join(self.dir, "nope")), [])

    def test_example_reads(self):
        with open(EXAMPLE, encoding="utf-8") as f:
            self.write("example.pane.json", f.read())
        [p] = collect.extra_panes(self.dir)
        self.assertEqual(p["title"], "orders")
        self.assertEqual(p["badge"], "2 new")
        self.assertEqual(len(p["rows"]), 4)
        self.assertEqual(p["rows"][0], {"label": "New today", "value": "2", "tag": "", "level": "warn"})

    def test_truncates_and_cleans(self):
        rows = [{"label": "L" * 99, "value": "V" * 99, "tag": "T" * 99, "level": "evil"}] * 20
        self.write("a.pane.json", {"schema": 1, "title": "x\x1b[31m", "rows": rows, "generated": -5,
                                   "stale_after": "soon"})
        [p] = collect.extra_panes(self.dir)
        self.assertEqual(len(p["rows"]), 12)
        r = p["rows"][0]
        self.assertEqual((len(r["label"]), len(r["value"]), len(r["tag"])), (40, 16, 16))
        self.assertEqual(r["level"], "")
        self.assertNotIn("\x1b", p["title"])
        self.assertEqual((p["generated"], p["stale_after"]), (0, 0))

    def test_rejects_bad_files(self):
        self.write("1.pane.json", {"schema": 2, "rows": []})
        self.write("2.pane.json", "not json")
        self.write("3.pane.json", {"schema": 1, "rows": []}, mode=0o666)  # world-writable
        self.write("4.pane.json", {"schema": 1, "rows": [], "pad": "x" * (40 * 1024)})  # too big
        self.write("5.pane.json", [1, 2])
        self.assertEqual(collect.extra_panes(self.dir), [])

    def test_symlink_ignored(self):
        target = self.write("real.json", {"schema": 1, "rows": []})
        os.symlink(target, os.path.join(self.dir, "link.pane.json"))
        self.assertEqual(collect.extra_panes(self.dir), [])

    def test_max_four_files_sorted(self):
        for n in "edcba":
            self.write(n + ".pane.json", {"schema": 1, "title": n, "rows": []})
        self.assertEqual([p["title"] for p in collect.extra_panes(self.dir)], list("abcd"))

    def test_bad_rows_skipped(self):
        self.write("a.pane.json", {"schema": 1, "rows": ["x", None, {"label": "ok", "value": 3}]})
        [p] = collect.extra_panes(self.dir)
        self.assertEqual(p["rows"], [{"label": "ok", "value": "3", "tag": "", "level": ""}])


if __name__ == "__main__":
    unittest.main()
