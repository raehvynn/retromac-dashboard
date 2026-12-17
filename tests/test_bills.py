import datetime as dt
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import collect  # noqa: E402

D = dt.date


class StartColumn(unittest.TestCase):
    def dates(self, start):
        b = {"freq": "monthly", "day": "16", "month": "", "start": start}
        return collect.bill_dates(b, D(2026, 11, 1), D(2027, 2, 28))

    def test_blank_start_changes_nothing(self):
        self.assertEqual(self.dates(""), [D(2026, 11, 16), D(2026, 12, 16), D(2027, 1, 16), D(2027, 2, 16)])

    def test_no_dates_before_start(self):
        self.assertEqual(self.dates("2027-01-01"), [D(2027, 1, 16), D(2027, 2, 16)])

    def test_start_after_range(self):
        self.assertEqual(self.dates("2028-01-01"), [])


if __name__ == "__main__":
    unittest.main()
