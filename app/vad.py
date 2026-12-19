"""Hearing when a sentence starts and ends, fed with sound chunks as they arrive.

This is the same idea as listen() in voice.py, but push-style: the browser sends chunks, and
feed() hands back one finished sentence. It uses no audio libraries, so it is easy to test.
"""
from collections import deque

import numpy as np

SAMPLE_RATE = 16000
BLOCK_SECONDS = 0.03
BLOCK = int(SAMPLE_RATE * BLOCK_SECONDS)      # 480 samples = 30 milliseconds
QUIET_FLOOR = 300.0                           # never treat anything quieter than this as speech


def rms(block):
    """How loud a block is."""
    return float(np.sqrt(np.mean(block.astype(np.float32) ** 2)))


def threshold_from(room_noise):
    """From about half a second of room noise, work out how loud 'speech' has to be."""
    blocks = [room_noise[i:i + BLOCK] for i in range(0, len(room_noise) - BLOCK + 1, BLOCK)]
    if not blocks:
        return QUIET_FLOOR
    return max(QUIET_FLOOR, 3 * float(np.median([rms(b) for b in blocks])))


class SpeechSegmenter:
    def __init__(self, threshold, silence_seconds=0.9, max_seconds=15.0, preroll_blocks=10):
        self.threshold = threshold
        self.needed_quiet = int(silence_seconds / BLOCK_SECONDS)
        self.max_blocks = int(max_seconds / BLOCK_SECONDS)
        self.preroll_blocks = preroll_blocks
        self.reset()

    def reset(self):
        self.pending = np.zeros(0, dtype=np.int16)      # leftover samples that are not a full block yet
        self.preroll = deque(maxlen=self.preroll_blocks)
        self.captured = []
        self.started = False
        self.quiet = 0

    def feed(self, samples):
        """Give it any amount of 16 kHz int16 sound. Returns a finished sentence (int16 array) or None."""
        self.pending = np.concatenate([self.pending, samples.astype(np.int16)])
        while len(self.pending) >= BLOCK:
            block, self.pending = self.pending[:BLOCK], self.pending[BLOCK:]
            utterance = self._block(block)
            if utterance is not None:
                self.reset()
                return utterance
        return None

    def _block(self, block):
        loud = rms(block) > self.threshold
        if not self.started:
            if loud:
                self.started = True
                self.captured = list(self.preroll) + [block]     # keep the moment just before speech
                self.quiet = 0
            else:
                self.preroll.append(block)
            return None
        self.captured.append(block)
        self.quiet = 0 if loud else self.quiet + 1
        if self.quiet >= self.needed_quiet or len(self.captured) >= self.max_blocks:
            return np.concatenate(self.captured)
        return None
