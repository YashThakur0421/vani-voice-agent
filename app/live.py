import time

from app.agent import run_turn
from app.dialogue import GOODBYE, IDLE_GOODBYE, IDLE_LIMIT, NOT_HEARD, is_only_goodbye, is_real_speech, readback_pending, silence_for, wants_to_end
from app.log import debug
from app.rag import build_index
from app.tools import init_db
from app.voice import ROOT, SAMPLE_RATE, get_model, listen, measure_ambient, save_wav, speak_edge, transcribe

GREETING = "Hello, this is the admission assistant of Techno Main Salt Lake. How can I help you?"


def save_dropped(audio):
    """Keep a clip that was loud enough to capture but gave no text, so we can listen to it later."""
    folder = ROOT / "data" / "dropped"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{time.strftime('%H%M%S')}.wav"
    save_wav(audio, path)
    debug(f"(dropped) {len(audio) / SAMPLE_RATE:.1f} s clip gave no text; saved as {path.name}")


def say(text):
    print("Agent:", text)
    speak_edge(text)


def main():
    init_db()
    build_index()
    get_model()          # load the speech model now, not in the middle of the call
    history = []
    session = {"ended": False}      # the brain sets ended=True when the student wants to finish
    complained = False

    threshold = measure_ambient()      # measure the room once, before anyone speaks
    debug(f"(room noise threshold {threshold:.0f})")
    say(GREETING)
    last_reply = GREETING
    last_real = time.time()
    try:
        while True:
            if time.time() - last_real > IDLE_LIMIT:
                say(IDLE_GOODBYE)
                break
            audio = listen(threshold, silence_seconds=silence_for(last_reply), wait_seconds=6)
            t_heard = time.time()
            text = transcribe(audio) if audio is not None else ""
            t_text = time.time()
            if audio is not None and not text:
                save_dropped(audio)
            if text and is_only_goodbye(text) and not readback_pending(history):        # check this FIRST, so a lone "Bye!" works
                print("Student:", text)
                say(GOODBYE)
                break
            if not is_real_speech(text):
                if text:
                    debug("(ignored)", text)
                if not complained:
                    say(NOT_HEARD)
                    complained = True
                continue
            complained = False
            last_real = time.time()
            print("Student:", text)
            reply = run_turn(history, text, session)
            t_reply = time.time()
            debug(f"(time) speech-to-text {t_text - t_heard:.1f} s | brain {t_reply - t_text:.1f} s")
            say(reply)
            last_reply = reply
            if session["ended"] or wants_to_end(text):
                break
            last_real = time.time()      # the agent's own talking time is not the student's silence
    except KeyboardInterrupt:
        print("\n(call ended)")


if __name__ == "__main__":
    main()
