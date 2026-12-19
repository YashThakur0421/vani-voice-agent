import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient

from app import server
from app.agent import LLMError


class ServerTests(unittest.TestCase):
    def setUp(self):
        # no real database or search index is touched by these tests
        for name in ("init_db", "build_index"):
            patcher = mock.patch.object(server, name)
            patcher.start()
            self.addCleanup(patcher.stop)
        server.sessions.clear()
        self.client = TestClient(server.app)
        self.client.__enter__()
        self.addCleanup(self.client.__exit__, None, None, None)

    def start_call(self):
        return self.client.post("/api/start").json()

    def test_start_gives_a_session_and_the_greeting(self):
        data = self.start_call()
        self.assertTrue(data["session_id"])
        self.assertEqual(data["greeting"], server.GREETING)

    def test_chat_returns_the_reply(self):
        sid = self.start_call()["session_id"]
        with mock.patch.object(server, "run_turn", return_value="We offer BCA.") as fake:
            response = self.client.post("/api/chat", json={"session_id": sid, "text": "  Tell me about BCA  "})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"reply": "We offer BCA.", "ended": False})
        history, text, state = fake.call_args.args
        self.assertEqual(text, "Tell me about BCA")        # trimmed

    def test_unknown_session_is_404(self):
        response = self.client.post("/api/chat", json={"session_id": "nope", "text": "hello"})
        self.assertEqual(response.status_code, 404)

    def test_empty_or_huge_text_is_rejected(self):
        sid = self.start_call()["session_id"]
        for bad in ("", "x" * 501):
            with self.subTest(length=len(bad)):
                response = self.client.post("/api/chat", json={"session_id": sid, "text": bad})
                self.assertEqual(response.status_code, 422)

    def test_ended_flag_is_passed_to_the_page(self):
        sid = self.start_call()["session_id"]

        def goodbye(history, text, state):
            state["ended"] = True
            return "Goodbye!"

        with mock.patch.object(server, "run_turn", side_effect=goodbye):
            response = self.client.post("/api/chat", json={"session_id": sid, "text": "bye"})
        self.assertEqual(response.json(), {"reply": "Goodbye!", "ended": True})

    def test_ai_problem_becomes_503_with_a_readable_message(self):
        sid = self.start_call()["session_id"]
        with mock.patch.object(server, "run_turn", side_effect=LLMError("Too many requests right now.")):
            response = self.client.post("/api/chat", json={"session_id": sid, "text": "hello"})
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["detail"], "Too many requests right now.")

    def test_two_callers_do_not_share_a_conversation(self):
        first = self.start_call()["session_id"]
        second = self.start_call()["session_id"]
        seen = []

        def remember(history, text, state):
            history.append(text)
            seen.append(list(history))
            return "ok"

        with mock.patch.object(server, "run_turn", side_effect=remember):
            self.client.post("/api/chat", json={"session_id": first, "text": "I am the first caller"})
            self.client.post("/api/chat", json={"session_id": second, "text": "I am the second caller"})
        self.assertEqual(seen, [["I am the first caller"], ["I am the second caller"]])


if __name__ == "__main__":
    unittest.main(verbosity=2)
