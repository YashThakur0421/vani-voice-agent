import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("GEMINI_API_KEY", "test-key")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import agent


class Reply:
    def __init__(self, status):
        self.status_code = status


class ThinkingTests(unittest.TestCase):
    def setUp(self):
        self.sent = []
        self.statuses = [200]

        def fake(body, timeout=(4, 8)):
            self.sent.append(body)
            return Reply(self.statuses.pop(0) if self.statuses else 200)

        patch.object(agent, "_post_hedged", fake).start()
        self.addCleanup(patch.stopall)

    def test_the_request_asks_for_low_thinking(self):
        agent.post_hedged({"contents": []})
        self.assertEqual(self.sent[0]["generationConfig"]["thinkingConfig"]["thinkingLevel"], agent.THINKING_LEVEL)
        self.assertEqual(agent.THINKING_LEVEL, "low")

    def test_the_callers_own_body_is_not_changed(self):
        body = {"contents": []}
        agent.post_hedged(body)
        self.assertNotIn("generationConfig", body)

    def test_other_settings_are_kept(self):
        agent.post_hedged({"generationConfig": {"temperature": 0.2}})
        self.assertEqual(self.sent[0]["generationConfig"]["temperature"], 0.2)

    def test_if_the_model_refuses_the_setting_it_asks_again_without_it(self):
        self.statuses = [400, 200]
        reply = agent.post_hedged({"contents": []})
        self.assertEqual(reply.status_code, 200)
        self.assertEqual(len(self.sent), 2)
        self.assertNotIn("generationConfig", self.sent[1])

    def test_empty_setting_turns_it_off(self):
        with patch.object(agent, "THINKING_LEVEL", ""):
            agent.post_hedged({"contents": []})
        self.assertNotIn("generationConfig", self.sent[0])

    def test_other_errors_are_not_repeated(self):
        self.statuses = [503]
        self.assertEqual(agent.post_hedged({}).status_code, 503)
        self.assertEqual(len(self.sent), 1)


if __name__ == "__main__":
    unittest.main()
