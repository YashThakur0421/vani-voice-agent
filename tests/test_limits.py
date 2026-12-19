"""Safety limits: call length, calls at the same time, calls per visitor, calls per day, text chat, visitor address."""
import json
import os
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

os.environ.setdefault("GEMINI_API_KEY", "test-key")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from fastapi.testclient import TestClient

from app import call, limits
from test_call import app as call_app, hear_agent, send_sound, until


def connection(host="1.2.3.4", **headers):
    return SimpleNamespace(client=SimpleNamespace(host=host), headers={k.replace("_", "-"): v for k, v in headers.items()})


class LimitsTestCase(unittest.TestCase):
    def setUp(self):
        limits.reset()
        self.clock = [1000.0]
        patch.object(limits, "now", lambda: self.clock[0]).start()
        self.addCleanup(patch.stopall)
        self.addCleanup(limits.reset)


class ChoosingTheAddressTests(LimitsTestCase):
    def test_normally_the_address_is_the_one_that_connected(self):
        with patch.dict(os.environ, {"TRUST_PROXY": ""}):
            self.assertEqual(limits.client_ip(connection("5.6.7.8", cf_connecting_ip="9.9.9.9")), "5.6.7.8")

    def test_headers_are_ignored_unless_a_proxy_is_trusted(self):
        with patch.dict(os.environ, {"TRUST_PROXY": "0"}):
            self.assertEqual(limits.client_ip(connection("5.6.7.8", x_forwarded_for="9.9.9.9")), "5.6.7.8")

    def test_behind_a_proxy_the_real_visitor_is_read_from_the_headers(self):
        with patch.dict(os.environ, {"TRUST_PROXY": "1"}):
            self.assertEqual(limits.client_ip(connection("127.0.0.1", cf_connecting_ip="9.9.9.9")), "9.9.9.9")
            self.assertEqual(limits.client_ip(connection("127.0.0.1", x_forwarded_for="8.8.4.4, 10.0.0.1")), "8.8.4.4")

    def test_a_bad_header_falls_back_to_the_connection(self):
        with patch.dict(os.environ, {"TRUST_PROXY": "1"}):
            self.assertEqual(limits.client_ip(connection("127.0.0.1", cf_connecting_ip="not an address")), "127.0.0.1")
            self.assertEqual(limits.client_ip(connection("127.0.0.1")), "127.0.0.1")

    def test_a_connection_without_an_address(self):
        self.assertEqual(limits.client_ip(SimpleNamespace(client=None, headers={})), "unknown")


class StartingCallsTests(LimitsTestCase):
    def test_calls_at_the_same_time_are_limited(self):
        with patch.object(limits, "MAX_ACTIVE_CALLS", 2):
            self.assertTrue(limits.try_start("a")[0])
            self.assertTrue(limits.try_start("b")[0])
            ok, reason = limits.try_start("c")
            self.assertFalse(ok)
            self.assertEqual(reason, limits.BUSY)

    def test_a_finished_call_frees_a_line(self):
        with patch.object(limits, "MAX_ACTIVE_CALLS", 1):
            self.assertTrue(limits.try_start("a")[0])
            self.assertFalse(limits.try_start("b")[0])
            limits.finish()
            self.assertTrue(limits.try_start("b")[0])

    def test_finish_never_goes_below_zero(self):
        limits.finish()
        limits.finish()
        with patch.object(limits, "MAX_ACTIVE_CALLS", 1):
            self.assertTrue(limits.try_start("a")[0])
            self.assertFalse(limits.try_start("b")[0])

    def test_one_visitor_is_limited_per_hour(self):
        with patch.object(limits, "MAX_CALLS_PER_HOUR", 2), patch.object(limits, "MAX_ACTIVE_CALLS", 10):
            self.assertTrue(limits.try_start("a")[0])
            self.assertTrue(limits.try_start("a")[0])
            ok, reason = limits.try_start("a")
            self.assertFalse(ok)
            self.assertEqual(reason, limits.TOO_MANY_FROM_YOU)
            self.assertTrue(limits.try_start("other visitor")[0])

    def test_the_hour_limit_ends_after_an_hour(self):
        with patch.object(limits, "MAX_CALLS_PER_HOUR", 1), patch.object(limits, "MAX_ACTIVE_CALLS", 10):
            self.assertTrue(limits.try_start("a")[0])
            self.assertFalse(limits.try_start("a")[0])
            self.clock[0] += 3601
            self.assertTrue(limits.try_start("a")[0])

    def test_all_visitors_together_are_limited_per_day(self):
        with patch.object(limits, "MAX_CALLS_PER_DAY", 3), patch.object(limits, "MAX_ACTIVE_CALLS", 10):
            for name in "abc":
                self.assertTrue(limits.try_start(name)[0])
            ok, reason = limits.try_start("d")
            self.assertFalse(ok)
            self.assertEqual(reason, limits.DAY_FULL)
            self.clock[0] += 86401
            self.assertTrue(limits.try_start("d")[0])

    def test_a_refused_call_does_not_use_up_the_visitors_hour(self):
        with patch.object(limits, "MAX_ACTIVE_CALLS", 1), patch.object(limits, "MAX_CALLS_PER_HOUR", 2):
            self.assertTrue(limits.try_start("a")[0])
            for _ in range(5):
                self.assertFalse(limits.try_start("b")[0])         # busy
            limits.finish()
            self.assertTrue(limits.try_start("b")[0])


class TextChatTests(LimitsTestCase):
    def test_too_many_messages_in_a_minute(self):
        with patch.object(limits, "MAX_CHATS_PER_MINUTE", 3):
            self.assertTrue(all(limits.allow_chat("a") for _ in range(3)))
            self.assertFalse(limits.allow_chat("a"))
            self.assertTrue(limits.allow_chat("b"))
            self.clock[0] += 61
            self.assertTrue(limits.allow_chat("a"))


