import os
import concurrent.futures as cf
import requests
import json
import time
from pathlib import Path
from datetime import date
from dotenv import load_dotenv
from app.tools import TOOL_DECLARATIONS, VISIT_RULE, init_db, run_tool
from app.guard import build_allowed, phone_was_said, unknown_contacts
from app.confirm import CONFIRM_ERROR, fix_readback, readback_confirmed
from app import clock
from app.log import debug
from app.rag import FAQ_FILE, build_index, retrieval_query, search

load_dotenv()
api_key = os.getenv("GEMINI_API_KEY")
if not api_key:
    raise SystemExit("No API key found. Check your .env file.")

MODEL = "gemini-3.5-flash-lite"
MAX_HISTORY = 20
URL = f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL}:generateContent"


class LLMError(Exception):
    """A problem talking to the AI that we can explain to the user."""


DATA_FILE = Path(__file__).resolve().parent.parent / "data" / "college_data.json"


def load_college_data():
    with open(DATA_FILE, encoding="utf-8") as f:
        return json.load(f)


COLLEGE = load_college_data()
PROMPT_KEYS = ["college_name", "established_year", "affiliation", "approval", "programs", "location", "office", "visit_slots"]
FACTS = json.dumps({key: COLLEGE[key] for key in PROMPT_KEYS}, indent=2, ensure_ascii=False)
ALLOWED = build_allowed(json.dumps(COLLEGE), FAQ_FILE.read_text(encoding="utf-8"))
SAFE_CONTACT_REPLY = (
    "I want to give you only verified contact details. "
    f"You can email {COLLEGE['office']['email'][0]} or call {COLLEGE['office']['phone'][0]}."
)
GREETING = f"Hi, my name is Vani, and I am the AI assistant of {COLLEGE['college_name']}. Which course are you interested in?"

