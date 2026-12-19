import os

# Debug lines like "(rag)", "(tool)", "(time)", "(tts)" are shown unless VOICE_DEBUG=0.
DEBUG = os.getenv("VOICE_DEBUG", "1") != "0"


def debug(*args):
    if DEBUG:
        print(*args)
