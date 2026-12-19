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


def said_yes(text):
    words = words_of(text)
    if set(words) & NO_WORDS:
        return False
    return bool(set(words) & YES_WORDS) or "of course" in " ".join(words)


def readback_confirmed(history_before, user_text, name, phone):
    """True only if the agent's last message read this name and phone back, and the student said yes."""
    spoken = last_model_text(history_before)
    name_letters = letters_only(name)
    phone_digits = digits_only(phone)[-10:]
    if len(name_letters) < 2 or len(phone_digits) < 10:
        return False
    if name_letters not in letters_only(spoken):
        return False
    if phone_digits not in digits_only(spoken):
        return False
    return said_yes(user_text)
