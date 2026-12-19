import re

EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
PHONE = re.compile(r"\+?\d[\d -]{7,}\d")


def _digits(text):
    return re.sub(r"\D", "", text)


def _phone_keys(text):
    keys = set()
    for match in PHONE.findall(text):
        digits = _digits(match)
        if len(digits) >= 10:
            keys.add(digits[-10:])
    return keys


def build_allowed(*texts):
    corpus = " ".join(texts)
    emails = {email.lower() for email in EMAIL.findall(corpus)}
    return emails, _phone_keys(corpus)


def unknown_contacts(reply, allowed, student_text=""):
    emails, phones = allowed
    extra_emails, extra_phones = build_allowed(student_text)
    emails = emails | extra_emails
    phones = phones | extra_phones
    bad = [email for email in EMAIL.findall(reply) if email.lower() not in emails]
    for match in PHONE.findall(reply):
        digits = _digits(match)
        if len(digits) >= 10 and digits[-10:] not in phones:
            bad.append(match.strip())
    return bad

def digits_only(text):
    return re.sub(r"\D", "", text)


def phone_was_said(phone, student_text):
    """True only if the 10 digits of this phone number appear in what the student said."""
    wanted = digits_only(phone)[-10:]
    return len(wanted) == 10 and wanted in digits_only(student_text)