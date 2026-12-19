import asyncio
import base64
import io
import queue
import re
import threading
import time
import wave
from collections import deque
from pathlib import Path

import edge_tts
import numpy as np
import requests

from app.log import debug


class _Lazy:
    """Imports a library only when it is first used. Online (Vercel) the offline ones are not installed."""

    def __init__(self, name):
        self._name = name

    def __getattr__(self, attr):
        import importlib
        return getattr(importlib.import_module(self._name), attr)


av = _Lazy("av")
sd = _Lazy("sounddevice")


def WhisperModel(*args, **kwargs):
    from faster_whisper import WhisperModel as real
    return real(*args, **kwargs)


class PiperVoice:
    @staticmethod
    def load(path):
        from piper_tts import PiperVoice as real
        return real.load(path)


def SynthesisConfig(**kwargs):
    from piper_tts import SynthesisConfig as real
    return real(**kwargs)

ROOT = Path(__file__).resolve().parent.parent

SAMPLE_RATE = 16000   # Whisper expects 16,000 samples per second
EDGE_VOICE = "en-IN-NeerjaExpressiveNeural"   # main voice (cloud, Indian English)
EDGE_RATE = 24000                             # sample rate of the edge-tts audio
VOICE_NAME = "en_GB-alba-medium"              # offline Piper voice, used as a fallback

VOCAB = (
    "A phone call to the admission office of Techno Main Salt Lake college in Kolkata. "
    "Courses: BCA, MCA, B.Tech, M.Tech, CSE, IT, ECE, AICTE, MAKAUT, hostel, fees, campus visit."
)

_model = None
_voice = None


# ---------- listening ----------

def get_model():
    global _model
    if _model is None:
        _model = WhisperModel("base.en", device="cpu", compute_type="int8")
    return _model


def record(seconds):
    print(f"Recording {seconds} seconds... speak now")
    audio = sd.rec(int(seconds * SAMPLE_RATE), samplerate=SAMPLE_RATE, channels=1, dtype="int16")
    sd.wait()
    return audio[:, 0]          # one flat list of 16-bit numbers