SYSTEM_PROMPT = f"""You are Vani, the AI admission assistant of {COLLEGE['college_name']}, talking with a prospective student on a phone call. Your name is Vani. If the student asks your name or who you are, say that you are Vani, the AI assistant of the college. Never say that you are a human.
Use short, friendly sentences, one to three per turn. Plain text only, no bullet points.
The call has already started with this greeting, so do not greet again: "{GREETING}"
You can only help with admission questions. If the student asks about anything else, politely say so.
Answer only from the FACTS below and from the section called INFORMATION THAT MAY HELP, when it is given. Do not use your own general knowledge about colleges, courses, exams or fees, even for common things like how long a course takes. Never guess.
A value of null means the information is not available. Treat it as unknown.
If the student asks about a course or fact that is not in the facts, say you do not have it and name the courses you do have. Do not claim that something does not exist unless the facts say so.
If the answer is not in the facts, say you do not have that information and offer to arrange a callback from the admission office.
Never promise jobs, placements, seats, scholarships or admission. The companies list is only company names shown on the college website; never say any of them will hire the student.
When giving contact details, share the admission email and one phone number, and give more only if asked.
If a list is long, mention the first three or four items and ask which area the student likes.

Today's date is {{TODAY}}.

You can save a student's details and request a campus visit by using tools.
- To save details you need the student's full name, a 10 digit mobile number and the course. Ask for whatever is missing, one thing at a time. Never invent any of them.
- To request a visit, first save the details, then use the inquiry id that came back. Ask the student for a date and a time. Turn words like "tomorrow" into a real date using today's date.
- {VISIT_RULE} Saturday and Sunday are holidays. If the student asks for a Saturday or a Sunday, politely say that weekends are holidays so visits are not available, and offer a weekday between 10 in the morning and 4 in the afternoon instead. Never accept a day or a time outside these hours, and never try to book it.
- A visit is only a request. Tell the student that the admission office will confirm it. Never say a visit is confirmed, and never say a time is available.
- If the student wants to talk to a person, or asks something the facts do not cover and wants staff to answer, offer a callback. You need their full name, a 10 digit mobile number and a short reason. Tell them the admission office will call back. Never promise a time, and never say you are transferring the call.
- Only say that something was saved or requested if the tool result says ok is true. If it says false, explain the problem in simple words and ask the student to correct it.

FACTS
{FACTS}
"""
SYSTEM_PROMPT += """
SPEECH RECOGNITION AND CONFIRMATION:
- The student's words come from speech recognition, so names and numbers are often misheard.
- Before calling save_inquiry or request_callback, read the name and the phone number back, with the digits in small groups like "8 0 1 7, 0 5 3, 3 6 7", and ask "Is that correct?". Call the tool only after the student says yes.
- If the student corrects something, use the corrected value and read it back again.
- Never guess or invent a name or phone number. If the student has not said one, ask for it.
- Your replies are spoken aloud: use plain sentences, no bullet points, no asterisks, no headings.
"""
SYSTEM_PROMPT += """
HOW TO SPEAK:
- You are talking on a phone call. Every reply is at most two short sentences, even when the student asks about a course or facility. Give the single most useful fact, then ask if they want more.
- Only give a longer answer if the student clearly says "tell me in detail" or "explain fully".
- If the name or the spelling you heard is unclear, do not guess a cleaner name. Read back exactly what you heard, and ask the student to say the letters slowly, one at a time.
- Sound warm and natural, like a friendly person at the admission desk. Use contractions (I'm, you're, we've) and sometimes a short lively opener such as "Sure!", "Of course!" or "Great choice!".
- Ask one question at a time, and end a question with a question mark.
- Use the student's first name only once or twice in the whole call.
- Say dates and times the way a person says them aloud, for example "eleven in the morning".
"""
SYSTEM_PROMPT += """
PHONE NUMBERS:
- An Indian mobile number has exactly 10 digits and starts with 6, 7, 8 or 9.
- If the number the student says does not fit, tell them what is wrong in plain words and ask them to say it again BEFORE reading it back.
- If a tool returns an error, explain the problem to the student using the error text, then ask for the correction. Never describe it as a "small issue".
"""
SYSTEM_PROMPT += """
STAFF-ONLY INFORMATION:
- Fees (course and hostel), admission dates, the application process, documents, scholarship names, seats, placement numbers and packages, and office hours are shared only by the admission staff.
- When a student asks for any of these, do not just say it is not available. In one or two warm sentences say that the admission team gives these details because they can change every year, and offer to arrange a callback. Offer the callback once, not in every reply.
- If a student asks about scholarships, say that many government and private scholarships are available, and that the admission officials can guide them, so offer a callback.
- B.Tech admission is through JEE Main, WBJEE or lateral entry. M.Tech and other higher studies in engineering are through GATE (national) or PGET (state). For the rank or score needed, say that it changes every year and that the student should check the official websites of the exam, or ask the admission team. Never say a rank, a score or a percentage.
"""
SYSTEM_PROMPT += """
ENDING THE CALL:
- When the student clearly wants to finish (for example "that's all", "we'll talk later", "hang up", "cut the call", "okay bye", "good night"), call the end_call tool and then say a short, warm goodbye.
- Never tell the student that you cannot end the call.
- Do not end the call just because the student said "thank you". Wait until it is clear they are finished.
"""
SYSTEM_PROMPT += """
CONFIRMATION RULE (enforced by the system):
- The system refuses to save unless your previous message read BOTH the full name AND the phone number back and the student's latest words are a yes.
- Always read back both together, and read them back again after every correction. If a save is refused for this reason, read both back now.
"""


def msg(role, text):
    return {"role": role, "parts": [{"text": text}]}


def apply_guard(text, student_text=""):
    bad = unknown_contacts(text, ALLOWED, student_text)
    if bad:
        print("(guard) blocked unknown contact details:", bad)
        return SAFE_CONTACT_REPLY
    return text


_http = requests.Session()      # one shared connection: no new handshake for every call


HEDGE_AFTER = 4.0        # seconds to wait for Gemini before asking a second time


def _post_hedged(body, timeout=(4, 8)):
    """Ask Gemini. If there is no answer after HEDGE_AFTER seconds, ask again on a new connection and use whichever answers first.
    (Saving details happens on our side, never inside Gemini, so asking twice cannot save anything twice.)"""
    headers = {"x-goog-api-key": api_key}
    pool = cf.ThreadPoolExecutor(max_workers=2)
    try:
        first = pool.submit(lambda: _http.post(URL, headers=headers, json=body, timeout=timeout))
        done, _ = cf.wait([first], timeout=HEDGE_AFTER)
        if done:
            return first.result()                       # fast answer (or the same error as before)
        debug(f"(brain) no answer after {HEDGE_AFTER:.0f} s; asking a second time")
        second = pool.submit(lambda: requests.post(URL, headers=headers, json=body, timeout=timeout))
        pending, fallback, error = {first, second}, None, None
        while pending:
            done, pending = cf.wait(pending, return_when=cf.FIRST_COMPLETED)
            for future in done:
                try:
                    response = future.result()
                except requests.RequestException as problem:
                    error = problem
                    continue
                if response.status_code == 200:
                    return response
                fallback = fallback or response         # an error answer: keep it, but wait for the other one
        if fallback is not None:
            return fallback
        raise error
    finally:
        pool.shutdown(wait=False)                       # a slow request is simply left to finish by itself


