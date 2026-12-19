import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import agent, tools


class EndCallTests(unittest.TestCase):
    goodbye_replies = [
        [{"functionCall": {"name": "end_call", "args": {"reason": "student said we will talk later"}}}],
        [{"text": "Thank you for calling. Goodbye!"}],
    ]

    def run_turn_with(self, *extra):
        with mock.patch.object(agent, "ask_raw", side_effect=list(self.goodbye_replies)), \
             mock.patch.object(agent, "build_context", return_value=""):
            return agent.run_turn([], "okay, we will talk later", *extra)

    def test_end_call_tool_is_declared_and_works(self):
        names = [d["name"] for d in tools.TOOL_DECLARATIONS]
        self.assertIn("end_call", names)
        self.assertTrue(tools.run_tool("end_call", {"reason": "student said bye"})["ok"])

    def test_run_turn_marks_the_session_as_ended(self):
        session = {"ended": False}
        reply = self.run_turn_with(session)
        self.assertEqual(reply, "Thank you for calling. Goodbye!")
        self.assertTrue(session["ended"])

    def test_session_stays_open_when_end_call_is_not_used(self):
        session = {"ended": False}
        with mock.patch.object(agent, "ask_raw", return_value=[{"text": "Sure, which course?"}]), \
             mock.patch.object(agent, "build_context", return_value=""):
            agent.run_turn([], "tell me about BCA", session)
        self.assertFalse(session["ended"])

    def test_old_callers_without_a_session_still_work(self):
        self.assertEqual(self.run_turn_with(), "Thank you for calling. Goodbye!")


if __name__ == "__main__":
    unittest.main(verbosity=2)
