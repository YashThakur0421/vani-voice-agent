"""Rules of the conversation that do not depend on where the sound comes from (laptop or browser)."""
import re

from app.confirm import digits_only, last_model_text

NOT_HEARD = "Sorry, I didn't catch that. Are you still there?"
GOODBYE = "Thank you for calling. Goodbye!"
IDLE_GOODBYE = "I have not heard anything, so I will end the call now. Please call again whenever you like. Goodbye!"
TROUBLE = "Sorry, I am having a problem right now. Could you please say that again?"

IDLE_LIMIT = 20          # seconds without real speech before we hang up
NOT_HEARD_AFTER = 9      # seconds of silence before asking "are you still there?"
JUNK = {"you", "no speech", "silence", "background noise", "music", "noise", "inaudible", "applause", "laughter", "thank you for watching"}           # a lone "you" is what the offline Whisper model imagines in silence
GOODBYE_WORDS = {"bye", "goodbye"}
GOODBYE_PHRASES = ("that's all", "that is all", "nothing else")


def words_of(text):
    return re.findall(r"[a-z0-9']+", text.lower().replace("’", "'"))


def wants_to_end(text):
    words = words_of(text)
    joined = " ".join(words)
    return bool(GOODBYE_WORDS & set(words)) or any(phrase in joined for phrase in GOODBYE_PHRASES)


# Words that can appear in a pure farewell. If anything else is said ("yes, it's correct, bye"),
# the brain must still read it: the student may be answering a question or giving details.
FAREWELL_WORDS = {
    "bye", "goodbye", "ok", "okay", "alright", "fine", "great", "cool", "so", "then", "now", "please", "sir", "madam",
    "no", "nope", "thanks", "thank", "you", "very", "much", "that", "that's", "is", "all", "nothing", "else",
    "have", "a", "nice", "good", "day", "take", "care", "see", "later", "we", "will", "talk", "hang", "up",
    "the", "call", "cut", "it", "i", "am", "done",
}


def is_only_goodbye(text):
    """True when the whole sentence is just a farewell, so we can hang up without asking the brain."""
    words = words_of(text)
    return wants_to_end(text) and all(word in FAREWELL_WORDS for word in words)


def readback_pending(history):
    """True when the agent's last words read a phone number back and are waiting for the student's yes."""
    return len(digits_only(last_model_text(history))) >= 10


def is_real_speech(text):
    stripped = text.strip()
    if stripped[:1] in "[(" and stripped[-1:] in "])":       # "[silence]", "(background noise)": a note, not speech
        return False
    words = words_of(text)
    return bool(words) and " ".join(words) not in JUNK


CONTINUE_WORDS = {"but", "wait", "also", "more", "another", "what", "what's", "how", "how's", "when", "where",
                  "why", "which", "who", "tell", "can", "could", "however", "actually", "hold"}


def asks_for_more(text):
    """True if the student said goodbye but is clearly still asking or adding something."""
    return "?" in text or bool(CONTINUE_WORDS & set(words_of(text)))


def should_hang_up(text, reply):
    """Hang up after her answer only if the student said goodbye, asked for nothing more, and her answer is not a read-back (a phone number waiting for a yes)."""
    return wants_to_end(text) and not asks_for_more(text) and len(digits_only(reply)) < 10


def silence_for(last_reply):
    """How long a pause means 'finished'. Longer when we just asked for a phone number."""
    return 1.6 if "number" in last_reply.lower() else 0.9
