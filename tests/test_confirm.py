import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import agent
from app.confirm import readback_confirmed


def agent_said(text):
    return {"role": "model", "parts": [{"text": text}]}


def student_said(text):
    return {"role": "user", "parts": [{"text": text}]}


READ_BACK = "Your name is Yash Thakur, and your number is 8 0 1 7, 0 5 3, 3 6 7. Is that correct?"


class ReadbackRuleTests(unittest.TestCase):
    def confirmed(self, history, reply, name="Yash Thakur", phone="8017053367"):
        return readback_confirmed(history, reply, name, phone)

    def test_yes_after_a_full_read_back_is_accepted(self):
        for reply in ["Yes.", "Yeah, that's right", "Of course. Of course.", "Yes, which is correct.",
                      "I told you the numbers are correct, please do it urgently", "yes please do that urgently"]:
            with self.subTest(reply=reply):
                self.assertTrue(self.confirmed([agent_said(READ_BACK)], reply))

    def test_no_or_a_correction_is_not_a_confirmation(self):
        for reply in ["No, my name is different", "No you spell my name differently", "That is wrong", "no"]:
            with self.subTest(reply=reply):
                self.assertFalse(self.confirmed([agent_said(READ_BACK)], reply))

    def test_an_unrelated_answer_is_not_a_confirmation(self):
        self.assertFalse(self.confirmed([agent_said(READ_BACK)], "Tell me about the BCA course fees"))

    def test_the_name_must_be_in_the_read_back(self):
        only_number = "Your number is 8 0 1 7, 0 5 3, 3 6 7, and you would like a callback. Is that correct?"
        self.assertFalse(self.confirmed([agent_said(only_number)], "Yes"))

    def test_the_number_must_be_in_the_read_back(self):
        only_name = "Your name is Yash Thakur. Is that correct?"
        self.assertFalse(self.confirmed([agent_said(only_name)], "Yes"))

    def test_a_different_name_than_the_one_read_back_is_refused(self):
        self.assertFalse(self.confirmed([agent_said(READ_BACK)], "Yes", name="YESHTHEKUR"))

    def test_no_read_back_at_all_is_refused(self):
        self.assertFalse(self.confirmed([], "Yes"))
        self.assertFalse(self.confirmed([agent_said("May I have your full name?")], "Yash Thakur 8017053367"))

    def test_only_the_agents_latest_message_counts(self):
        history = [agent_said(READ_BACK), student_said("wait a moment"), agent_said("Sure, go ahead.")]
        self.assertFalse(self.confirmed(history, "Yes"))


class GateInsideRunTurnTests(unittest.TestCase):
    """The same rule, through the real run_turn with a pretend AI."""

    def run_with(self, history, student_says, name="Yash Thakur", phone="8017053367"):
        replies = [
            [{"functionCall": {"name": "request_callback",
                               "args": {"name": name, "phone": phone, "reason": "fees"}}}],
            [{"text": "Please check: is that correct?"}],
        ]
        with mock.patch.object(agent, "ask_raw", side_effect=replies), \
             mock.patch.object(agent, "run_tool", return_value={"ok": True, "callback_id": 1}) as fake_tool, \
             mock.patch.object(agent, "build_context", return_value=""):
            agent.run_turn(history, student_says)
        return fake_tool

    def test_saves_after_read_back_and_yes(self):
        history = [student_said("My name is Yash Thakur and my number is 8017053367"), agent_said(READ_BACK)]
        self.run_with(history, "Yes").assert_called_once()

    def test_refuses_to_save_straight_away(self):
        self.run_with([], "My name is Yash Thakur and my number is 8017053367").assert_not_called()

    def test_refuses_a_corrected_name_that_was_never_read_back(self):
        history = [student_said("my number is 8017043367"), agent_said("Please spell your full name.")]
        self.run_with(history, "YESHTHEKUR", name="YESHTHEKUR", phone="8017043367").assert_not_called()

    def test_refuses_when_the_student_says_no(self):
        history = [student_said("My name is Yash Thakur and my number is 8017053367"), agent_said(READ_BACK)]
        self.run_with(history, "No, my name is different").assert_not_called()


if __name__ == "__main__":
    unittest.main(verbosity=2)
