import json
import sqlite3
from contextlib import closing
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import summary, tools

GREETING = "Hello, this is the admission assistant."


def history_with_a_saved_inquiry():
    return [
        {"role": "user", "parts": [{"text": "Tell me about the BCA course"}]},
        {"role": "model", "parts": [{"text": "BCA is a three year course."}]},
        {"role": "user", "parts": [{"text": "My name is Asha and my number is 9830012345"}]},
        {"role": "model", "parts": [{"functionCall": {"name": "save_inquiry", "args": {"name": "Asha Roy", "phone": "9830012345", "course": "BCA"}}}]},
        {"role": "user", "parts": [{"functionResponse": {"name": "save_inquiry", "response": {"ok": True, "inquiry_id": 1}}}]},
        {"role": "model", "parts": [{"text": "Saved. Anything else?"}]},
    ]


class SummaryTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        patcher = mock.patch.object(tools, "DB_FILE", Path(folder.name) / "test.db")
        patcher.start()
        self.addCleanup(patcher.stop)
        tools.init_db()

    def test_the_transcript_has_only_spoken_words_in_order(self):
        lines = summary.transcript_from(history_with_a_saved_inquiry(), GREETING)
        self.assertEqual(lines[0], ("Assistant", GREETING))
        self.assertEqual([who for who, _ in lines], ["Assistant", "Caller", "Assistant", "Caller", "Assistant"])
        self.assertNotIn("functionCall", json.dumps(lines))

    def test_outcomes_come_from_tools_that_really_succeeded(self):
        self.assertEqual(summary.outcomes_from(history_with_a_saved_inquiry()), ["Saved details: Asha Roy, interested in BCA"])
        failed = history_with_a_saved_inquiry()
        failed[4]["parts"][0]["functionResponse"]["response"] = {"ok": False, "error": "no"}
        self.assertEqual(summary.outcomes_from(failed), [])

    def test_a_call_where_nobody_spoke_is_not_recorded(self):
        self.assertIsNone(summary.save_summary(datetime.now(), 5, [], GREETING))

    def test_notes_written_by_the_ai_are_saved_with_the_transcript(self):
        with mock.patch.object(summary, "ask_for_notes", return_value=("She asked about BCA.", "Details saved.")):
            new_id = summary.save_summary(datetime(2026, 12, 13, 10, 0), 95, history_with_a_saved_inquiry(), GREETING)
        with closing(sqlite3.connect(tools.DB_FILE)) as conn:      # closed, so Windows can delete the temporary file afterwards
            row = conn.execute("SELECT summary, conclusion, seconds, turns, outcomes, transcript FROM call_summaries WHERE id=?", (new_id,)).fetchone()
        self.assertEqual(row[:4], ("She asked about BCA.", "Details saved.", 95, 2))
        self.assertIn("Asha Roy", row[4])
        self.assertEqual(json.loads(row[5])[1], ["Caller", "Tell me about the BCA course"])

    def test_when_the_ai_fails_a_plain_version_is_saved_instead(self):
        with mock.patch.object(summary, "ask_for_notes", side_effect=RuntimeError("503")):
            new_id = summary.save_summary(datetime.now(), 30, history_with_a_saved_inquiry(), GREETING)
        with closing(sqlite3.connect(tools.DB_FILE)) as conn:
            text, conclusion = conn.execute("SELECT summary, conclusion FROM call_summaries WHERE id=?", (new_id,)).fetchone()
        self.assertIn("Tell me about the BCA course", text)
        self.assertIn("Saved details: Asha Roy", conclusion)

    def test_the_ai_is_shown_what_was_really_recorded_so_it_cannot_claim_more(self):
        seen = {}
        def fake_post(url, headers=None, json=None, timeout=None):
            seen["prompt"] = json["contents"][0]["parts"][0]["text"]
            response = mock.Mock(status_code=200)
            response.json.return_value = {"candidates": [{"content": {"parts": [{"text": '{"summary": "A.", "conclusion": "B."}'}]}}]}
            return response
        with mock.patch.dict("os.environ", {"GEMINI_API_KEY": "k"}), mock.patch.object(summary.requests, "post", side_effect=fake_post):
            summary.ask_for_notes([("Caller", "call me back")], ["Saved details: Asha Roy, interested in BCA"])
            self.assertIn("- Saved details: Asha Roy", seen["prompt"])
            summary.ask_for_notes([("Caller", "call me back")], [])
            self.assertIn("Nothing was saved, booked or requested.", seen["prompt"])

    def test_the_ai_reply_is_read_as_json_and_checked(self):
        def reply(text, status=200):
            response = mock.Mock(status_code=status)
            response.json.return_value = {"candidates": [{"content": {"parts": [{"text": text}]}}]}
            return response
        lines = [("Caller", "hello")]
        with mock.patch.dict("os.environ", {"GEMINI_API_KEY": "k"}):
            with mock.patch.object(summary.requests, "post", return_value=reply('{"summary": "A.", "conclusion": "B."}')):
                self.assertEqual(summary.ask_for_notes(lines), ("A.", "B."))
            with mock.patch.object(summary.requests, "post", return_value=reply("not json")):
                with self.assertRaises(RuntimeError):
                    summary.ask_for_notes(lines)
            with mock.patch.object(summary.requests, "post", return_value=reply('{"summary": "", "conclusion": "B."}')):
                with self.assertRaises(RuntimeError):
                    summary.ask_for_notes(lines)


if __name__ == "__main__":
    unittest.main()
