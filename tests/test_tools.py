import inspect
import sys
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import tools


class ToolTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.original_db = tools.DB_FILE
        tools.DB_FILE = Path(self.tmp.name) / "test.db"
        tools.init_db()

    def tearDown(self):
        tools.DB_FILE = self.original_db
        self.tmp.cleanup()

    def new_inquiry(self):
        return tools.save_inquiry("Riya Sen", "9876543210", "BCA")["inquiry_id"]

    # ---- save_inquiry ----

    def test_save_inquiry_cleans_phone(self):
        result = tools.save_inquiry("Riya Sen", "+91 98765 43210", "BCA")
        self.assertTrue(result["ok"])
        self.assertEqual(tools.list_inquiries()[0][2], "9876543210")

    def test_phone_given_as_number(self):
        self.assertTrue(tools.save_inquiry("Riya Sen", 9876543210, "BCA")["ok"])

    def test_bad_phones_rejected(self):
        for phone in ["12345", "5123456789", "abcdefghij", "", "98765432101234"]:
            with self.subTest(phone=phone):
                self.assertFalse(tools.save_inquiry("Riya Sen", phone, "BCA")["ok"])
        self.assertEqual(tools.list_inquiries(), [])

    def test_bad_name_and_course(self):
        self.assertFalse(tools.save_inquiry("A", "9876543210", "BCA")["ok"])
        self.assertFalse(tools.save_inquiry("   ", "9876543210", "BCA")["ok"])
        self.assertFalse(tools.save_inquiry("Riya Sen", "9876543210", "  ")["ok"])

    def test_sql_injection_text_is_just_text(self):
        evil = "Robert'); DROP TABLE inquiries;--"
        # a name like this is refused now, so the attack text goes in the course, which is free text
        self.assertTrue(tools.save_inquiry("Robert Tables", "9876543210", evil)["ok"])
        rows = tools.list_inquiries()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0][1], "Robert Tables")
        self.assertIn(evil, tuple(rows[0]))

    # ---- book_visit ----

    def test_book_visit_ok(self):
        inquiry_id = self.new_inquiry()
        today = date.today()
        first = today + timedelta(days=1)      # tomorrow, so the test does not depend on the time of day; the two ends of the 60 day window, each moved to a working day (visits are Monday to Friday)
        while first.weekday() >= 5:
            first += timedelta(days=1)
        last = today + timedelta(days=60)
        while last.weekday() >= 5:
            last -= timedelta(days=1)
        for day in [first, last]:
            with self.subTest(day=day):
                result = tools.book_visit(inquiry_id, day.isoformat(), "11:00")      # inside visiting hours (10 am to 4 pm)
                self.assertTrue(result["ok"])
                self.assertEqual(result["status"], "pending")

    def test_book_visit_bad_dates(self):
        inquiry_id = self.new_inquiry()
        yesterday = (date.today() - timedelta(days=1)).isoformat()
        too_far = (date.today() + timedelta(days=61)).isoformat()
        self.assertFalse(tools.book_visit(inquiry_id, yesterday, "11:00")["ok"])
        self.assertFalse(tools.book_visit(inquiry_id, too_far, "11:00")["ok"])
        self.assertEqual(tools.list_visit_requests(), [])

    def test_book_visit_unknown_inquiry(self):
        soon = (date.today() + timedelta(days=3)).isoformat()
        self.assertFalse(tools.book_visit(999, soon, "11:00")["ok"])
        self.assertFalse(tools.book_visit("abc", soon, "11:00")["ok"])
        self.assertEqual(tools.list_visit_requests(), [])

    def test_book_visit_bad_formats(self):
        inquiry_id = self.new_inquiry()
        soon = (date.today() + timedelta(days=3)).isoformat()
        for visit_date, visit_time in [
            ("2026-13-45", "11:00"),
            ("tomorrow", "11:00"),
            (soon, "11 AM"),
            (soon, "25:00"),
        ]:
            with self.subTest(date=visit_date, time=visit_time):
                self.assertFalse(tools.book_visit(inquiry_id, visit_date, visit_time)["ok"])
        self.assertEqual(tools.list_visit_requests(), [])

    # ---- request_callback ----

    def test_request_callback(self):
        ok = tools.request_callback("Karan Mehta", "8765432109", "Fee details")
        self.assertTrue(ok["ok"])
        self.assertFalse(tools.request_callback("Karan Mehta", "123", "Fee details")["ok"])
        self.assertFalse(tools.request_callback("Karan Mehta", "8765432109", "  ")["ok"])
        self.assertEqual(len(tools.list_callbacks()), 1)

    # ---- the door and the menu ----

    def test_run_tool_unknown_and_wrong_args(self):
        self.assertFalse(tools.run_tool("delete_everything", {})["ok"])
        self.assertFalse(tools.run_tool("book_visit", {"inquiry_id": 1})["ok"])
        self.assertFalse(tools.run_tool("save_inquiry", {"name": "A", "color": "red"})["ok"])

    def test_declarations_match_functions(self):
        names = {d["name"] for d in tools.TOOL_DECLARATIONS}
        self.assertEqual(names, set(tools.TOOLS))
        for declaration in tools.TOOL_DECLARATIONS:
            parameters = set(inspect.signature(tools.TOOLS[declaration["name"]]).parameters)
            self.assertEqual(set(declaration["parameters"]["required"]), parameters)
            self.assertEqual(set(declaration["parameters"]["properties"]), parameters)


if __name__ == "__main__":
    unittest.main(verbosity=2)