class SettingsTests(unittest.TestCase):
    def test_numbers_can_come_from_the_env_file_and_bad_values_are_ignored(self):
        with patch.dict(os.environ, {"X_TEST": "7"}):
            self.assertEqual(limits._number("X_TEST", 3), 7)
        with patch.dict(os.environ, {"X_TEST": "many"}):
            self.assertEqual(limits._number("X_TEST", 3), 3)
        with patch.dict(os.environ, {"X_TEST": "0"}):
            self.assertEqual(limits._number("X_TEST", 3), 1)

    def test_normal_values(self):
        self.assertEqual((limits.MAX_CALL_SECONDS, limits.MAX_ACTIVE_CALLS, limits.MAX_CALLS_PER_HOUR), (300, 2, 6))


class ServerTests(LimitsTestCase):
    def setUp(self):
        super().setUp()
        from app import server
        self.server = server

        async def fake_call(websocket):
            await websocket.accept()
            await websocket.send_text(json.dumps({"type": "state", "state": "listening"}))
            await websocket.receive()                              # stays until the visitor leaves

        patch.object(server, "run_call", fake_call).start()
        self.client = TestClient(server.app)                       # no "with": the server's start-up work is not needed here

    def test_the_second_call_is_refused_when_only_one_line_is_allowed(self):
        with patch.object(limits, "MAX_ACTIVE_CALLS", 1):
            with self.client.websocket_connect("/ws/call") as first:
                self.assertEqual(first.receive_json()["type"], "state")
                with self.client.websocket_connect("/ws/call") as second:
                    error = second.receive_json()
                    self.assertEqual(error, {"type": "error", "message": limits.BUSY})
                    self.assertEqual(second.receive_json()["type"], "ended")

    def test_the_line_is_free_again_after_the_call(self):
        with patch.object(limits, "MAX_ACTIVE_CALLS", 1):
            with self.client.websocket_connect("/ws/call") as first:
                first.receive_json()
            with self.client.websocket_connect("/ws/call") as again:
                self.assertEqual(again.receive_json()["type"], "state")

    def test_the_line_is_freed_even_if_the_call_crashes(self):
        async def broken(websocket):
            await websocket.accept()
            raise RuntimeError("boom")
        with patch.object(self.server, "run_call", broken), patch.object(limits, "MAX_ACTIVE_CALLS", 1):
            try:
                with self.client.websocket_connect("/ws/call") as ws:
                    ws.receive_json()
            except Exception:
                pass
        self.assertTrue(limits.try_start("anyone")[0])

    def test_text_chat_is_limited(self):
        with patch.object(limits, "MAX_CHATS_PER_MINUTE", 2):
            session = self.client.post("/api/start").json()["session_id"]
            with patch.object(self.server, "run_turn", return_value="Fine."):
                codes = [self.client.post("/api/chat", json={"session_id": session, "text": "hello"}).status_code for _ in range(4)]
        self.assertEqual(codes, [200, 200, 429, 429])

    def test_the_list_of_text_chats_cannot_grow_without_end(self):
        self.server.sessions.clear()
        for _ in range(520):
            self.client.post("/api/start")
        self.assertLessEqual(len(self.server.sessions), 500)


class CallLengthTests(LimitsTestCase):
    """A real call, with a fake clock for both the call and the limits."""

    def setUp(self):
        super().setUp()
        self.run_turn = MagicMock(return_value="BCA is a three year course. Anything else?")
        for p in (
            patch.object(call, "transcribe", MagicMock(return_value="spoken words")),
            patch.object(call, "run_turn", self.run_turn),
            patch.object(call, "fetch_mp3", AsyncMock(side_effect=lambda text: b"MP3:" + text.encode())),
            patch.object(call, "now", lambda: self.clock[0]),
            patch.object(call, "record_call", AsyncMock()),
            patch.object(call, "MAX_CALL_SECONDS", 100),
        ):
            p.start()
        call.VOICE_CACHE.clear()
        self.client = TestClient(call_app)

    def start_call(self, ws):
        send_sound(ws, 0.6, loud=False)
        hear_agent(ws)
        until(ws, "state")

    def test_the_call_ends_politely_when_its_time_is_over(self):
        with self.client.websocket_connect("/ws/call") as ws:
            self.start_call(ws)
            self.clock[0] += 101
            ws.send_text(json.dumps({"type": "text", "text": "tell me about BCA"}))
            until(ws, "student")
            hear_agent(ws)                                     # her answer to the question
            said = until(ws, "agent")                          # then the time-up line
            self.assertEqual(said["text"], limits.TIME_UP)
            for _ in said["sentences"]:
                ws.receive()
            ws.send_text(json.dumps({"type": "playback_done"}))
            until(ws, "ended")

    def test_a_short_call_is_not_cut(self):
        with self.client.websocket_connect("/ws/call") as ws:
            self.start_call(ws)
            self.clock[0] += 50
            ws.send_text(json.dumps({"type": "text", "text": "tell me about BCA"}))
            until(ws, "student")
            hear_agent(ws)
            self.assertEqual(until(ws, "state")["state"], "listening")

    def test_a_call_that_never_finishes_a_turn_is_still_ended(self):
        with self.client.websocket_connect("/ws/call") as ws:
            self.start_call(ws)
            self.clock[0] += 161                               # more than the limit plus one minute
            send_sound(ws, 0.1, loud=False)
            said = until(ws, "agent")
            self.assertEqual(said["text"], limits.TIME_UP)


if __name__ == "__main__":
    unittest.main()
