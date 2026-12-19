import sys
import unittest
import wave
import io
from pathlib import Path
from unittest import mock

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import voice


class TranscribeTests(unittest.TestCase):
    audio = np.zeros(1600, dtype=np.int16)

    def test_wav_bytes_is_a_valid_16khz_mono_wav(self):
        data = voice.wav_bytes(np.arange(1600, dtype=np.int16))
        with wave.open(io.BytesIO(data), "rb") as f:
            self.assertEqual(f.getframerate(), 16000)
            self.assertEqual(f.getnchannels(), 1)
            self.assertEqual(f.getsampwidth(), 2)
            self.assertEqual(f.getnframes(), 1600)

    def test_gemini_text_is_used_when_it_works(self):
        with mock.patch.object(voice, "transcribe_gemini", return_value="My name is Yash Thakur."), \
             mock.patch.object(voice, "transcribe_whisper") as whisper:
            self.assertEqual(voice.transcribe(self.audio), "My name is Yash Thakur.")
            whisper.assert_not_called()

    def test_no_speech_marker_becomes_empty_text(self):
        with mock.patch.object(voice, "transcribe_gemini", return_value="NO_SPEECH"):
            self.assertEqual(voice.transcribe(self.audio), "")

    def test_offline_model_is_the_backup_when_gemini_fails(self):
        with mock.patch.object(voice, "transcribe_gemini", side_effect=RuntimeError("error 503")), \
             mock.patch.object(voice, "transcribe_whisper", return_value="backup text"):
            self.assertEqual(voice.transcribe(self.audio), "backup text")


if __name__ == "__main__":
    unittest.main(verbosity=2)
