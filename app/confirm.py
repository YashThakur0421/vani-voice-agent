"""The read-back gate: details are saved only after the agent read them back and the student said yes."""
import re

YES_WORDS = {"yes", "yeah", "yep", "yup", "correct", "right", "sure", "ok", "okay",
             "exactly", "confirmed", "absolutely"}
NO_WORDS = {"no", "nope", "not", "wrong", "incorrect", "different", "differently", "change",
            "dont", "don't", "isnt", "isn't"}

CONFIRM_ERROR = (
    "Not saved yet. First read BOTH the student's name and the phone number back to them "
    "and ask if that is correct. Save only after the student says yes. "
    "If the student corrected anything, read the corrected details back again."
)


def letters_only(text):
    return re.sub(r"[^a-z]", "", str(text).lower())


def digits_only(text):
    return re.sub(r"\D", "", str(text))


def words_of(text):
    return re.findall(r"[a-z']+", str(text).lower().replace("’", "'"))


def last_model_text(history):
    """The words of the agent's most recent spoken message (tool calls have no words)."""
    for message in reversed(history):
        if message.get("role") == "model":
            text = "".join(part.get("text", "") for part in message.get("parts", []))
            if text.strip():
                return text
    return ""


HEDGE_WORDS = {"think", "maybe", "wait", "hold", "hmm", "but", "however", "perhaps", "actually"}
HARMLESS_NO = ("no problem", "no worries", "no issue")      # these start with "no" but mean yes


def said_yes(text):
    joined = " ".join(words_of(text))
    for phrase in HARMLESS_NO:
        joined = joined.replace(phrase, "")
    words = joined.split()
    if len(words) > 14:                       # a long speech is not a clear yes
        return False
    if set(words) & NO_WORDS or set(words) & HEDGE_WORDS:
        return False
    return bool(set(words) & YES_WORDS) or "of course" in joined


def readback_confirmed(history_before, user_text, name, phone):
    """True only if the agent's last message read this name and phone back, and the student said yes."""
    spoken = last_model_text(history_before)
    name_letters = letters_only(name)
    phone_digits = digits_only(phone)[-10:]
    if len(name_letters) < 2 or len(phone_digits) < 10:
        return False
    spoken_words = set(words_of(spoken))
    name_words = words_of(name)
    if not name_words or not all(word in spoken_words for word in name_words):    # whole words: "Yash" must not match "Yashika"
        return False
    if phone_digits not in digits_only(spoken):
        return False
    return said_yes(user_text)


PHONE_RUN = re.compile(r"\d(?:[\s,.\-]*\d){8,12}")


def fix_readback(text, student_messages):
    """If the AI read the student's phone number back with a wrong digit, put the right digits in.

    The right number is the last 10 digits the student said. Other numbers (such as the college
    phone) are left alone, because they do not look like the student's number.
    """
    expected = ""
    for said in reversed(student_messages):
        digits = digits_only(said)
        if len(digits) >= 10:
            expected = digits[-10:]
            break
    if not expected:
        return text

    def repair(match):
        digits = digits_only(match.group(0))
        if digits == expected:
            return match.group(0)
        if digits[:4] != expected[:4] and digits[-4:] != expected[-4:]:
            return match.group(0)
        return " ".join(expected[:5]) + ", " + " ".join(expected[5:])

    return PHONE_RUN.sub(repair, text)
