import unittest

from app.agent import GREETING, SYSTEM_PROMPT


class NameTests(unittest.TestCase):
    def test_greeting_says_her_name(self):
        self.assertTrue(GREETING.startswith("Hi, my name is Vani"))
        self.assertIn("AI assistant", GREETING)

    def test_prompt_knows_her_name(self):
        self.assertIn("You are Vani", SYSTEM_PROMPT)


if __name__ == "__main__":
    unittest.main()
