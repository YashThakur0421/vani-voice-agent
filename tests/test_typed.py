"""Typed messages during a call: they follow the same road as spoken words, and have limits."""
import sys
import time
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import json

from app import call
from app.dialogue import GOODBYE
from test_call import app, hear_agent, send_sound, until
from fastapi.testclient import TestClient


def typed(ws, text):
    ws.send_text(json.dumps({"type": "text", "text": text}))


class TypedMessageTests(unittest.TestCase):
    def setUp(self):
        self.transcribe = MagicMock(return_value="spoken words")
        self.run_turn = MagicMock(return_value="BCA is a three year course. Anything else?")
        self.clock = [1000.0]
        self.patches = [
            patch.object(call, "transcribe", self.transcribe),
            patch.object(call, "run_turn", self.run_turn),
            patch.object(call, "fetch_mp3", AsyncMock(side_effect=lambda text: b"MP3:" + text.encode())),
            patch.object(call, "now", lambda: self.clock[0]),
            patch.object(call, "record_call", AsyncMock()),
        ]
        for p in self.patches:
            p.start()
        call.VOICE_CACHE.clear()
        self.client = TestClient(app)

    def tearDown(self):
        for p in self.patches:
            p.stop()

    def start_call(self, ws):
        send_sound(ws, 0.6, loud=False)
        hear_agent(ws)
        until(ws, "state")                                    # listening

    def test_a_typed_message_is_answered_like_a_spoken_one(self):
        with self.client.websocket_connect("/ws/call") as ws:
            self.start_call(ws)
            typed(ws, "What courses do you offer?")
            self.assertEqual(until(ws, "student")["text"], "What courses do you offer?")
            said, chunks = hear_agent(ws)
            self.assertEqual(said["sentences"], ["BCA is a three year course.", "Anything else?"])
        self.assertEqual(self.run_turn.call_args.args[1], "What courses do you offer?")
        self.transcribe.assert_not_called()                  # nothing was listened to

    def test_extra_spaces_are_tidied_and_long_text_is_cut(self):
        with self.client.websocket_connect("/ws/call") as ws:
            self.start_call(ws)
            typed(ws, "  hello    there  " + "x" * 1000)
            until(ws, "student")
            hear_agent(ws)
        sent = self.run_turn.call_args.args[1]
        self.assertTrue(sent.startswith("hello there x"))
        self.assertLessEqual(len(sent), call.MAX_TYPED)

    def test_empty_or_strange_messages_are_ignored_and_the_call_goes_on(self):
        with self.client.websocket_connect("/ws/call") as ws:
            self.start_call(ws)
            for bad in ("", "    ", 123, None, ["a"], {"x": 1}):
                typed(ws, bad)
            ws.send_text("not json at all")
            ws.send_text(json.dumps({"type": "text"}))
            self.run_turn.assert_not_called()
            typed(ws, "a real question")
            self.assertEqual(until(ws, "student")["text"], "a real question")
            hear_agent(ws)
        self.assertEqual(self.run_turn.call_count, 1)

    def test_a_second_message_while_she_is_busy_or_too_fast_is_ignored(self):
        with self.client.websocket_connect("/ws/call") as ws:
            self.start_call(ws)
            typed(ws, "first")
            typed(ws, "second")                               # she is already busy with the first
            until(ws, "student")
            hear_agent(ws)
            until(ws, "state")                                # listening again
            typed(ws, "third, too soon")                      # the clock has not moved: under the minimum gap
            time.sleep(0.3)                                   # let the server read it before the clock moves
            self.clock[0] += call.MIN_TYPED_GAP + 1
            typed(ws, "fourth, in time")
            self.assertEqual(until(ws, "student")["text"], "fourth, in time")
            hear_agent(ws)
        asked = [c.args[1] for c in self.run_turn.call_args_list]
        self.assertEqual(asked, ["first", "fourth, in time"])

    def test_typing_before_she_is_ready_is_ignored(self):
        with self.client.websocket_connect("/ws/call") as ws:
            typed(ws, "too early")                            # the room is still being measured
            self.start_call(ws)
        self.run_turn.assert_not_called()

    def test_typing_goodbye_ends_the_call_politely(self):
        with self.client.websocket_connect("/ws/call") as ws:
            self.start_call(ws)
            typed(ws, "okay bye")
            until(ws, "student")
            said, _ = hear_agent(ws)
            self.assertEqual(said["text"], GOODBYE)
            until(ws, "ended")

    def test_typed_and_spoken_messages_can_be_mixed(self):
        with self.client.websocket_connect("/ws/call") as ws:
            self.start_call(ws)
            typed(ws, "typed one")
            until(ws, "student")
            hear_agent(ws)
            until(ws, "state")
            self.clock[0] += 5
            send_sound(ws, 0.6, loud=True)
            send_sound(ws, 1.3, loud=False)
            self.assertEqual(until(ws, "student")["text"], "spoken words")
            hear_agent(ws)
        asked = [c.args[1] for c in self.run_turn.call_args_list]
        self.assertEqual(asked, ["typed one", "spoken words"])


if __name__ == "__main__":
    unittest.main()
