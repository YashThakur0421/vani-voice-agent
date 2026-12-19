import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.agent import clean_leak


class CleanLeakTests(unittest.TestCase):
    def test_the_label_from_the_real_call_is_removed(self):
        text = "_is_force_tool_use:false\nYes, campus visits are possible Monday through Friday."
        self.assertEqual(clean_leak(text), "Yes, campus visits are possible Monday through Friday.")

    def test_label_in_the_middle_or_with_true(self):
        self.assertEqual(clean_leak("Sure. _is_force_tool_use: true Which day?"), "Sure. Which day?")

    def test_normal_words_are_untouched(self):
        for text in ("BCA is a three year course.", "Call 9836544416, any weekday.", "Is it true: yes or no?", "The snake_case word is fine."):
            self.assertEqual(clean_leak(text), text)

    def test_a_reply_that_is_only_junk_becomes_empty(self):
        self.assertEqual(clean_leak("_is_force_tool_use:false"), "")


if __name__ == "__main__":
    unittest.main()
