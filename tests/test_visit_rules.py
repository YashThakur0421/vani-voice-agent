import sqlite3
import sys
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import tools


def next_day_with(weekdays):
    day = date.today() + timedelta(days=1)
    while day.weekday() not in weekdays:
        day += timedelta(days=1)
    return day.isoformat()


class VisitRuleTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        patcher = mock.patch.object(tools, "DB_FILE", Path(folder.name) / "test.db")
        patcher.start()
        self.addCleanup(patcher.stop)
        tools.init_db()
        self.inquiry = tools.save_inquiry("Yash Thakur", "8017053367", "BCA")["inquiry_id"]

    def saved_visits(self):
        conn = sqlite3.connect(tools.DB_FILE)
        try:
            return conn.execute("SELECT COUNT(*) FROM visit_requests").fetchone()[0]
        finally:
            conn.close()

    def test_saturday_and_sunday_are_refused_with_a_polite_holiday_message_and_nothing_is_saved(self):
        for name, weekday in (("Saturday", 5), ("Sunday", 6)):
            with self.subTest(day=name):
                result = tools.book_visit(self.inquiry, next_day_with({weekday}), "11:00")
                self.assertFalse(result["ok"])
                self.assertIn(name, result["error"])
                self.assertIn("holiday", result["error"])
                self.assertIn("Monday to Friday", result["error"])
        self.assertEqual(self.saved_visits(), 0)

    def test_every_working_day_is_accepted(self):
        for weekday in range(5):
            with self.subTest(weekday=weekday):
                self.assertTrue(tools.book_visit(self.inquiry, next_day_with({weekday}), "11:00")["ok"])

    def test_only_times_from_10_until_before_4_are_accepted(self):
        day = next_day_with({0, 1, 2, 3, 4})
        for good in ("10:00", "10:30", "12:00", "15:30", "15:59"):
            with self.subTest(good=good):
                self.assertTrue(tools.book_visit(self.inquiry, day, good)["ok"])
        count = self.saved_visits()
        for bad in ("00:00", "09:59", "08:00", "16:00", "16:30", "18:00", "23:59"):
            with self.subTest(bad=bad):
                result = tools.book_visit(self.inquiry, day, bad)
                self.assertFalse(result["ok"])
                self.assertIn("10 am and 4 pm", result["error"])
        self.assertEqual(self.saved_visits(), count)

    def test_a_weekend_with_a_bad_time_still_gets_the_holiday_message(self):
        result = tools.book_visit(self.inquiry, next_day_with({5}), "20:00")
        self.assertIn("holiday", result["error"])

    def test_the_assistant_is_told_the_rule(self):
        from app import agent
        self.assertIn(tools.VISIT_RULE, agent.SYSTEM_PROMPT)
        self.assertIn("Saturday and Sunday are holidays", agent.SYSTEM_PROMPT)


if __name__ == "__main__":
    unittest.main()
