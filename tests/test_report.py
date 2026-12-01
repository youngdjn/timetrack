import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path

from timetrack.report import daily_totals, format_breakdown
from timetrack.storage import TimeLog


def ts(d, h, m=0):
    return datetime(2026, 11, d, h, m).timestamp()


class ReportTests(unittest.TestCase):
    def test_breakdown_hours_and_percent(self):
        text = format_breakdown({"alpha": 3 * 3600, "beta": 3600 * 0.96}, "Today")
        lines = text.splitlines()
        self.assertIn("alpha", lines[2])
        self.assertIn("3.0", lines[2])
        self.assertIn("76%", lines[2])
        self.assertIn("1.0", lines[3])
        self.assertIn("24%", lines[3])
        self.assertIn("4.0  100%", lines[-1])

    def test_breakdown_empty(self):
        self.assertIn("no time recorded", format_breakdown({}, "Today"))

    def test_daily_totals_split_across_midnight(self):
        log = TimeLog(Path(tempfile.mkdtemp()) / "log.csv")
        log.append(ts(23, 22), ts(24, 2), "late")
        log.append(ts(24, 9), ts(24, 10), "alpha")
        days = daily_totals(log, date(2026, 11, 23), 3)
        self.assertEqual(days[0][1], {"late": 7200})
        self.assertEqual(days[1][1], {"late": 7200, "alpha": 3600})
        self.assertEqual(days[2][1], {})


if __name__ == "__main__":
    unittest.main()
