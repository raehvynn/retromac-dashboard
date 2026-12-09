import csv
import datetime as dt
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import meds  # noqa: E402
import reasons  # noqa: E402
import taskedit  # noqa: E402

D = dt.date


def write_csv(path, header, rows):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)


MED_HEAD = "name,dose,prescriber,pharmacy,last_fill,days_supply,early_days,portal,notes".split(",")


class DateMath(unittest.TestCase):
    def test_next_fill(self):
        self.assertEqual(meds.next_fill(D(2026, 11, 20), 28, 2), (D(2026, 12, 18), D(2026, 12, 16)))

    def test_year_rollover_and_no_early(self):
        self.assertEqual(meds.next_fill(D(2026, 12, 20), 30, 0), (D(2027, 1, 19), D(2027, 1, 19)))

    def med(self, early=2):
        return {"name": "Med", "dose": "", "prescriber": "", "pharmacy": "", "portal": "",
                "last_fill": D(2026, 11, 20), "days_supply": 28, "early_days": early}

    def test_states(self):
        m = self.med()
        self.assertEqual(meds.status(m, None, D(2026, 12, 1))["state"], "ok")
        self.assertEqual(meds.status(m, None, D(2026, 12, 10))["state"], "soon")
        self.assertEqual(meds.status(m, None, D(2026, 12, 16))["state"], "open")
        self.assertEqual(meds.status(m, None, D(2026, 12, 19))["state"], "overdue")

    def test_trip_before_window_moves_target(self):
        trip = {"destination": "X", "leave": D(2026, 12, 14), "return": D(2027, 1, 2)}
        st = meds.status(self.med(), trip, D(2026, 12, 9))
        self.assertEqual(st["target"], "2026-12-13")
        self.assertTrue(st["needs_ok"])
        self.assertEqual(st["why"], "trip")
        self.assertTrue(st["can_request"])

    def test_trip_after_window_opens_is_not_a_conflict(self):
        trip = {"destination": "X", "leave": D(2026, 12, 17), "return": D(2027, 1, 2)}
        st = meds.status(self.med(), trip, D(2026, 12, 9))
        self.assertEqual(st["target"], "2026-12-16")
        self.assertFalse(st["needs_ok"])

    def test_no_trip_no_holiday_means_no_request(self):
        st = meds.status(self.med(), None, D(2026, 12, 9))
        self.assertFalse(st["can_request"])

    def test_holiday_near_window(self):
        self.assertEqual(meds.holiday_near(D(2026, 12, 23), D(2026, 12, 26))[0], "Christmas Eve")
        self.assertIsNone(meds.holiday_near(D(2026, 12, 16), D(2026, 12, 18)))
        self.assertEqual(meds.holidays(2026)["Thanksgiving"], D(2026, 11, 26))


