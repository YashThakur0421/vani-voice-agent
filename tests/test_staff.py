"""The 'staff-only' answers, entry routes (B.Tech, M.Tech) and scholarships."""
import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("GEMINI_API_KEY", "test-key")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

FAQ = (ROOT / "data" / "faq.md").read_text(encoding="utf-8")


def section(title):
    start = FAQ.index("## " + title)
    rest = FAQ[start + 3:]
    end = rest.find("\n## ")
    return rest if end == -1 else rest[:end]


class FaqTests(unittest.TestCase):
    def test_btech_entry_routes_are_listed(self):
        text = section("B.Tech admission: entrance exams and lateral entry")
        for word in ("JEE Main", "WBJEE", "lateral entry", "second year"):
            self.assertIn(word, text)

    def test_mtech_entry_routes_are_listed(self):
        text = section("M.Tech admission: GATE and PGET")
        for word in ("GATE", "PGET", "national", "state"):
            self.assertIn(word, text)

    def test_scholarships_point_to_the_officials(self):
        text = section("Scholarships")
        for word in ("government", "private", "admission officials", "callback"):
            self.assertIn(word, text)

    def test_no_rank_score_or_amount_is_invented(self):
        for title in ("B.Tech admission: entrance exams and lateral entry", "M.Tech admission: GATE and PGET", "Scholarships"):
            text = section(title)
            self.assertNotRegex(text, r"\b\d{3,}\b")
            self.assertNotIn("%", text)
        self.assertNotRegex(FAQ, r"(?i)(rs\.?|₹|inr)\s*\d")

    def test_staff_only_section_offers_a_callback(self):
        text = section("Information that is not available")
        for word in ("fees", "admission dates", "documents", "placement", "office hours", "callback"):
            self.assertIn(word, text)
        self.assertNotIn("entrance examination requirements", text)

    def test_the_not_available_section_is_still_the_last_one(self):
        self.assertTrue(FAQ.rstrip().endswith(section("Information that is not available").rstrip()))


class PromptTests(unittest.TestCase):
    def test_her_instructions_have_the_staff_only_rule(self):
        from app import agent
        prompt = agent.SYSTEM_PROMPT
        for word in ("STAFF-ONLY INFORMATION", "offer to arrange a callback", "WBJEE", "GATE", "PGET", "scholarships"):
            self.assertIn(word, prompt)
        self.assertEqual(prompt.count("STAFF-ONLY INFORMATION"), 1)


if __name__ == "__main__":
    unittest.main()
