import asyncio
"""The live call, tested through a real WebSocket with the speech-to-text, the brain and the voice replaced."""
import faulthandler
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import numpy as np
from fastapi import FastAPI, WebSocket
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import call
from app.agent import GREETING, LLMError
from app.dialogue import GOODBYE, IDLE_GOODBYE, NOT_HEARD, TROUBLE
from app.vad import SAMPLE_RATE

app = FastAPI()


@app.websocket("/ws/call")
async def endpoint(websocket: WebSocket):
    await call.run_call(websocket)


CHUNK = SAMPLE_RATE // 50                      # 20 ms, like the browser


def setUpModule():
    faulthandler.dump_traceback_later(120, exit=True)      # if a test ever hangs, show where and stop


def tearDownModule():
    faulthandler.cancel_dump_traceback_later()


def pcm(seconds, loud):
    n = int(SAMPLE_RATE * seconds)
    if loud:
        wave = 6000 * np.sin(2 * np.pi * 440 * np.arange(n) / SAMPLE_RATE)
    else:
        wave = np.zeros(n)
    return wave.astype("<i2").tobytes()


def send_sound(ws, seconds, loud):
    data = pcm(seconds, loud)
    step = CHUNK * 2
    for i in range(0, len(data), step):
        ws.send_bytes(data[i:i + step])


def next_message(ws):
    message = ws.receive()
    if message.get("bytes") is not None:
        return ("bytes", message["bytes"])
    if message.get("text") is not None:
        return ("json", json.loads(message["text"]))
    return ("closed", None)


def until(ws, kind, collect=None):
    """Read messages until a JSON message of this type arrives; returns it."""
    while True:
        what, value = next_message(ws)
        if collect is not None:
            collect.append((what, value))
        if what == "json" and value["type"] == kind:
            return value
        if what == "closed":
            raise AssertionError(f"the call closed while waiting for {kind!r}")


def hear_agent(ws):
    """Read one spoken line: its JSON message plus one mp3 per sentence; then tell the server we played it."""
    said = until(ws, "agent")
    chunks = []
    for _ in said["sentences"]:
        what, value = next_message(ws)
        assert what == "bytes", what
        chunks.append(value)
    ws.send_text(json.dumps({"type": "playback_done"}))
    return said, chunks


