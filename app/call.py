"""One live voice call over a WebSocket.

The browser sends microphone sound (16 kHz, 16-bit, mono) as binary messages. We find the
sentences with SpeechSegmenter, turn them into text, ask the brain, and send the answer back
as one mp3 per sentence. Text messages carry the small control signals.

Browser -> server   binary: sound            text: {"type": "playback_done"} or {"type": "hangup"}
Server -> browser   text:   {"type": "state", "state": "listening" | "thinking"}
                            {"type": "student", "text": ...}
                            {"type": "agent", "text": ..., "sentences": [...]}  then one binary mp3 per sentence
                            {"type": "ended"}   {"type": "error", "message": ...}
An empty binary message means "the voice failed for this sentence: speak it yourself".
"""
import asyncio
from datetime import datetime
import json
import re
import time

import numpy as np
from starlette.websockets import WebSocketDisconnect

from app.agent import GREETING, LLMError, run_turn
from app.dialogue import (GOODBYE, IDLE_GOODBYE, IDLE_LIMIT, NOT_HEARD, NOT_HEARD_AFTER, TROUBLE,
                          is_only_goodbye, is_real_speech, readback_pending, should_hang_up, silence_for, wants_to_end)
from app.limits import MAX_CALL_SECONDS, TIME_UP
from app import clock
from app.log import debug
from app.vad import SAMPLE_RATE, SpeechSegmenter, threshold_from
from app.voice import fetch_mp3, split_sentences, transcribe
from app.summary import save_summary

CALIBRATE_SAMPLES = SAMPLE_RATE // 2        # half a second of room noise before the greeting
MAX_FRAME_BYTES = 64 * 1024
MAX_TYPED = 300                             # the longest typed message we accept (characters)
MIN_TYPED_GAP = 0.8                         # seconds between two typed messages
PLAYBACK_TIMEOUT = 90                       # seconds we wait for the browser to finish playing


def now():
    return time.monotonic()                 # a function, so tests can replace the clock


VOICE_CACHE = {}          # sentence -> mp3, so lines she says often (the greeting, goodbyes) start instantly


