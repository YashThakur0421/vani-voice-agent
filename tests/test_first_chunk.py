import unittest

from app.call import short_first


class ShortFirstTests(unittest.TestCase):
    def test_short_sentences_are_left_alone(self):
        self.assertEqual(short_first(["Thank you, Yash."]), ["Thank you, Yash."])
        self.assertEqual(short_first(["BCA is a three year course.", "Anything else?"]),
                         ["BCA is a three year course.", "Anything else?"])

    def test_long_first_sentence_is_cut_at_the_first_comma(self):
        out = short_first(["Before we can request a campus visit, I will save your details.", "Is that correct?"])
        self.assertEqual(out, ["Before we can request a campus visit,", "I will save your details.", "Is that correct?"])

    def test_phone_digit_groups_are_never_cut(self):
        text = "Your phone number is 8 0 1 7, 0 5 3, 3 6 9 and that is what I have."
        self.assertEqual(short_first([text]), [text])

    def test_no_tiny_pieces(self):
        text = "Yes, that is a very long sentence without any other comma in it at all."
        self.assertEqual(short_first([text]), [text])

    def test_nothing_is_lost(self):
        text = "Just to confirm, your name is Yash Thakur and your phone number is 8 0 1 7, 0 5 3, 3 6 9."
        out = short_first([text])
        self.assertEqual(" ".join(out), text)


if __name__ == "__main__":
    unittest.main()
