import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import guard

DATA = (
    "admission@ticollege.ac.in info@ticollege.ac.in "
    "+91 9836544416 +91 9836544417 033-23575683 Pincode 700091 about 25,000 visitors"
)
ALLOWED = guard.build_allowed(DATA)


class GuardTests(unittest.TestCase):
    def test_known_contacts_pass_in_any_format(self):
        replies = [
            "Email admission@ticollege.ac.in",
            "Email ADMISSION@ticollege.ac.in",
            "Call +91 9836544416",
            "Call 9836544416",
            "Call +91 98365 44416",
            "Call 033-23575683",
            "Call 033 2357 5683",
        ]
        for reply in replies:
            with self.subTest(reply=reply):
                self.assertEqual(guard.unknown_contacts(reply, ALLOWED), [])

    def test_invented_contacts_are_caught(self):
        replies = [
            "Email admission@tmsl.etnin.org",
            "Email admissions@ticollege.ac.in",
            "Call +91-33-23355620",
            "Call 9830173333",
        ]
        for reply in replies:
            with self.subTest(reply=reply):
                self.assertNotEqual(guard.unknown_contacts(reply, ALLOWED), [])

    def test_dates_pincodes_and_counts_are_not_flagged(self):
        reply = "Visit on 2026-12-16 at 11:00. The pincode is 700091 and about 25,000 people come."
        self.assertEqual(guard.unknown_contacts(reply, ALLOWED), [])

class WiringTests(unittest.TestCase):
    def test_safe_reply_passes_its_own_guard(self):
        from app import agent
        self.assertEqual(guard.unknown_contacts(agent.SAFE_CONTACT_REPLY, agent.ALLOWED), [])

    def test_agent_blocks_invented_and_allows_real(self):
        from app import agent
        self.assertEqual(agent.apply_guard("Call 9830173333"), agent.SAFE_CONTACT_REPLY)
        real = "Email admission@ticollege.ac.in"
        self.assertEqual(agent.apply_guard(real), real)

    def test_student_own_number_is_allowed(self):
        from app import agent
        reply = "I have saved your number 9123456780."
        self.assertEqual(agent.apply_guard(reply, "my number is 9123456780"), reply)
        self.assertEqual(agent.apply_guard(reply), agent.SAFE_CONTACT_REPLY)

class TestPhoneFromStudent(unittest.TestCase):
    said = "Yeah sure. 8017-053-367."

    def test_number_the_student_said_is_accepted(self):
        self.assertTrue(guard.phone_was_said("8017053367", self.said))

    def test_number_with_country_code_is_accepted(self):
        self.assertTrue(guard.phone_was_said("+91 80170 53367", self.said))

    def test_invented_number_is_rejected(self):
        self.assertFalse(guard.phone_was_said("9876543210", self.said))

    def test_nothing_said_means_rejected(self):
        self.assertFalse(guard.phone_was_said("8017053367", "I want to know about the BCA course."))

class ToolPhoneCheckTests(unittest.TestCase):
    def run_with_fake_model(self, student_says, phone_in_tool_call, history=None):
        from unittest import mock
        from app import agent
        model_replies = [
            [{"functionCall": {"name": "request_callback",
                               "args": {"name": "Yash", "phone": phone_in_tool_call, "reason": "fees"}}}],
            [{"text": "Thank you."}],
        ]
        with mock.patch.object(agent, "ask_raw", side_effect=model_replies), \
             mock.patch.object(agent, "run_tool", return_value={"ok": True, "callback_id": 1}) as fake_tool, \
             mock.patch.object(agent, "build_context", return_value=""):
            agent.run_turn(history if history is not None else [], student_says)
        return fake_tool

    def test_invented_phone_never_reaches_the_tool(self):
        fake_tool = self.run_with_fake_model("My name is Yash, call me about fees", "9876543210")
        fake_tool.assert_not_called()

    def test_phone_the_student_said_reaches_the_tool(self):
        history = [
            {"role": "user", "parts": [{"text": "My name is Yash, my number is 8017053367"}]},
            {"role": "model", "parts": [{"text": "Your name is Yash and your number is 8 0 1 7, 0 5 3, 3 6 7. Is that correct?"}]},
        ]
        fake_tool = self.run_with_fake_model("Yes", "8017053367", history)
        fake_tool.assert_called_once()


if __name__ == "__main__":
    unittest.main(verbosity=2)