class Call:
    last_typed = 0.0                        # when the last typed message was accepted

    def __init__(self, websocket):
        self.ws = websocket
        self.history = []
        self.session = {"ended": False}
        self.mode = "calibrating"           # calibrating -> busy -> listening -> busy -> listening ...
        self.room = []                      # sound collected while calibrating
        self.room_samples = 0
        self.segmenter = None
        self.threshold = None
        self.last_reply = GREETING
        self.last_real = now()              # when we last heard (or answered) a real person
        self.listen_since = now()
        self.turn_started = None            # when the student stopped talking (for the timing lines)
        self.not_heard_said = False
        self.playback_done = asyncio.Event()
        self.finished = asyncio.Event()
        self.started_at = clock.now()
        self.started_clock = now()
        self.tasks = set()

    # ---------- sending ----------

    async def send(self, message):
        try:
            await self.ws.send_text(json.dumps(message))
        except (WebSocketDisconnect, RuntimeError):
            self.finished.set()

    async def safe_mp3(self, sentence):
        """Her voice (Neerja). Fixed lines are remembered, and a failed try is repeated, so the browser's own voice is a last resort."""
        if sentence in VOICE_CACHE:
            return VOICE_CACHE[sentence]
        for attempt in range(3):
            try:
                began = time.time()
                data = await fetch_mp3(spoken(sentence))
                debug(f"(time) voice {time.time() - began:.1f} s for: {sentence[:30]}")
                if data:
                    VOICE_CACHE[sentence] = data
                    while len(VOICE_CACHE) > 80:
                        VOICE_CACHE.pop(next(iter(VOICE_CACHE)))
                    return data
            except Exception as error:
                debug(f"(tts) cloud voice failed (try {attempt + 1} of 3): {error}")
            await asyncio.sleep(0.2 * (attempt + 1))
        return b""

    async def say(self, text):
        """Send a spoken line, then wait until the browser says it finished playing."""
        print("Agent:", text)
        self.last_reply = text
        sentences = short_first(split_speech(text) or [text])
        self.playback_done.clear()
        await self.send({"type": "agent", "text": text, "sentences": sentences})
        fetches = [asyncio.create_task(self.safe_mp3(s)) for s in sentences]      # all fetched in parallel
        try:
            for number, fetch in enumerate(fetches):
                data = await fetch                                                # but sent in order
                if number == 0 and self.turn_started is not None:
                    debug(f"(time) total wait: {now() - self.turn_started:.1f} s from the end of your speech to her first sound")
                    self.turn_started = None
                try:
                    await self.ws.send_bytes(data)
                except (WebSocketDisconnect, RuntimeError):
                    self.finished.set()
                    return
            try:
                await asyncio.wait_for(self.playback_done.wait(), PLAYBACK_TIMEOUT)
            except asyncio.TimeoutError:
                debug("(call) the browser never said it finished playing")
        finally:
            for fetch in fetches:
                fetch.cancel()

    async def finish(self):
        await self.send({"type": "ended"})
        try:
            await self.ws.close()
        except (WebSocketDisconnect, RuntimeError):
            pass
        self.finished.set()

    async def resume(self, reset_idle=True):
        """Go back to listening after the agent finished speaking."""
        if now() - self.started_clock > MAX_CALL_SECONDS:          # the call has used its time
            await self.time_up()
            return
        if reset_idle:
            self.last_real = now()
        self.listen_since = now()
        self.segmenter = SpeechSegmenter(self.threshold, silence_seconds=silence_for(self.last_reply))
        self.mode = "listening"
        await self.send({"type": "state", "state": "listening"})

    # ---------- receiving ----------

    def spawn(self, coroutine):
        task = asyncio.create_task(self.guarded(coroutine))
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)

    async def guarded(self, coroutine):
        try:
            await coroutine
        except asyncio.CancelledError:
            raise
        except Exception as error:
            debug(f"(call) unexpected error: {error!r}")
            await self.send({"type": "error", "message": "Something went wrong. Please start a new call."})
            await self.finish()

    def on_audio(self, data):
        if self.mode == "busy" or len(data) % 2 or len(data) > MAX_FRAME_BYTES:
            return                                          # not listening right now, or not valid sound
        if now() - self.started_clock > MAX_CALL_SECONDS + 60:        # a call must never run on for ever
            self.mode = "busy"
            self.spawn(self.time_up())
            return
        samples = np.frombuffer(data, dtype="<i2")
        if self.mode == "calibrating":
            self.room.append(samples)
            self.room_samples += len(samples)
            if self.room_samples >= CALIBRATE_SAMPLES:
                self.threshold = threshold_from(np.concatenate(self.room))
                self.mode = "busy"
                self.spawn(self.greet())
            return
        utterance = self.segmenter.feed(samples)
        if utterance is not None:
            self.mode = "busy"
            self.spawn(self.handle_utterance(utterance))
            return
        if self.segmenter.started:
            return
        t = now()
        if t - self.last_real > IDLE_LIMIT:
            self.mode = "busy"
            self.spawn(self.hang_up_idle())
        elif not self.not_heard_said and t - self.listen_since > NOT_HEARD_AFTER:
            self.mode = "busy"
            self.not_heard_said = True
            self.spawn(self.ask_still_there())

    def on_text(self, text):
        try:
            message = json.loads(text)
        except ValueError:
            return
        kind = message.get("type") if isinstance(message, dict) else None
        if kind == "playback_done":
            self.playback_done.set()
        elif kind == "hangup":
            self.spawn(self.finish())
        elif kind == "text":
            self.accept_typed(message.get("text"))
        elif kind == "typing" and self.mode == "listening":
            self.last_real = self.listen_since = now()          # someone is typing: they are still there

    def accept_typed(self, text):
        """A message typed in the box. It is taken only while she is waiting for the student, one at a time, and not too fast."""
        if self.mode != "listening" or not isinstance(text, str):
            return
        text = " ".join(text.split())[:MAX_TYPED]
        if not text or now() - self.last_typed < MIN_TYPED_GAP:
            return
        self.last_typed = now()
        self.mode = "busy"                                  # the sound that was being heard is dropped; she answers the typed words
        self.spawn(self.handle_typed(text))

    # ---------- what happens in a call ----------

    async def greet(self):
        await self.say(GREETING)
        await self.resume()

    async def ask_still_there(self):
        await self.say(NOT_HEARD)
        await self.resume(reset_idle=False)

    async def time_up(self):
        await self.say(TIME_UP)
        await self.finish()

    async def hang_up_idle(self):
        await self.say(IDLE_GOODBYE)
        await self.finish()

    async def handle_utterance(self, audio):
        await self.send({"type": "state", "state": "thinking"})
        self.turn_started = now()
        try:
            text = (await asyncio.to_thread(transcribe, audio)).strip()
            debug(f"(time) speech to text {now() - self.turn_started:.1f} s")
        except Exception as error:
            debug(f"(stt) failed: {error!r}")
            text = ""
        if not is_real_speech(text):
            if not self.not_heard_said:
                self.not_heard_said = True
                await self.say(NOT_HEARD)
            await self.resume(reset_idle=False)
            return
        await self.handle_text(text)

    async def handle_typed(self, text):
        await self.send({"type": "state", "state": "thinking"})
        self.turn_started = now()
        await self.handle_text(text)

    async def handle_text(self, text):
        """What happens once we have the words, whether they were spoken or typed."""
        self.not_heard_said = False
        self.last_real = now()
        print("Student:", text)
        await self.send({"type": "student", "text": text})
        if is_only_goodbye(text) and not readback_pending(self.history):     # never skip an unanswered read-back
            await self.say(GOODBYE)
            await self.finish()
            return
        try:
            reply = await asyncio.to_thread(run_turn, self.history, text, self.session)
        except LLMError as error:
            debug(f"(brain) {error}")
            reply = TROUBLE
        except Exception as error:
            debug(f"(brain) unexpected: {error!r}")
            reply = TROUBLE
        await self.say(reply)
        if self.session["ended"] or should_hang_up(text, reply):       # the student said bye: hang up even if the brain forgot
            await self.finish()
        else:
            await self.resume()

    # ---------- the receive loop ----------

    async def run(self):
        await self.ws.accept()
        asyncio.create_task(asyncio.to_thread(warm_up_brain))      # while the greeting plays
        stop = asyncio.ensure_future(self.finished.wait())
        try:
            while True:
                receive = asyncio.ensure_future(self.ws.receive())
                await asyncio.wait({receive, stop}, return_when=asyncio.FIRST_COMPLETED)
                if not receive.done():
                    receive.cancel()
                    break
                message = receive.result()
                if message["type"] == "websocket.disconnect":
                    break
                if message.get("bytes") is not None:
                    self.on_audio(message["bytes"])
                elif message.get("text") is not None:
                    self.on_text(message["text"])
        finally:
            stop.cancel()
            for task in list(self.tasks):
                task.cancel()


