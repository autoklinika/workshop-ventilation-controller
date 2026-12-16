import runpy
import unittest
from datetime import datetime, timedelta
from pathlib import Path

backup = runpy.run_path(str(Path(__file__).resolve().parents[1] / "deploy" / "cm5" / "direct.py"))


class CalendarTests(unittest.TestCase):
    def action(self, when, closed=()):
        now = datetime.fromisoformat(when).replace(tzinfo=backup["WVC_TZ"])
        days = [now.date() + timedelta(days=n) for n in range(7)]

        def load(year):
            return dict(revision=1, config=dict(enabled=True, schedule_enabled=True),
                        days=[dict(date=d.isoformat(), enabled=d.weekday() < 6 and d.isoformat() not in closed,
                                   start_local="08:00", end_local="18:30") for d in days if d.year == year])

        return backup["plan"](now, load)

    def test_schedule(self):
        self.assertFalse(self.action("2026-12-16T11:59")["due"])
        self.assertTrue(self.action("2026-12-16T12:00")["due"])
        self.assertTrue(self.action("2026-12-16T15:00")["due"])
        self.assertFalse(self.action("2026-12-16T18:29")["due"])
        self.assertFalse(self.action("2026-12-20T12:00")["due"])

    def test_weekly(self):
        self.assertFalse(self.action("2026-12-18T12:00")["weekly"])
        self.assertTrue(self.action("2026-12-19T12:00")["weekly"])
        self.assertTrue(self.action("2026-12-18T12:00", ["2026-12-19"])["weekly"])
        self.assertFalse(self.action("2026-12-31T12:00")["weekly"])
        self.assertTrue(self.action("2026-12-31T12:00", ["2027-01-01", "2027-01-02"])["weekly"])

    def test_retention(self):
        self.assertEqual(backup["KEEP"], {"daily": 30, "weekly": 12})


if __name__ == "__main__":
    unittest.main()
