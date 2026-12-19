import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("GEMINI_API_KEY", "test-key")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import agent
from app.dialogue import silence_for


class Reply:
    status_code = 200


class AccuracyTests(unittest.TestCase):
    def setUp(self):
        self.sent = []
        patch.object(agent, "_post_hedged", lambda body, timeout=(4, 8): (self.sent.append(body), Reply())[1]).start()
        self.addCleanup(patch.stopall)

    def test_a_call_can_ask_for_no_thinking_setting(self):
        agent.post_hedged({"contents": []}, level="")
        self.assertNotIn("generationConfig", self.sent[0])

    def test_normal_calls_still_use_the_low_setting(self):
        agent.post_hedged({"contents": []})
        self.assertEqual(self.sent[0]["generationConfig"]["thinkingConfig"]["thinkingLevel"], "low")

    def test_a_call_can_choose_its_own_level(self):
        agent.post_hedged({"contents": []}, level="minimal")
        self.assertEqual(self.sent[0]["generationConfig"]["thinkingConfig"]["thinkingLevel"], "minimal")

    def test_speech_to_text_does_not_use_the_low_setting(self):
        source = (ROOT / "app" / "voice.py").read_text(encoding="utf-8")
        self.assertIn('agent.post_hedged(body, (4, STT_TIMEOUT), level="")', source)

    def test_pause_before_she_decides_you_finished(self):
        self.assertEqual(silence_for("Great choice! We offer BCA."), 0.9)
        self.assertEqual(silence_for("What is your mobile number?"), 1.6)


if __name__ == "__main__":
    unittest.main()