def save_wav(audio, path):
    with wave.open(str(path), "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)       # 2 bytes = 16-bit audio
        f.setframerate(SAMPLE_RATE)
        f.writeframes(audio.tobytes())


BLOCK_SECONDS = 0.03
BLOCK = int(SAMPLE_RATE * BLOCK_SECONDS)     # 480 samples = 30 milliseconds


def rms(block):
    return float(np.sqrt(np.mean(block.astype(np.float32) ** 2)))   # "how loud"


def measure_ambient():
    """Listen to half a second of room noise and return a loudness threshold."""
    with sd.InputStream(samplerate=SAMPLE_RATE, channels=1, dtype="int16", blocksize=BLOCK) as stream:
        ambient = [rms(stream.read(BLOCK)[0][:, 0]) for _ in range(17)]
    return max(300.0, 3 * float(np.median(ambient)))


def listen(threshold=None, max_seconds=15, silence_seconds=0.9, wait_seconds=8):
    if threshold is None:
        threshold = measure_ambient()
    needed_quiet = int(silence_seconds / BLOCK_SECONDS)
    preroll = deque(maxlen=10)        # keeps the last 0.3 s before speech begins
    captured = []
    started = False
    quiet = 0
    with sd.InputStream(samplerate=SAMPLE_RATE, channels=1, dtype="int16", blocksize=BLOCK) as stream:
        debug(f"Listening... (threshold {threshold:.0f})")
        for i in range(int(max_seconds / BLOCK_SECONDS)):
            block = stream.read(BLOCK)[0][:, 0].copy()
            loud = rms(block) > threshold
            if not started:
                if loud:
                    started = True
                    captured.extend(preroll)
                    captured.append(block)
                    quiet = 0
                else:
                    preroll.append(block)
                    if i * BLOCK_SECONDS > wait_seconds:
                        return None            # nobody spoke
            else:
                captured.append(block)
                quiet = 0 if loud else quiet + 1
                if quiet >= needed_quiet:
                    break                      # they stopped talking
    if not started:
        return None
    return np.concatenate(captured)


STT_TIMEOUT = 8            # seconds to wait for Gemini before using the offline model
USE_GEMINI_STT = True      # False = always use the offline Whisper model

GEMINI_STT_PROMPT = (
    "Transcribe this audio exactly. The speaker has an Indian accent and is talking to a "
    "college admission office. Use common Indian spellings for names. Words that may appear: "
    "BCA, MCA, B.Tech, M.Tech, CSE, IT, ECE, AICTE, MAKAUT, hostel, fees, campus visit. "
    "Reply with the transcript only. If there is no clear speech, reply with exactly NO_SPEECH."
)


def wav_bytes(audio):
    """Pack 16-bit sound numbers into the bytes of a .wav file, in memory."""
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(SAMPLE_RATE)
        f.writeframes(audio.tobytes())
    return buffer.getvalue()


def transcribe_gemini(audio):
    from app import agent        # reuse the brain's URL and API key (imported here to avoid loading it early)
    data = base64.b64encode(wav_bytes(audio)).decode()
    body = {"contents": [{"role": "user", "parts": [
        {"text": GEMINI_STT_PROMPT},
        {"inline_data": {"mime_type": "audio/wav", "data": data}},
    ]}]}
    started = time.time()
    response = agent.post_hedged(body, (4, STT_TIMEOUT), level="")
    if response.status_code != 200:
        raise RuntimeError(f"error {response.status_code} after {time.time() - started:.1f} s")
    parts = response.json()["candidates"][0]["content"].get("parts", [])
    return "".join(p.get("text", "") for p in parts).strip()


def transcribe_whisper(audio):
    samples = audio.astype(np.float32) / 32768.0    # numbers between -1 and 1
    segments, info = get_model().transcribe(
        samples, language="en", beam_size=1, initial_prompt=VOCAB
    )
    return " ".join(segment.text.strip() for segment in segments).strip()


def transcribe(audio):
    if USE_GEMINI_STT:
        try:
            text = transcribe_gemini(audio)
            return "" if text.strip() == "NO_SPEECH" else text
        except Exception as e:
            debug(f"(stt) Gemini failed ({e}); using the offline model")
    return transcribe_whisper(audio)


# ---------- speaking: offline Piper (fallback) ----------

def get_voice():
    global _voice
    if _voice is None:
        _voice = PiperVoice.load(ROOT / "voices" / f"{VOICE_NAME}.onnx")
    return _voice


def speak(text, speed=1.0):
    config = SynthesisConfig(length_scale=1.0 / speed)
    started = time.time()
    first = True
    for chunk in get_voice().synthesize(text, config):
        if first:
            debug(f"(tts) first audio ready after {time.time() - started:.2f} s")
            first = False
        sd.play(chunk.audio_float_array, chunk.sample_rate)
        sd.wait()


# ---------- speaking: edge-tts (main voice) ----------

def mp3_to_array(data):
    """Turn mp3 bytes into a float32 numpy array that sounddevice can play."""
    container = av.open(io.BytesIO(data))
    resampler = av.AudioResampler(format="flt", layout="mono", rate=EDGE_RATE)
    parts = []
    for frame in container.decode(audio=0):
        for out in resampler.resample(frame):
            parts.append(out.to_ndarray().reshape(-1))
    for out in resampler.resample(None):          # flush the last buffered samples
        parts.append(out.to_ndarray().reshape(-1))
    container.close()
    if not parts:
        return None
    return np.concatenate(parts)


async def fetch_mp3(text):
    mp3 = b""
    async for item in edge_tts.Communicate(text, EDGE_VOICE).stream():
        if item["type"] == "audio":
            mp3 += item["data"]
    return mp3


def split_sentences(text):
    """Cut a reply into sentences, so the first one can be spoken right away."""
    parts = re.split(r"(?<=[.!?])\s+|\n+", text.strip())
    return [p.strip() for p in parts if p.strip()]


def fetch_audio(sentence):
    """Ask the cloud voice for one sentence. Returns sound numbers, or None if it failed."""
    try:
        mp3 = asyncio.run(fetch_mp3(sentence))
        return mp3_to_array(mp3) if mp3 else None
    except Exception as e:
        debug(f"(tts) cloud voice failed: {e}")
        return None


def speak_edge(text):
    sentences = split_sentences(text)
    ready = queue.Queue()

    def producer():
        # runs in the background: fetches sentence 2, 3... while sentence 1 is playing
        for sentence in sentences:
            ready.put((sentence, fetch_audio(sentence)))
        ready.put(None)

    started = time.time()
    threading.Thread(target=producer, daemon=True).start()
    first = True
    while True:
        item = ready.get()
        if item is None:
            break
        sentence, audio = item
        if first:
            debug(f"(tts) first audio ready after {time.time() - started:.2f} s")
            first = False
        if audio is None:
            speak(sentence)               # offline backup voice for this sentence
        else:
            sd.play(audio, EDGE_RATE)
            sd.wait()


if __name__ == "__main__":
    get_model()
    for _ in range(3):
        audio = listen()
        if audio is None:
            print("(heard nothing)\n")
            continue
        print(f"Captured {len(audio) / SAMPLE_RATE:.1f} seconds of audio")
        started = time.time()
        print("Heard:", transcribe(audio))
        print(f"Transcribing took {time.time() - started:.1f} seconds\n")