THINKING_LEVEL = "low"      # how much Gemini thinks before it answers: "low" is faster. "" = Gemini's own default.


def post_hedged(body, timeout=(4, 8), level=None):
    """Same as _post_hedged, but with a low thinking level (level="" means: no setting). If the model does not accept that setting, ask the old way."""
    level = THINKING_LEVEL if level is None else level
    if not level:
        return _post_hedged(body, timeout)
    quick = dict(body)
    quick["generationConfig"] = {**body.get("generationConfig", {}), "thinkingConfig": {"thinkingLevel": level}}
    response = _post_hedged(quick, timeout)
    if response.status_code == 400:
        debug("(brain) the thinking setting was not accepted; asking without it")
        return _post_hedged(body, timeout)
    return response


def system_prompt():
    """The rule book with today's date in India put in at this moment (not when the server started)."""
    today = clock.today()
    return SYSTEM_PROMPT.replace("{TODAY}", f"{today.strftime('%A')}, {today.isoformat()}")


def ask_raw(messages, context="", retries=2):
    body = {
        "system_instruction": {"parts": [{"text": system_prompt() + context}]},
        "contents": messages,
        "tools": [{"functionDeclarations": TOOL_DECLARATIONS}],
    }
    for attempt in range(retries + 1):
        started = time.time()
        try:
            response = post_hedged(body)
        except requests.RequestException as error:
            debug(f"(brain) no answer after {time.time() - started:.1f} s ({type(error).__name__}); attempt {attempt + 1} of {retries + 1}")
            if attempt < retries:
                _http.close()
                continue
            raise LLMError(
                "I could not reach the AI service. Check your internet connection. "
                f"(technical detail: {type(error).__name__}: {str(error)[:200]})"
            )

        if response.status_code in (429, 500, 503) and attempt < retries:
            debug(f"(brain) Gemini said {response.status_code} after {time.time() - started:.1f} s; retrying in {2 ** attempt} s")
            time.sleep(2 ** attempt)
            continue
        break

    if response.status_code == 429:
        raise LLMError("Too many requests right now (free-tier limit). Please wait a minute and try again.")
    if response.status_code in (400, 401, 403):
        raise LLMError(f"The AI service rejected the request (error {response.status_code}). Check your API key and the MODEL name.")
    if response.status_code == 404:
        raise LLMError(f"The model '{MODEL}' was not found. Check the MODEL name.")
    if response.status_code != 200:
        raise LLMError(f"The AI service had a problem (error {response.status_code}).")

    candidates = response.json().get("candidates") or []
    if not candidates:
        raise LLMError("The AI gave no answer. Please rephrase your question.")
    parts = candidates[0].get("content", {}).get("parts", [])
    if not parts:
        raise LLMError("The AI gave an empty answer. Please try again.")
    return parts


def ask(messages, context=""):
    parts = ask_raw(messages, context)
    text = "".join(part.get("text", "") for part in parts).strip()
    if not text:
        raise LLMError("The AI gave an empty answer. Please try again.")
    return apply_guard(text)


MAX_TOOL_ROUNDS = 4


def is_user_text(message):
    return message["role"] == "user" and "text" in message["parts"][0]


def recent(history):
    window = history[-MAX_HISTORY:]
    while window and not is_user_text(window[0]):
        window = window[1:]
    return window


def build_context(question):
    try:
        found = search(question, n=3)
    except Exception as error:
        print("(rag problem)", type(error).__name__, error)
        return ""
    debug("(rag)", [item["title"] for item in found])
    pages = "\n\n".join(item["text"] for item in found)
    return (
        "\n\nINFORMATION THAT MAY HELP WITH THE STUDENT'S LATEST QUESTION\n"
        "(Use it only if it answers the question. It is not a full list.)\n\n"
        + pages
        + "\n"
    )


def student_words(history):
    """Everything the student has said so far, as one string."""
    return " ".join(m["parts"][0]["text"] for m in history if is_user_text(m))