class Files(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.f = os.path.join(self.tmp, "meds.csv")

    def test_missing_file_is_empty(self):
        self.assertEqual(meds.load_meds(os.path.join(self.tmp, "nope.csv")), [])
        self.assertEqual(meds.meds_block(meds_path=os.path.join(self.tmp, "nope.csv"))["meds"], [])

    def test_example_and_bad_rows_skipped(self):
        write_csv(self.f, MED_HEAD, [
            ["EXAMPLE Med", "", "", "", "2026-12-01", "28", "2", "", ""],
            ["Bad date", "", "", "", "nope", "28", "0", "", ""],
            ["No supply", "", "", "", "2026-12-01", "", "0", "", ""],
            ["Real", "5 mg", "Dr X", "Pharm", "2026-12-01", "30", "", "", ""]])
        got = meds.load_meds(self.f)
        self.assertEqual([m["name"] for m in got], ["Real"])
        self.assertEqual(got[0]["early_days"], 0)

    def test_mark_filled_rewrites_only_that_row(self):
        write_csv(self.f, MED_HEAD, [["A", "", "", "", "2026-11-01", "28", "2", "", "keep me"],
                                     ["B", "", "", "", "2026-11-02", "28", "2", "", ""]])
        self.assertEqual(meds.mark_filled("A", D(2026, 12, 9), self.f), "2026-12-09")
        rows = list(csv.DictReader(open(self.f)))
        self.assertEqual((rows[0]["last_fill"], rows[0]["notes"], rows[1]["last_fill"]),
                         ("2026-12-09", "keep me", "2026-11-02"))
        with self.assertRaises(ValueError):
            meds.mark_filled("Nope", D(2026, 12, 9), self.f)

    def test_is_private(self):
        write_csv(self.f, MED_HEAD, [["Zorbex", "", "Dr Qux", "", "2026-12-01", "28", "2", "", ""]])
        self.assertTrue(meds.is_private("remind me about my zorbex", self.f))
        self.assertTrue(meds.is_private("message dr qux", self.f))
        self.assertTrue(meds.is_private("early refill please", self.f))
        self.assertFalse(meds.is_private("fix the css", self.f))

    def test_calendar_items(self):
        write_csv(self.f, MED_HEAD, [["Real", "", "", "", "2026-11-20", "28", "2", "", ""]])
        items = meds.calendar_items(D(2026, 10, 1), D(2027, 2, 28), D(2026, 12, 9), self.f)
        dates = {(i["date"], i["title"]) for i in items}
        self.assertIn(("2026-12-16", "Real fill window opens"), dates)
        self.assertIn(("2026-12-18", "Real refill due"), dates)
        self.assertIn(("2026-11-20", "Real filled"), dates)


class Reasons(unittest.TestCase):
    def setUp(self):
        self.hist = os.path.join(tempfile.mkdtemp(), "h.json")
        self.med = {"name": "Med", "dose": "5 mg", "prescriber": "Dr. Example", "pharmacy": "Example Pharmacy",
                    "portal": "", "last_fill": D(2026, 11, 20), "days_supply": 28, "early_days": 2}

    def st(self, trip=True):
        t = {"destination": "Place", "leave": D(2026, 12, 20), "return": D(2027, 1, 2)} if trip else None
        return meds.status(self.med, t, D(2026, 12, 9))

    def test_no_facts_no_message(self):
        self.assertIsNone(reasons.make_message(self.med, self.st(False), self.hist))

    def test_travel_message_uses_real_facts(self):
        m = reasons.make_message(self.med, self.st(), self.hist, today=D(2026, 12, 9))
        self.assertEqual(m["reason"], "travel")
        for word in ("Place", "Dec 20", "Jan 2", "Example Pharmacy", "Med 5 mg"):
            self.assertIn(word, m["body"])

    def test_wording_rotates(self):
        seen = [reasons.make_message(self.med, self.st(), self.hist, today=D(2026, 12, 9))["body"] for _ in range(6)]
        for a, b in zip(seen, seen[1:]):
            self.assertNotEqual(a, b)

    def test_pick_never_repeats_last(self):
        last = None
        for _ in range(20):
            c = reasons.pick(["a", "b", "c"], "g", self.hist)
            self.assertNotEqual(c, last)
            last = c


class AddTask(unittest.TestCase):
    def setUp(self):
        self.f = os.path.join(tempfile.mkdtemp(), "tasks.md")
        with open(self.f, "w") as fh:
            fh.write("# Tasks\n\n## One\n\n### Now\n- [ ] a\n\n### Next\n- [ ] b\n\n## Back Burner\n- [ ] c\n")

    def text(self):
        return open(self.f).read()

    def test_new_project_goes_above_back_burner(self):
        taskedit.add("Health", "Now", "do it", "note", self.f)
        t = self.text()
        self.assertLess(t.index("## Health"), t.index("## Back Burner"))
        self.assertIn("- [ ] do it | note", t)

    def test_existing_section_appends_after_last_item(self):
        taskedit.add("One", "Now", "x", path=self.f)
        lines = self.text().splitlines()
        self.assertEqual(lines[lines.index("- [ ] a") + 1], "- [ ] x")

    def test_missing_section_added(self):
        taskedit.add("One", "Waiting", "w", path=self.f)
        t = self.text()
        self.assertIn("### Waiting\n- [ ] w", t)
        self.assertLess(t.index("### Waiting"), t.index("## Back Burner"))

    def test_duplicate_refused(self):
        taskedit.add("One", "Now", "x", path=self.f)
        with self.assertRaises(ValueError):
            taskedit.add("One", "Now", "x", path=self.f)

    def test_empty_file_and_no_trailing_newline(self):
        open(self.f, "w").write("## Z\n- [ ] q")
        taskedit.add("Z", "Now", "r", path=self.f)
        self.assertIn("- [ ] q", self.text())
        self.assertIn("- [ ] r", self.text())


if __name__ == "__main__":
    unittest.main()
