"""Round 1 fixes, found by testing the edge cases."""
import os
import sys
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import agent, clock, tools
from app.confirm import readback_confirmed, said_yes
from app.dialogue import asks_for_more, is_real_speech, should_hang_up


def working_day():
    day = clock.today() + timedelta(days=1)
    while day.weekday() >= 5:
        day += timedelta(days=1)
    return day


def said(text):
    return [{"role": "model", "parts": [{"text": text}]}]


class GoodbyeTests(unittest.TestCase):
    def test_goodbye_with_more_to_ask_does_not_hang_up(self):
        for text in ["ok that's all, but what about fees?", "bye, wait, one more question",
                     "that is all I know about CSE, tell me more", "bye bye, what is the fee for CSE"]:
            with self.subTest(text=text):
                self.assertTrue(asks_for_more(text))
                self.assertFalse(should_hang_up(text, "Sure. Anything else?"))

    def test_a_clean_goodbye_still_hangs_up(self):
        for text in ["Yes, it's correct. Bye.", "No, that's all from my side. Thank you.", "okay bye", "nothing else, thanks"]:
            with self.subTest(text=text):
                self.assertTrue(should_hang_up(text, "Sure. Anything else?"))

    def test_no_hang_up_while_a_read_back_waits_for_yes(self):
        waiting = "Your name is Asha Roy and your phone number is 9 8 7 6 5, 4 3 2 1 0. Is that correct?"
        self.assertFalse(should_hang_up("bye, my number is 9876543210", waiting))


class CrashedToolTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        for p in (mock.patch.object(tools, "DB_FILE", Path(folder.name) / "t.db"),
                  mock.patch.object(agent, "build_context", lambda q: "")):
            p.start()
            self.addCleanup(p.stop)
        tools.init_db()

    def script(self, rounds):
        it = iter(rounds)
        patcher = mock.patch.object(agent, "ask_raw", lambda messages, context="", retries=2: next(it))
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_a_crashing_tool_leaves_the_history_clean(self):
        history = []
        call = {"functionCall": {"name": "end_call", "args": {"reason": "x"}}}
        self.script([[call]])
        with mock.patch.dict(tools.TOOLS, {"end_call": mock.Mock(side_effect=RuntimeError("database is down"))}):
            with self.assertRaises(RuntimeError):
                agent.run_turn(history, "hello")
        self.assertEqual(history, [])        # nothing half-finished stays in the memory

    def test_tool_arguments_that_are_null_do_not_crash(self):
        history = []
        self.script([[{"functionCall": {"name": "request_callback", "args": None}}], [{"text": "Sorry, say it again."}]])
        self.assertEqual(agent.run_turn(history, "hello"), "Sorry, say it again.")


class TimeTests(unittest.TestCase):
    def test_the_clock_is_india_time_whatever_the_machine_says(self):
        india = datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(hours=5, minutes=30)
        self.assertLess(abs((clock.now() - india).total_seconds()), 5)

    def test_the_prompt_gets_todays_date_at_ask_time(self):
        with mock.patch.object(clock, "today", return_value=date(2027, 1, 4)):
            self.assertIn("Monday, 2027-01-04", agent.system_prompt())
        self.assertNotIn("{TODAY}", agent.system_prompt())

    def test_a_visit_today_at_a_time_that_has_passed_is_refused(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(tools, "DB_FILE", Path(folder) / "t.db"):
            tools.init_db()
            inquiry = tools.save_inquiry("Asha Roy", "9876543210", "BCA")["inquiry_id"]
            monday = date(2027, 1, 4)
            with mock.patch.object(clock, "today", return_value=monday), \
                 mock.patch.object(clock, "now", return_value=datetime(2027, 1, 4, 14, 0)):
                self.assertFalse(tools.book_visit(inquiry, "2027-01-04", "11:00")["ok"])
                self.assertTrue(tools.book_visit(inquiry, "2027-01-04", "15:00")["ok"])


class NameAndPhoneTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        p = mock.patch.object(tools, "DB_FILE", Path(folder.name) / "t.db")
        p.start()
        self.addCleanup(p.stop)
        tools.init_db()

    def test_bad_names_are_refused(self):
        for name in ["12", "1234567890", "A" * 100000, "x", "Asha 2", "<b>Asha</b>"]:
            with self.subTest(name=name[:20]):
                self.assertFalse(tools.save_inquiry(name, "9876543210", "BCA")["ok"])
                self.assertFalse(tools.request_callback(name, "9876543210", "fees")["ok"])

    def test_real_names_are_accepted(self):
        for name in ["Asha Roy", "Md. Asif", "D'Souza", "Mary-Ann Das", "Yash Thakur"]:
            with self.subTest(name=name):
                self.assertTrue(tools.request_callback(name, f"98765{abs(hash(name)) % 90000 + 10000}", "fees")["ok"])

    def test_long_course_and_reason_are_cut(self):
        from app import db
        tools.save_inquiry("Asha Roy", "9876543210", "C" * 500)
        tools.request_callback("Asha Roy", "9876543211", "R" * 5000)
        conn = db.connect(tools.DB_FILE)
        course = conn.execute("SELECT course FROM inquiries").fetchone()[0]
        reason = conn.execute("SELECT reason FROM callbacks").fetchone()[0]
        conn.close()
        self.assertEqual((len(course), len(reason)), (80, 300))

    def test_a_number_with_a_zero_in_front_works(self):
        self.assertEqual(tools.clean_phone("09876543210"), "9876543210")
        self.assertIsNone(tools.clean_phone("0987654321"))
        self.assertIsNone(tools.clean_phone("5876543210"))


class JunkSpeechTests(unittest.TestCase):
    def test_notes_about_silence_are_not_speech(self):
        for text in ["[silence]", "(background noise)", "No speech.", "NO_SPEECH", "[Music]", "Thank you for watching"]:
            with self.subTest(text=text):
                self.assertFalse(is_real_speech(text))

    def test_normal_words_still_count(self):
        for text in ["Yes", "Yash", "Thank you", "tell me about the hostel", "8017053367"]:
            with self.subTest(text=text):
                self.assertTrue(is_real_speech(text))


class YesNoTests(unittest.TestCase):
    def test_yes_phrases(self):
        for text in ["yes", "yeah that's right", "no problem, yes it is correct", "That's absolutely correct.", "Yes."]:
            with self.subTest(text=text):
                self.assertTrue(said_yes(text))

    def test_not_yes(self):
        for text in ["no", "that's not correct", "yes but change the name", "ok let me think about it", "hmm maybe",
                     "yes " + "blah " * 20]:
            with self.subTest(text=text[:30]):
                self.assertFalse(said_yes(text))

    def test_a_longer_name_is_not_the_same_name(self):
        spoken = said("Your name is Yashika Rao and your phone number is 9 8 7 6 5, 4 3 2 1 0. Is that correct?")
        self.assertFalse(readback_confirmed(spoken, "yes", "Yash", "9876543210"))
        self.assertFalse(readback_confirmed(spoken, "yes", "Yash Rao", "9876543210"))
        self.assertTrue(readback_confirmed(spoken, "yes", "Yashika Rao", "9876543210"))


if __name__ == "__main__":
    unittest.main()
