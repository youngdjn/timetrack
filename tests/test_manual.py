import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path

from timetrack.manual import overlaps, parse_block
from timetrack.storage import TimeLog

D = date(2026, 11, 30)


def ts(h, m, day=30):
    return datetime(2026, 11, day, h, m).timestamp()


class ParseTests(unittest.TestCase):
    def test_start_end(self):
        self.assertEqual(parse_block("09:00", "10:30", "today", D), (ts(9, 0), ts(10, 30)))

    def test_duration_forms(self):
        self.assertEqual(parse_block("14:00", "45m", "today", D)[1], ts(14, 45))
        self.assertEqual(parse_block("14:00", "1h30m", "today", D)[1], ts(15, 30))
        self.assertEqual(parse_block("14:00", "1.5h", "today", D)[1], ts(15, 30))

    def test_dates(self):
        self.assertEqual(parse_block("9", "10", "yesterday", D), (ts(9, 0, 29), ts(10, 0, 29)))
        self.assertEqual(parse_block("0930", "10:00", "2026-11-02", D)[0], ts(9, 30, 2))

    def test_end_before_start_is_after_midnight(self):
        s, e = parse_block("23:00", "01:00", "2026-11-29", D)
        self.assertEqual(e - s, 7200)

    def test_errors(self):
        for args in [("25:00", "26:00"), ("09:00", "nope"), ("9:00", "9:00:00"),
                     ("09:00", "10:00", "tomorrowish"), ("09:00", "25h")]:
            with self.assertRaises(ValueError, msg=args):
                parse_block(*args, today=D)


class OverlapTests(unittest.TestCase):
    def test_overlap(self):
        log = TimeLog(Path(tempfile.mkdtemp()) / "log.csv")
        log.append(ts(9, 0), ts(10, 0), "alpha")
        self.assertEqual(overlaps(log, ts(10, 0), ts(11, 0)), [])
        self.assertEqual([p for *_, p in overlaps(log, ts(9, 30), ts(11, 0))], ["alpha"])


if __name__ == "__main__":
    unittest.main()
