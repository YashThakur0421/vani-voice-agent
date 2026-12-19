"""Speed patch 2: asking Gemini a second time when it is slow, the quick goodbye, and typing counting as 'still there'."""
import json
import os
import sys
import time
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

os.environ.setdefault("GEMINI_API_KEY", "test-key")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import requests

from app import agent, call
from app.dialogue import GOODBYE, NOT_HEARD, NOT_HEARD_AFTER
from fastapi.testclient import TestClient
from test_call import app as call_app, hear_agent, send_sound, until


class Reply:
    def __init__(self, status, label):
        self.status_code, self.label = status, label


def slow(seconds, reply):
    def post(*args, **kwargs):
        time.sleep(seconds)
        return reply
    return post


class HedgeTests(unittest.TestCase):
    def setUp(self):
        self.http = patch.object(agent, "_http").start()
        self.other = patch.object(agent.requests, "post").start()
        patch.object(agent, "HEDGE_AFTER", 0.1).start()
        self.addCleanup(patch.stopall)

    def test_a_fast_answer_is_asked_for_only_once(self):
        self.http.post.return_value = Reply(200, "first")
        self.assertEqual(agent.post_hedged({}).label, "first")
        self.other.assert_not_called()

    def test_a_slow_answer_is_asked_for_a_second_time_and_the_faster_one_is_used(self):
        self.http.post.side_effect = slow(1.0, Reply(200, "first"))
        self.other.return_value = Reply(200, "second")
        began = time.time()
        self.assertEqual(agent.post_hedged({}).label, "second")
        self.assertLess(time.time() - began, 0.8)                  # we did not wait for the slow one

    def test_if_the_second_one_fails_the_first_is_still_used(self):
        self.http.post.side_effect = slow(0.4, Reply(200, "first"))
        self.other.side_effect = requests.ConnectionError("no")
        self.assertEqual(agent.post_hedged({}).label, "first")

    def test_an_error_answer_waits_for_the_other_one_to_try_for_a_good_answer(self):
        self.http.post.side_effect = slow(0.3, Reply(503, "first"))
        self.other.side_effect = slow(0.5, Reply(200, "second"))
        self.assertEqual(agent.post_hedged({}).label, "second")

    def test_two_error_answers_give_the_first_error_back_for_the_normal_retry(self):
        self.http.post.side_effect = slow(0.3, Reply(503, "first"))
        self.other.side_effect = slow(0.3, Reply(503, "second"))
        self.assertEqual(agent.post_hedged({}).status_code, 503)

    def test_when_both_fail_the_error_is_raised(self):
        self.http.post.side_effect = slow(0.3, None)
        self.http.post.side_effect = lambda *a, **k: (time.sleep(0.3), (_ for _ in ()).throw(requests.Timeout("slow")))[1]
        self.other.side_effect = requests.Timeout("slow too")
        with self.assertRaises(requests.RequestException):
            agent.post_hedged({})

    def test_a_quick_error_is_raised_at_once_like_before(self):
        self.http.post.side_effect = requests.ConnectionError("down")
        with self.assertRaises(requests.ConnectionError):
            agent.post_hedged({})
        self.other.assert_not_called()


def tool_round(*names):
    return [{"functionCall": {"name": n, "args": {}}} for n in names]