def warm_up_brain():
    """Open the connection to Gemini while the greeting plays, so the first real question is not slower."""
    try:
        from app import agent
        agent._http.get("https://generativelanguage.googleapis.com/", timeout=(4, 4))
    except Exception:
        pass            # only a warm-up: a failure here changes nothing


def short_first(sentences):
    """Her voice takes longer for a longer sentence, and she cannot start before the first one is ready.
    So a long FIRST sentence is cut at its first comma that follows a letter (never inside a phone number)."""
    first = sentences[0]
    if len(first) < 45:
        return sentences
    for found in re.finditer(r"[A-Za-z], ", first):
        cut = found.end()
        if 14 <= cut <= len(first) - 14:
            return [first[:cut].strip(), first[cut:].strip()] + sentences[1:]
    return sentences


ABBREVIATIONS = ("Dr.", "Mr.", "Mrs.", "Ms.", "Prof.", "St.", "Sr.", "Jr.")
DEGREE_WORDS = "Tech|Sc|Com|Ed|Arch|Pharm|Des|Voc|Phil|Ed|A|E|B"


def split_speech(text):
    """Like split_sentences, but never cuts after 'B.' or 'Dr.' (that is not the end of a sentence)."""
    joined = []
    for part in split_sentences(text):
        if joined:
            last = joined[-1]
            lone_letter = len(last) >= 2 and last[-1] == "." and last[-2].isupper() and (len(last) == 2 or not last[-3].isalpha())
            if lone_letter or last.endswith(ABBREVIATIONS):
                joined[-1] = last + " " + part
                continue
        joined.append(part)
    return joined


def spoken(sentence):
    """The text sent to her voice. The screen keeps the original words; only the sound changes:
    'B.Tech' becomes 'B Tech' (no stop at the dot), and 'Thanks, yes' loses its comma (no pause)."""
    s = re.sub(r"\b(Ph)\.(D)\b", r"\1\2", sentence)
    s = re.sub(r"\b([A-Z])\.\s?(" + DEGREE_WORDS + r")\b\.?", r"\1 \2", s)
    s = re.sub(r"^([A-Za-z' ]{1,12}), ", r"\1 ", s)
    return s


async def record_call(started_at, seconds, history):
    """Write the call notes after hang-up. Never lets a problem here disturb the call."""
    try:
        await asyncio.to_thread(save_summary, started_at, seconds, history, GREETING)
    except Exception as error:
        debug(f"(summary) could not be saved: {error}")


async def run_call(websocket):
    session = Call(websocket)
    try:
        await session.run()
    finally:
        await record_call(session.started_at, now() - session.started_clock, session.history)
