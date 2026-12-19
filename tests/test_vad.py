import sys
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.vad import SAMPLE_RATE, SpeechSegmenter, threshold_from

RNG = np.random.default_rng(1)


def quiet(seconds, level=40):
    return (RNG.standard_normal(int(seconds * SAMPLE_RATE)) * level).astype(np.int16)


def speech(seconds, level=3000):
    t = np.arange(int(seconds * SAMPLE_RATE)) / SAMPLE_RATE
    return (np.sin(2 * np.pi * 220 * t) * level + RNG.standard_normal(len(t)) * 200).astype(np.int16)


def feed_in_pieces(segmenter, sound, piece):
    """Feed the sound in chunks of `piece` samples; return every sentence that came out."""
    found = []
    for start in range(0, len(sound), piece):
        result = segmenter.feed(sound[start:start + piece])
        if result is not None:
            found.append(result)
    return found


class SegmenterTests(unittest.TestCase):
    def setUp(self):
        self.segmenter = SpeechSegmenter(threshold=300)

    def test_a_sentence_is_returned_when_it_ends(self):
        sound = np.concatenate([quiet(0.5), speech(1.0), quiet(1.5)])
        found = feed_in_pieces(self.segmenter, sound, 320)
        self.assertEqual(len(found), 1)
        seconds = len(found[0]) / SAMPLE_RATE
        self.assertTrue(1.2 < seconds < 2.4, seconds)
        self.assertGreater(int(np.abs(found[0]).max()), 2000)

    def test_silence_never_returns_anything(self):
        self.assertEqual(feed_in_pieces(self.segmenter, quiet(5.0), 480), [])

    def test_nothing_is_returned_while_the_student_is_still_talking(self):
        self.assertEqual(feed_in_pieces(self.segmenter, np.concatenate([quiet(0.3), speech(2.0)]), 480), [])

    def test_the_start_of_the_first_word_is_kept(self):
        found = feed_in_pieces(self.segmenter, np.concatenate([quiet(1.0), speech(0.5), quiet(1.5)]), 480)
        lead_in = len(found[0]) / SAMPLE_RATE - 0.5 - 0.9        # what is left is the quiet before speech
        self.assertTrue(0.2 < lead_in <= 0.35, lead_in)       # about 0.3 s of quiet before the first word

    def test_the_size_of_the_chunks_makes_no_difference(self):
        sound = np.concatenate([quiet(0.5), speech(1.0), quiet(1.5)])
        lengths = set()
        for piece in (160, 480, 777, 4096):
            found = feed_in_pieces(SpeechSegmenter(threshold=300), sound, piece)
            self.assertEqual(len(found), 1, piece)
            lengths.add(len(found[0]) // 480)           # whole 30 ms blocks
        self.assertEqual(len(lengths), 1, lengths)

    def test_a_very_short_word_is_still_caught(self):
        found = feed_in_pieces(self.segmenter, np.concatenate([quiet(0.5), speech(0.2), quiet(1.5)]), 480)
        self.assertEqual(len(found), 1)

    def test_it_is_ready_for_the_next_sentence(self):
        sound = np.concatenate([quiet(0.5), speech(0.8), quiet(1.2), speech(0.8), quiet(1.2)])
        self.assertEqual(len(feed_in_pieces(self.segmenter, sound, 480)), 2)

    def test_a_pause_shorter_than_the_limit_does_not_split_a_sentence(self):
        sound = np.concatenate([quiet(0.3), speech(0.6), quiet(0.5), speech(0.6), quiet(1.5)])
        self.assertEqual(len(feed_in_pieces(self.segmenter, sound, 480)), 1)

    def test_a_long_speech_is_cut_at_the_maximum(self):
        segmenter = SpeechSegmenter(threshold=300, max_seconds=3.0)
        found = feed_in_pieces(segmenter, np.concatenate([quiet(0.2), speech(8.0)]), 480)
        self.assertGreaterEqual(len(found), 1)
        self.assertLessEqual(len(found[0]) / SAMPLE_RATE, 3.1)

    def test_a_longer_pause_setting_waits_longer(self):
        slow = SpeechSegmenter(threshold=300, silence_seconds=1.6)
        sound = np.concatenate([quiet(0.3), speech(0.6), quiet(1.2), speech(0.6), quiet(2.0)])
        self.assertEqual(len(feed_in_pieces(slow, sound, 480)), 1)     # the 1.2 s gap is bridged


class ThresholdTests(unittest.TestCase):
    def test_a_quiet_room_uses_the_floor(self):
        self.assertEqual(threshold_from(quiet(0.5, level=50)), 300.0)

    def test_a_noisy_room_raises_the_bar(self):
        self.assertGreater(threshold_from(quiet(0.5, level=400)), 1000.0)

    def test_too_little_sound_uses_the_floor(self):
        self.assertEqual(threshold_from(np.zeros(100, dtype=np.int16)), 300.0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