class CallTests(unittest.TestCase):
    def setUp(self):
        self.transcribe = MagicMock(return_value="tell me about the BCA course")
        self.run_turn = MagicMock(return_value="BCA is a three year course. Anything else?")
        self.fetch = AsyncMock(side_effect=lambda text: b"MP3:" + text.encode())
        self.clock = [1000.0]
        self.patches = [
            patch.object(call, "transcribe", self.transcribe),
            patch.object(call, "run_turn", self.run_turn),
            patch.object(call, "fetch_mp3", self.fetch),
            patch.object(call, "now", lambda: self.clock[0]),
            patch.object(call, "record_call", AsyncMock()),        # the notes are tested on their own; no network or database here
        ]
        for p in self.patches:
            p.start()
        call.VOICE_CACHE.clear()
        self.client = TestClient(app)

    def tearDown(self):
        for p in self.patches:
            p.stop()

    def start_call(self, ws):
        send_sound(ws, 0.6, loud=False)               # the half second of room noise
        said, chunks = hear_agent(ws)
        until(ws, "state")                            # "listening"
        return said, chunks

    def speak(self, ws):
        send_sound(ws, 0.6, loud=True)
        send_sound(ws, 1.3, loud=False)

    def test_greeting_arrives_with_one_mp3_per_sentence(self):
        with self.client.websocket_connect("/ws/call") as ws:
            said, chunks = self.start_call(ws)
        self.assertEqual(said["text"], GREETING)
        self.assertEqual(len(chunks), len(said["sentences"]))
        self.assertTrue(all(c.startswith(b"MP3:") for c in chunks))

    def test_a_full_turn(self):
        with self.client.websocket_connect("/ws/call") as ws:
            self.start_call(ws)
            self.speak(ws)
            self.assertEqual(until(ws, "student")["text"], "tell me about the BCA course")
            said, chunks = hear_agent(ws)
            self.assertEqual(said["sentences"], ["BCA is a three year course.", "Anything else?"])
            self.assertEqual(len(chunks), 2)
            self.assertEqual(until(ws, "state")["state"], "listening")
        args = self.run_turn.call_args.args
        self.assertEqual(args[1], "tell me about the BCA course")
        self.assertEqual(args[2], {"ended": False})

    def test_sound_sent_while_the_agent_is_speaking_is_ignored(self):
        with self.client.websocket_connect("/ws/call") as ws:
            send_sound(ws, 0.6, loud=False)
            said = until(ws, "agent")
            for _ in said["sentences"]:
                next_message(ws)
            self.speak(ws)                            # talking over the greeting
            ws.send_text(json.dumps({"type": "playback_done"}))
            until(ws, "state")
        self.transcribe.assert_not_called()

    def test_goodbye_words_end_the_call_without_the_brain(self):
        self.transcribe.return_value = "okay bye"
        with self.client.websocket_connect("/ws/call") as ws:
            self.start_call(ws)
            self.speak(ws)
            said, _ = hear_agent(ws)
            self.assertEqual(said["text"], GOODBYE)
            until(ws, "ended")
        self.run_turn.assert_not_called()

    def test_yes_and_bye_in_one_sentence_still_reaches_the_brain_then_hangs_up(self):
        self.transcribe.return_value = "Yes, it's correct. Bye."
        self.run_turn.return_value = "Your callback is booked. Thank you!"       # the brain did not call end_call
        with self.client.websocket_connect("/ws/call") as ws:
            self.start_call(ws)
            self.speak(ws)
            said, _ = hear_agent(ws)
            self.assertEqual(said["text"], "Your callback is booked. Thank you!")
            until(ws, "ended")
        self.run_turn.assert_called_once()

    def test_yes_and_bye_in_one_breath_still_saves(self):
        """The student confirms the read-back and says bye in the same sentence: the brain must still run."""
        self.transcribe.return_value = "Yes, it's correct. Bye."
        asked = "Just to confirm, your name is Yash Thakur and your number is 8 0 1 7, 0 5 3, 3 6 7. Is that correct?"

        def brain(history, text, session):
            history.append({"role": "user", "parts": [{"text": text}]})
            history.append({"role": "model", "parts": [{"text": "Done. Goodbye!"}]})
            return "Done. Goodbye!"
        self.run_turn.side_effect = brain
        with self.client.websocket_connect("/ws/call") as ws:
            self.start_call(ws)
            self.speak(ws)
            hear_agent(ws)
            until(ws, "ended")
        self.run_turn.assert_called_once()

    def test_okay_bye_after_a_read_back_is_not_a_quick_hangup(self):
        self.transcribe.return_value = "okay bye"
        asked = "Just to confirm, your name is Yash Thakur and your number is 8 0 1 7, 0 5 3, 3 6 7. Is that correct?"
        original = call.Call.__init__

        def init(self_, websocket):
            original(self_, websocket)
            self_.history.append({"role": "model", "parts": [{"text": asked}]})
        self.run_turn.return_value = "Saved. Goodbye!"
        with patch.object(call.Call, "__init__", init):
            with self.client.websocket_connect("/ws/call") as ws:
                self.start_call(ws)
                self.speak(ws)
                said, _ = hear_agent(ws)
                self.assertEqual(said["text"], "Saved. Goodbye!")
                until(ws, "ended")
        self.run_turn.assert_called_once()

    def test_the_end_call_tool_hangs_up_after_the_goodbye(self):
        def brain(history, text, session):
            session["ended"] = True
            return "Thank you for calling. Goodbye!"
        self.run_turn.side_effect = brain
        with self.client.websocket_connect("/ws/call") as ws:
            self.start_call(ws)
            self.speak(ws)
            said, _ = hear_agent(ws)
            self.assertIn("Goodbye", said["text"])
            until(ws, "ended")

    def test_brain_trouble_is_spoken_and_the_call_continues(self):
        self.run_turn.side_effect = LLMError("down")
        with self.client.websocket_connect("/ws/call") as ws:
            self.start_call(ws)
            self.speak(ws)
            said, _ = hear_agent(ws)
            self.assertEqual(said["text"], TROUBLE)
            self.assertEqual(until(ws, "state")["state"], "listening")

    def test_not_heard_is_said_only_once_per_silence(self):
        self.transcribe.return_value = ""
        with self.client.websocket_connect("/ws/call") as ws:
            self.start_call(ws)
            self.speak(ws)
            said, _ = hear_agent(ws)
            self.assertEqual(said["text"], NOT_HEARD)
            until(ws, "state")
            self.speak(ws)
            seen = []
            until(ws, "state", collect=seen)          # "thinking"
            self.assertEqual(until(ws, "state")["state"], "listening")   # straight back: nothing said
        self.assertFalse([v for kind, v in seen if kind == "json" and v["type"] == "agent"])

    def test_long_silence_asks_once_then_hangs_up(self):
        with self.client.websocket_connect("/ws/call") as ws:
            self.start_call(ws)
            self.clock[0] += 10                        # more than 9 s of silence: ask once
            send_sound(ws, 0.1, loud=False)
            said, _ = hear_agent(ws)
            self.assertEqual(said["text"], NOT_HEARD)
            until(ws, "state")
            self.clock[0] += 7                         # 17 s since the last real speech: still waiting
            send_sound(ws, 0.1, loud=False)
            self.clock[0] += 10                        # 27 s: give up
            send_sound(ws, 0.1, loud=False)
            said, _ = hear_agent(ws)
            self.assertEqual(said["text"], IDLE_GOODBYE)
            until(ws, "ended")

    def test_a_failing_cloud_voice_sends_empty_audio_so_the_browser_can_speak(self):
        self.fetch.side_effect = RuntimeError("no internet")
        with self.client.websocket_connect("/ws/call") as ws:
            said, chunks = self.start_call(ws)
        self.assertEqual(chunks, [b""] * len(said["sentences"]))

    def test_a_voice_that_fails_once_is_tried_again_before_giving_up(self):
        results = [RuntimeError("blip"), b"MP3:second try"]
        async def flaky(text):
            outcome = results.pop(0) if results else b"MP3:" + text.encode()
            if isinstance(outcome, Exception):
                raise outcome
            return outcome
        self.fetch.side_effect = flaky
        with self.client.websocket_connect("/ws/call") as ws:
            said, chunks = self.start_call(ws)
        self.assertTrue(all(c.startswith(b"MP3:") for c in chunks), chunks)

    def test_a_line_said_before_is_not_fetched_again(self):
        async def run():
            speaker = call.Call.__new__(call.Call)
            first = await call.Call.safe_mp3(speaker, "Thank you for calling.")
            second = await call.Call.safe_mp3(speaker, "Thank you for calling.")
            return first, second
        first, second = asyncio.run(run())
        self.assertEqual(first, second)
        self.assertEqual(self.fetch.await_count, 1)

    def test_after_the_call_the_notes_are_written_from_what_was_said(self):
        recorder = AsyncMock()

        def brain(history, text, session):                # like the real brain: it remembers both sides
            history.append({"role": "user", "parts": [{"text": text}]})
            history.append({"role": "model", "parts": [{"text": "BCA is a three year course. Anything else?"}]})
            return "BCA is a three year course. Anything else?"
        self.run_turn.side_effect = brain
        with patch.object(call, "record_call", recorder):
            with self.client.websocket_connect("/ws/call") as ws:
                self.start_call(ws)
                self.speak(ws)
                until(ws, "student")
                hear_agent(ws)
                until(ws, "state")
        recorder.assert_awaited_once()
        started_at, seconds, history = recorder.await_args.args
        self.assertEqual(history[0]["parts"][0]["text"], "tell me about the BCA course")

    def test_a_problem_while_writing_the_notes_never_breaks_the_call(self):
        async def run():
            with patch.object(call, "save_summary", side_effect=RuntimeError("disk full")):
                await call.record_call(None, 1, [])
        asyncio.run(run())          # must not raise

    def test_nonsense_messages_are_ignored(self):
        with self.client.websocket_connect("/ws/call") as ws:
            ws.send_text("this is not json")
            ws.send_text("[1, 2, 3]")
            ws.send_bytes(b"\x01\x02\x03")             # odd number of bytes: not valid 16-bit sound
            self.start_call(ws)

    def test_hangup_from_the_browser_ends_the_call(self):
        with self.client.websocket_connect("/ws/call") as ws:
            self.start_call(ws)
            ws.send_text(json.dumps({"type": "hangup"}))
            until(ws, "ended")


if __name__ == "__main__":
    unittest.main(verbosity=2)
