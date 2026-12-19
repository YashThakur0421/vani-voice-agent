import unittest

from app.call import spoken, split_speech


class SpokenTests(unittest.TestCase):
    def test_no_pause_after_a_short_opening_word(self):
        self.assertEqual(spoken("Thanks, yes I can help."), "Thanks yes I can help.")
        self.assertEqual(spoken("Sure, the course is four years."), "Sure the course is four years.")

    def test_longer_openings_keep_their_comma(self):
        text = "For the CSE course, the duration is four years."
        self.assertEqual(spoken(text), text)

    def test_degree_names_have_no_dot(self):
        self.assertEqual(spoken("We offer B.Tech in CSE."), "We offer B Tech in CSE.")
        self.assertEqual(spoken("We offer B. Tech in CSE."), "We offer B Tech in CSE.")
        self.assertEqual(spoken("Also M.Tech and B.Sc courses."), "Also M Tech and B Sc courses.")
        self.assertEqual(spoken("Then Ph.D is possible."), "Then PhD is possible.")

    def test_normal_text_is_untouched(self):
        for text in ("Call us on 9836544416, any weekday.", "Is it BCA or MCA?", "Anything else?"):
            self.assertEqual(spoken(text), text)


class SplitTests(unittest.TestCase):
    def test_not_cut_after_b_dot(self):
        self.assertEqual(split_speech("We have B. Tech in CSE. Anything else?"),
                         ["We have B. Tech in CSE.", "Anything else?"])

    def test_not_cut_after_titles(self):
        self.assertEqual(split_speech("Please meet Dr. Sen. Thank you."), ["Please meet Dr. Sen.", "Thank you."])

    def test_normal_sentences_still_split(self):
        self.assertEqual(split_speech("It is free. Come on Monday. See you!"), ["It is free.", "Come on Monday.", "See you!"])

    def test_one_word_sentence_ending_in_a_letter_dot_is_joined_only_for_single_capitals(self):
        self.assertEqual(split_speech("Say yes. Then wait."), ["Say yes.", "Then wait."])


if __name__ == "__main__":
    unittest.main()