class QuickGoodbyeTests(unittest.TestCase):
    def run_it(self, student_text, rounds, results):
        history, session = [], {"ended": False}
        asked = iter(rounds)
        patches = [
            patch.object(agent, "ask_raw", side_effect=lambda *a, **k: next(asked)),
            patch.object(agent, "build_context", return_value=""),
            patch.object(agent, "run_tool", side_effect=lambda name, args: results[name]),
            patch.object(agent, "phone_was_said", return_value=True),
            patch.object(agent, "readback_confirmed", return_value=True),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        reply = agent.run_turn(history, student_text, session)
        return reply, history, session, asked

    def test_goodbye_with_a_saved_callback_skips_the_extra_rounds(self):
        reply, history, session, asked = self.run_it(
            "yes it's correct, that's all, bye",
            [tool_round("request_callback"), tool_round("end_call"), [{"text": "never used"}]],
            {"request_callback": {"ok": True}, "end_call": {"ok": True}})
        self.assertEqual(reply, "I have requested a callback for you. Thank you for calling. Goodbye!")
        self.assertTrue(session["ended"])
        self.assertEqual(history[-1]["role"], "model")                  # the history stays in order
        self.assertEqual(len(list(asked)), 2)                           # the second and third rounds were never asked

    def test_a_saved_visit_and_inquiry_are_both_mentioned(self):
        reply, *_ = self.run_it("that's all, bye",
                                [tool_round("save_inquiry", "book_visit")],
                                {"save_inquiry": {"ok": True}, "book_visit": {"ok": True}})
        self.assertIn("saved your details", reply)
        self.assertIn("campus visit", reply)

    def test_only_end_call_gives_the_plain_goodbye(self):
        reply, _, session, _ = self.run_it("thank you, bye", [tool_round("end_call")], {"end_call": {"ok": True}})
        self.assertEqual(reply, GOODBYE)
        self.assertTrue(session["ended"])

    def test_without_goodbye_words_the_normal_loop_goes_on(self):
        reply, _, session, _ = self.run_it("yes it is correct",
                                           [tool_round("request_callback"), [{"text": "I have requested a callback. Anything else?"}]],
                                           {"request_callback": {"ok": True}})
        self.assertEqual(reply, "I have requested a callback. Anything else?")
        self.assertFalse(session["ended"])

    def test_a_failed_save_never_skips_ahead(self):
        reply, _, session, _ = self.run_it("ok bye",
                                           [tool_round("request_callback"), [{"text": "Let me read your details back first."}]],
                                           {"request_callback": {"ok": False, "error": "read back first"}})
        self.assertEqual(reply, "Let me read your details back first.")
        self.assertFalse(session["ended"])


class TypingMeansStillThereTests(unittest.TestCase):
    def setUp(self):
        self.clock = [1000.0]
        self.patches = [
            patch.object(call, "transcribe", MagicMock(return_value="x")),
            patch.object(call, "run_turn", MagicMock(return_value="Fine. Anything else?")),
            patch.object(call, "fetch_mp3", AsyncMock(side_effect=lambda t: b"MP3:" + t.encode())),
            patch.object(call, "now", lambda: self.clock[0]),
            patch.object(call, "record_call", AsyncMock()),
        ]
        for p in self.patches:
            p.start()
            self.addCleanup(p.stop)
        call.VOICE_CACHE.clear()
        self.client = TestClient(call_app)

    def start(self, ws):
        send_sound(ws, 0.6, loud=False)
        hear_agent(ws)
        until(ws, "state")

    def test_without_typing_she_asks_if_the_student_is_still_there(self):
        with self.client.websocket_connect("/ws/call") as ws:
            self.start(ws)
            self.clock[0] += NOT_HEARD_AFTER + 1
            send_sound(ws, 0.2, loud=False)
            said = until(ws, "agent")
            self.assertEqual(said["text"], NOT_HEARD)

    def test_while_the_student_types_she_does_not_ask(self):
        with self.client.websocket_connect("/ws/call") as ws:
            self.start(ws)
            self.clock[0] += NOT_HEARD_AFTER - 2
            ws.send_text(json.dumps({"type": "typing"}))                # a sign that someone is typing
            self.clock[0] += 4                                         # now past the limit, but only 4 seconds since the typing
            send_sound(ws, 0.2, loud=False)
            ws.send_text(json.dumps({"type": "text", "text": "a typed question"}))
            seen = []
            until(ws, "student", collect=seen)
            self.assertFalse([v for kind, v in seen if kind == "json" and v["type"] == "agent"])      # no "Are you still there?" came first


if __name__ == "__main__":
    unittest.main()
