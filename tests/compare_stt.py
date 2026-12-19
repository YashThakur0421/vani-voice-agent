r"""Compare speech-to-text options on YOUR voice.

Record 5 samples:        .venv\Scripts\python.exe -m tests.compare_stt
Re-test saved samples:   .venv\Scripts\python.exe -m tests.compare_stt --reuse
"""
import base64
import sys
import time
import wave

import numpy as np
import requests
from faster_whisper import WhisperModel

from app import agent
from app.voice import ROOT, VOCAB, listen, measure_ambient, save_wav

SAMPLES = ROOT / "data" / "stt_samples"
SENTENCE = "My name is Yash Thakur."
EXPECTED = ["yash", "thakur"]        # words a correct transcript must contain
TRIES = 5
GEMINI_PROMPT = (
    "Transcribe this audio exactly. The speaker has an Indian accent and is talking to a "
    "college admission office. Use common Indian spellings for names. "
    "Reply with the transcript only."
)


def record_samples():
    SAMPLES.mkdir(parents=True, exist_ok=True)
    threshold = measure_ambient()
    paths = []
    for n in range(1, TRIES + 1):
        input(f"\n[{n}/{TRIES}] Press Enter, wait a moment, then say: {SENTENCE}  ")
        audio = listen(threshold, silence_seconds=1.0, wait_seconds=6)
        if audio is None:
            print("(heard nothing, skipped)")
            continue
        path = SAMPLES / f"name_{n}.wav"
        save_wav(audio, path)
        paths.append(path)
    return paths


def read_wav(path):
    with wave.open(str(path), "rb") as f:
        return np.frombuffer(f.readframes(f.getnframes()), dtype=np.int16)


def whisper_text(model, audio):
    samples = audio.astype(np.float32) / 32768.0
    segments, _ = model.transcribe(samples, language="en", beam_size=1, initial_prompt=VOCAB)
    return " ".join(s.text.strip() for s in segments).strip()


def gemini_text(path):
    data = base64.b64encode(path.read_bytes()).decode()
    body = {"contents": [{"role": "user", "parts": [
        {"text": GEMINI_PROMPT},
        {"inline_data": {"mime_type": "audio/wav", "data": data}},
    ]}]}
    r = requests.post(agent.URL, headers={"x-goog-api-key": agent.api_key}, json=body, timeout=60)
    if r.status_code != 200:
        return f"(error {r.status_code}: {r.text[:150]})"
    parts = r.json()["candidates"][0]["content"].get("parts", [])
    return "".join(p.get("text", "") for p in parts).strip()


def hits(text):
    return sum(word in text.lower() for word in EXPECTED)


def main():
    if "--reuse" in sys.argv:
        paths = sorted(SAMPLES.glob("name_*.wav"))
    else:
        paths = record_samples()
    if not paths:
        print("No samples to test.")
        return

    print("\nLoading speech models (small.en is downloaded the first time, about 0.5 GB)...")
    whisper_models = {
        "base.en": WhisperModel("base.en", device="cpu", compute_type="int8"),
        "small.en": WhisperModel("small.en", device="cpu", compute_type="int8"),
    }
    engines = list(whisper_models) + ["gemini"]
    score = {name: 0 for name in engines}
    seconds = {name: 0.0 for name in engines}

    for path in paths:
        print(f"\n--- {path.name} ---")
        audio = read_wav(path)
        for name in engines:
            started = time.time()
            if name == "gemini":
                text = gemini_text(path)
            else:
                text = whisper_text(whisper_models[name], audio)
            took = time.time() - started
            score[name] += hits(text)
            seconds[name] += took
            print(f"{name:9} {took:4.1f} s  {text}")

    full = len(paths) * len(EXPECTED)
    print("\n=== SUMMARY (name words correct, average time) ===")
    for name in engines:
        print(f"{name:9} {score[name]}/{full} words   {seconds[name] / len(paths):.1f} s per sample")


if __name__ == "__main__":
    main()
