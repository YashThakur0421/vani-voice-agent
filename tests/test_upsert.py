import sqlite3
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import tools


class OneRowPerPersonTests(unittest.TestCase):
    """A correction made during the same call must update the saved row, not add another."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.db = Path(folder.name) / "test.db"
        patcher = mock.patch.object(tools, "DB_FILE", self.db)
        patcher.start()
        self.addCleanup(patcher.stop)
        tools.init_db()

    def run_sql(self, sql, args=()):
        conn = sqlite3.connect(self.db)
        conn.execute(sql, args)
        conn.commit()
        conn.close()

    def two_hours_ago(self):
        return (datetime.now() - timedelta(hours=2)).isoformat(timespec="seconds")

    # ---- callbacks ----
    def test_correcting_the_name_updates_the_same_callback(self):
        first = tools.request_callback("Yesh Hakur", "8017053367", "Hostel fees")
        second = tools.request_callback("Yash Thakur", "8017053367", "Hostel fees, urgent")
        self.assertEqual(second["callback_id"], first["callback_id"])
        self.assertTrue(second["updated"])
        self.assertEqual(tools.list_callbacks(), [(first["callback_id"], "Yash Thakur", "8017053367", "Hostel fees, urgent", "pending")])

    def test_a_different_phone_is_a_different_person(self):
        first = tools.request_callback("Yash Thakur", "8017053367", "Fees")
        second = tools.request_callback("Meera Roy", "9123456780", "Scholarships")
        self.assertNotEqual(first["callback_id"], second["callback_id"])
        self.assertNotIn("updated", second)
        self.assertEqual(len(tools.list_callbacks()), 2)

    def test_an_old_callback_is_not_overwritten(self):
        first = tools.request_callback("Yash Thakur", "8017053367", "Fees")
        self.run_sql("UPDATE callbacks SET created_at = ? WHERE id = ?", (self.two_hours_ago(), first["callback_id"]))
        second = tools.request_callback("Yash Thakur", "8017053367", "A new question")
        self.assertNotEqual(first["callback_id"], second["callback_id"])
        self.assertEqual(len(tools.list_callbacks()), 2)

    def test_a_callback_the_office_already_handled_is_not_overwritten(self):
        first = tools.request_callback("Yash Thakur", "8017053367", "Fees")
        self.run_sql("UPDATE callbacks SET status = 'done' WHERE id = ?", (first["callback_id"],))
        second = tools.request_callback("Yash Thakur", "8017053367", "Another question")
        self.assertNotEqual(first["callback_id"], second["callback_id"])
        self.assertEqual(len(tools.list_callbacks()), 2)

    def test_a_failed_validation_changes_nothing(self):
        first = tools.request_callback("Yash Thakur", "8017053367", "Fees")
        bad = tools.request_callback("Y", "8017053367", "Fees")
        self.assertFalse(bad["ok"])
        self.assertEqual(tools.list_callbacks()[0][1], "Yash Thakur")

    # ---- inquiries ----
    def test_saving_the_same_inquiry_again_keeps_one_row_and_one_id(self):
        first = tools.save_inquiry("Yesh Hakur", "8017053367", "BCA")
        second = tools.save_inquiry("Yash Thakur", "8017053367", "MCA")
        self.assertEqual(second["inquiry_id"], first["inquiry_id"])
        self.assertTrue(second["updated"])
        rows = tools.list_inquiries()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0][1:4], ("Yash Thakur", "8017053367", "MCA"))

    def test_a_visit_still_points_at_the_same_inquiry_after_a_correction(self):
        first = tools.save_inquiry("Yesh Hakur", "8017053367", "BCA")
        tools.save_inquiry("Yash Thakur", "8017053367", "BCA")
        day = datetime.now() + timedelta(days=1)
        while day.weekday() > 4:      # visits are only Monday to Friday
            day += timedelta(days=1)
        tomorrow = day.strftime("%Y-%m-%d")
        visit = tools.book_visit(first["inquiry_id"], tomorrow, "11:00")
        self.assertTrue(visit["ok"])
        self.assertEqual(tools.list_visit_requests()[0][1], "Yash Thakur")

    def test_an_old_inquiry_is_not_overwritten(self):
        first = tools.save_inquiry("Yash Thakur", "8017053367", "BCA")
        self.run_sql("UPDATE inquiries SET created_at = ? WHERE id = ?", (self.two_hours_ago(), first["inquiry_id"]))
        second = tools.save_inquiry("Yash Thakur", "8017053367", "MCA")
        self.assertNotEqual(first["inquiry_id"], second["inquiry_id"])
        self.assertEqual(len(tools.list_inquiries()), 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
