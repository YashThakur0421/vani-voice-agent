"""A small keyword search for the FAQ (BM25). It needs no libraries and no model download.

Used online (Vercel), where ChromaDB is too heavy. On your PC ChromaDB is still used.
"""
import math
import re
from collections import Counter

STOP = set("""a an the is are was were do does did you your i me my we our it its of to in on at for and or can could
how what which who whom when where there any have has had tell about please will would be am with get want know
this that these those if so as by from not no yes like give""".split())

# words people say -> words the FAQ uses
SYNONYMS = {
    "ac": ["hostel", "rooms"], "room": ["hostel"], "rooms": ["hostel"], "stay": ["hostel"], "accommodation": ["hostel"],
    "dorm": ["hostel"], "dormitory": ["hostel"], "boarding": ["hostel"], "lodging": ["hostel"], "mess": ["hostel"],
    "company": ["placement", "companies"], "companies": ["placement", "companies"], "recruit": ["placement", "recruiters"],
    "recruitment": ["placement", "recruiters"], "job": ["placement"], "jobs": ["placement"], "package": ["placement"],
    "salary": ["placement"], "placed": ["placement"], "hire": ["placement"], "hiring": ["placement"],
    "address": ["located", "location", "office", "kolkata", "sector"], "where": ["located", "location"], "reach": ["office", "location", "contact"],
    "directions": ["location", "office"], "route": ["location"], "map": ["location"], "located": ["location"],
    "phone": ["contact", "helpline", "numbers"], "number": ["contact", "helpline", "numbers"],
    "email": ["contact", "email", "address"], "mail": ["contact", "email"], "whatsapp": ["contact"],
    "helpline": ["contact"], "call": ["contact", "helpline"], "contact": ["helpline", "email"],
    "fee": ["fees", "available"], "cost": ["fees", "available"], "tuition": ["fees", "available"],
    "price": ["fees", "available"], "charges": ["fees", "available"], "payment": ["fees", "available"],
    "deadline": ["deadlines", "available"], "date": ["deadlines", "available"], "documents": ["available"],
    "eligibility": ["eligibility", "available"], "cutoff": ["available"], "seats": ["available"],
    "festival": ["anakhronos", "cultural"], "fest": ["anakhronos", "cultural"], "concert": ["anakhronos", "cultural"],
    "music": ["cultural"], "dance": ["cultural"], "club": ["cultural", "clubs"], "clubs": ["cultural"],
    "teacher": ["faculty"], "teachers": ["faculty"], "professor": ["faculty"], "professors": ["faculty"],
    "lecturer": ["faculty"], "staff": ["faculty"], "teach": ["faculty"], "teaches": ["faculty"],
    "sport": ["sports"], "cricket": ["sports"], "badminton": ["sports"], "football": ["sports"], "play": ["sports"],
    "lab": ["laboratories"], "labs": ["laboratories"], "books": ["library"], "reading": ["library"], "wifi": ["library", "internet"],
    "cse": ["engineering", "departments"], "ece": ["engineering", "departments"], "it": ["engineering", "departments"],
    "mechanical": ["engineering", "departments"], "civil": ["engineering", "departments"], "branch": ["engineering", "departments"],
    "branches": ["engineering", "departments"], "btech": ["engineering", "departments"], "department": ["engineering", "departments"],
    "course": ["engineering", "bca", "mca"], "courses": ["engineering", "bca", "mca"], "program": ["engineering", "bca", "mca"],
    "programs": ["engineering", "bca", "mca"], "programme": ["engineering", "bca", "mca"], "study": ["engineering", "bca", "mca"],
    "internship": ["internships"], "classroom": ["smart", "classrooms"], "class": ["classrooms"],
    "scholarship": ["scholarships"], "entrance": ["jee", "wbjee", "gate", "pget"], "exam": ["jee", "wbjee", "gate", "pget"],
    "rank": ["jee", "wbjee"], "lateral": ["lateral"], "mtech": ["gate", "pget"],
}


def stem(word):
    if len(word) > 4 and word.endswith("ies"):
        return word[:-3] + "y"
    for end in ("ing", "ed", "es", "s"):
        if len(word) > len(end) + 2 and word.endswith(end):
            return word[: -len(end)]
    return word


def words(text):
    return re.findall(r"[a-z0-9]+", text.lower())


def tokens(text):
    return [stem(w) for w in words(text) if w not in STOP]


def query_terms(question):
    raw = [w for w in words(question) if w not in STOP]
    terms = [stem(w) for w in raw]
    for w in raw:
        terms += [stem(x) for x in SYNONYMS.get(w, [])]
    return terms


def rank(chunks, question, n=3, k1=1.4, b=0.75):
    """chunks: dicts with id, title, text. Returns the best n as {id, title, text, distance} (small distance = close)."""
    docs = []
    for chunk in chunks:
        docs.append(Counter(tokens(chunk["title"]) * 3 + tokens(chunk["text"])))     # the title counts extra
    lengths = [sum(d.values()) for d in docs]
    average = (sum(lengths) / len(lengths)) if lengths else 1
    total = len(docs)
    scores = []
    for index, doc in enumerate(docs):
        score = 0.0
        for term in set(query_terms(question)):
            frequency = doc.get(term, 0)
            if not frequency:
                continue
            holders = sum(1 for d in docs if term in d)
            idf = math.log(1 + (total - holders + 0.5) / (holders + 0.5))
            score += idf * frequency * (k1 + 1) / (frequency + k1 * (1 - b + b * lengths[index] / average))
        scores.append(score)
    order = sorted(range(total), key=lambda i: (-scores[i], i))[:n]
    return [{"id": chunks[i]["id"], "title": chunks[i]["title"], "text": chunks[i]["text"],
             "distance": 1.0 / (1.0 + scores[i])} for i in order]
