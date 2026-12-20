import unittest

from app.confirm import fix_readback, readback_confirmed

SAID = ["Yeah, my number is 8017053368."]
GARBLED = ("Just to confirm, your name is Yash Thakur and your phone number is "
           "8 0 1 7, 0 5 3, 3 3 6 8. Is that correct?")


class ReadbackFixTests(unittest.TestCase):
    def test_wrong_digits_are_repaired(self):
        fixed = fix_readback(GARBLED, SAID)
        self.assertIn("8 0 1 7 0, 5 3 3 6 8", fixed)

    def test_repaired_text_passes_the_gate(self):
        fixed = fix_readback(GARBLED, SAID)
        history = [{"role": "model", "parts": [{"text": fixed}]}]
        self.assertTrue(readback_confirmed(history, "yes", "Yash Thakur", "8017053368"))

    def test_garbled_text_fails_the_gate_before_the_fix(self):
        history = [{"role": "model", "parts": [{"text": GARBLED}]}]
        self.assertFalse(readback_confirmed(history, "yes", "Yash Thakur", "8017053368"))

    def test_right_digits_stay_the_same(self):
        text = "Your phone number is 8 0 1 7 0, 5 3 3 6 8. Is that correct?"
        self.assertEqual(fix_readback(text, SAID), text)

    def test_college_phone_is_not_touched(self):
        text = "You can call +91 9836544416 or email the office."
        self.assertEqual(fix_readback(text, SAID), text)

    def test_nothing_changes_without_a_phone_from_the_student(self):
        self.assertEqual(fix_readback(GARBLED, ["hello"]), GARBLED)


if __name__ == "__main__":
    unittest.main()
