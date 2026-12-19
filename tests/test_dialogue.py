import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.dialogue import is_only_goodbye, readback_pending, is_real_speech, silence_for, wants_to_end


class DialogueTests(unittest.TestCase):
    def test_goodbyes_are_recognised(self):
        for text in ["Bye!", "bye bye", "Bye-bye.", "Goodbye", "No, that's all from my side. Thank you.",
                     "That is all I needed", "nothing else, thanks", "okay bye"]:
            with self.subTest(text=text):
                self.assertTrue(wants_to_end(text))

    def test_ordinary_sentences_do_not_end_the_call(self):
        for text in ["Tell me about the BCA course", "thank you", "Thank you so much", "What about the bypass road?",
                     "Yes", "8017053367"]:
            with self.subTest(text=text):
                self.assertFalse(wants_to_end(text))

    def test_a_pure_farewell_can_hang_up_at_once(self):
        for text in ["Bye!", "bye bye", "okay bye", "No, that's all. Thank you, bye.", "Thank you so much, goodbye",
                     "ok we will talk later bye"]:
            with self.subTest(text=text):
                self.assertTrue(is_only_goodbye(text))

    def test_a_farewell_with_other_content_must_go_to_the_brain(self):
        for text in ["Yes, it's correct. Bye.", "Bye, my number is 8017053367", "ok bye what about fees",
                     "Yes that's right, thank you, bye"]:
            with self.subTest(text=text):
                self.assertTrue(wants_to_end(text))
                self.assertFalse(is_only_goodbye(text))

    def test_short_answers_and_numbers_count_as_speech(self):
        for text in ["Yes", "No", "Yash", "8017053367", "Thank you", "Bye!"]:
            with self.subTest(text=text):
                self.assertTrue(is_real_speech(text))

    def test_nothing_or_a_lone_you_is_not_speech(self):
        for text in ["", "   ", "you", "You.", "..."]:
            with self.subTest(text=text):
                self.assertFalse(is_real_speech(text))

    def test_longer_pause_when_a_number_was_asked_for(self):
        self.assertEqual(silence_for("Could you please share your 10 digit mobile number?"), 1.6)
        self.assertEqual(silence_for("Great choice! We offer BCA."), 0.9)

    def test_a_read_back_waiting_for_yes_is_detected(self):
        asking = [{"role": "model", "parts": [{"text": "Just to confirm, your name is Yash Thakur and your number is 8 0 1 7, 0 5 3, 3 6 7. Is that correct?"}]}]
        saved = asking + [{"role": "model", "parts": [{"text": "I have requested a callback for you."}]}]
        self.assertTrue(readback_pending(asking))
        self.assertFalse(readback_pending(saved))
        self.assertFalse(readback_pending([]))


if __name__ == "__main__":
    unittest.main(verbosity=2)