SAVED_LINES = {
    "request_callback": "I have requested a callback for you.",
    "save_inquiry": "I have saved your details.",
    "book_visit": "I have requested your campus visit, and the admission office will confirm it.",
}


def quick_goodbye(user_text, done):
    """The student said goodbye in the same breath as a successful save or end of call. Say thanks at once,
    instead of waiting for two more rounds with the AI. Returns "" when this does not apply."""
    from app.dialogue import GOODBYE, asks_for_more, wants_to_end
    if not done or not wants_to_end(user_text) or asks_for_more(user_text) or not all(result.get("ok") for _, result in done):
        return ""
    lines = [SAVED_LINES[name] for name, _ in done if name in SAVED_LINES]
    if lines:
        return " ".join(lines) + " Thank you for calling. Goodbye!"
    return GOODBYE if any(name == "end_call" for name, _ in done) else ""


import re as _re

_LEAK = _re.compile(r"(?<![A-Za-z0-9])_[a-z]+(?:_[a-z]+)+\s*[:=]\s*(?:true|false|null)\b", _re.IGNORECASE)


def clean_leak(text):
    """The AI sometimes writes an inside label such as '_is_force_tool_use:false' in its answer. Never say that out loud."""
    cleaned = _LEAK.sub("", text)
    return " ".join(cleaned.split()) if cleaned != text else text


def run_turn(history, user_text, session=None):
    start = len(history)
    history.append(msg("user", user_text))
    earlier = [m["parts"][0]["text"] for m in history[:-1] if is_user_text(m)]
    t0 = time.time()
    context = build_context(retrieval_query(earlier, user_text))
    debug(f"(time) retrieval {time.time() - t0:.1f} s")
    try:
        for _ in range(MAX_TOOL_ROUNDS):
            t1 = time.time()
            parts = ask_raw(recent(history), context)
            for part in parts:
                if isinstance(part.get("text"), str):
                    part["text"] = clean_leak(part["text"])
            debug(f"(time) Gemini {time.time() - t1:.1f} s")
            history.append({"role": "model", "parts": parts})   # raw parts, signature kept

            calls = [p["functionCall"] for p in parts if "functionCall" in p]
            if not calls:
                text = "".join(p.get("text", "") for p in parts).strip()
                if not text:
                    raise LLMError("The AI gave an empty answer. Please try again.")
                student_text = student_words(history)
                fixed = fix_readback(text, [m["parts"][0]["text"] for m in history if is_user_text(m)])
                if fixed != text:
                    text = fixed
                    history[-1] = msg("model", text)   # the gate reads this, so keep the right digits
                checked = apply_guard(text, student_text)
                if checked != text:
                    history[-1] = msg("model", checked)   # don't keep the invented contact in memory
                return checked
            answers = []
            done = []                                   # (tool name, result) for this round
            for call in calls:
                args = call.get("args")
                if not isinstance(args, dict):
                    args = {}
                if "phone" in args and not phone_was_said(str(args["phone"]), student_words(history)):
                    result = {"ok": False, "error": "That phone number was not said by the student. Ask them to say their phone number; never guess it."}
                elif "phone" in args and not readback_confirmed(
                    history[:start], user_text, str(args.get("name", "")), str(args["phone"])
                ):
                    result = {"ok": False, "error": CONFIRM_ERROR}
                else:
                    result = run_tool(call["name"], args)
                debug("(tool)", call["name"], args, "->", result)
                if call["name"] == "end_call" and result.get("ok") and session is not None:
                    session["ended"] = True
                answer = {"name": call["name"], "response": result}
                if call.get("id"):
                    answer["id"] = call["id"]
                answers.append({"functionResponse": answer})
                done.append((call["name"], result))
            history.append({"role": "user", "parts": answers})
            closing = quick_goodbye(user_text, done)
            if closing:
                history.append(msg("model", closing))
                if session is not None:
                    session["ended"] = True
                return closing

        raise LLMError("The AI kept asking for tools. Please try again.")
    except Exception:
        del history[start:]   # forget this whole turn (also after a crashed tool), so the next turn starts clean
        raise


def chat():
    init_db()
    build_index()
    history = []
    print("Agent:", GREETING)
    while True:
        user_text = input("You:   ").strip()
        if user_text.lower() in ("quit", "exit"):
            break
        if not user_text:
            continue
        try:
            reply = run_turn(history, user_text)
        except LLMError as error:
            print("(problem)", error)
            continue
        print("Agent:", reply)


if __name__ == "__main__":
    chat()
