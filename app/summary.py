"""After a call: a short summary and a conclusion, so anyone in the office can see what the call was about."""
import json
import os
import sqlite3
from datetime import datetime

import requests
from dotenv import load_dotenv

from app import db, tools
from app.log import debug

load_dotenv()
MODEL = "gemini-3.5-flash-lite"
URL = f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL}:generateContent"
MAX_TRANSCRIPT_CHARS = 6000

PROMPT = """You write call notes for a college admission office. Below is the transcript of one phone call between a caller and the college's voice assistant.
Write for a staff member who did not hear the call.

Reply with JSON only, with exactly these two fields:
"summary": 2 or 3 short plain sentences: what the caller wanted to know and what the assistant told them.
"conclusion": one sentence: how the call ended and what, if anything, staff should do next (for example call the person back).

Use only what is in the transcript. Do not invent fees, dates, numbers or promises. If the caller said very little, say so.

VERIFIED RESULTS are what the system really recorded during the call. Say that something was saved, booked or requested ONLY if it is listed there.
If the caller asked for a callback or a visit but it is not listed, say it was NOT recorded and that staff should follow up by hand. Never say "a callback was requested" just because the assistant offered one."""


def init_table():
    conn = db.connect(tools.DB_FILE)
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS call_summaries (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            started_at TEXT NOT NULL,
            seconds INTEGER NOT NULL,
            turns INTEGER NOT NULL,
            summary TEXT NOT NULL,
            conclusion TEXT NOT NULL,
            outcomes TEXT NOT NULL,
            transcript TEXT NOT NULL
        )
        """
    )
    conn.commit()
    conn.close()


def transcript_from(history, greeting):
    """[(speaker, text)] in order. Tool traffic is left out; only the words that were spoken."""
    lines = [("Assistant", greeting)]
    for message in history:
        parts = message.get("parts") or []
        text = " ".join(p.get("text", "") for p in parts if isinstance(p, dict) and p.get("text")).strip()
        if not text:
            continue
        lines.append(("Caller" if message.get("role") == "user" else "Assistant", text))
    return lines


def outcomes_from(history):
    """What the call actually achieved, read from the tools that succeeded (not from what anyone said)."""
    calls = {}
    found = []
    for message in history:
        for part in message.get("parts") or []:
            if not isinstance(part, dict):
                continue
            if "functionCall" in part:
                call = part["functionCall"]
                calls.setdefault(call.get("name"), []).append(call.get("args", {}))
            elif "functionResponse" in part:
                answer = part["functionResponse"]
                if (answer.get("response") or {}).get("ok"):
                    args = (calls.get(answer.get("name")) or [{}]).pop(0)
                    name = answer.get("name")
                    if name == "save_inquiry":
                        found.append(f"Saved details: {args.get('name', '')}, interested in {args.get('course', '')}".strip())
                    elif name == "request_callback":
                        found.append(f"Callback requested by {args.get('name', '')}: {args.get('reason', '')}".strip())
                    elif name == "book_visit":
                        found.append(f"Campus visit booked for {args.get('visit_date', '')} at {args.get('visit_time', '')}")
    return found


def plain_summary(lines, outcomes):
    """Used when the AI cannot be reached: the caller's own words, and the real outcomes."""
    caller = [text for who, text in lines if who == "Caller"]
    if not caller:
        return "The caller did not say anything the assistant could use.", "No action needed."
    first = caller[0] if len(caller[0]) <= 160 else caller[0][:157] + "..."
    summary = f"The caller spoke {len(caller)} time{'s' if len(caller) != 1 else ''}. They began with: “{first}”"
    conclusion = "; ".join(outcomes) + "." if outcomes else "Nothing was saved, so no follow-up is needed."
    return summary, conclusion


def ask_for_notes(lines, outcomes=()):
    key = os.getenv("GEMINI_API_KEY")
    if not key:
        raise RuntimeError("no API key")
    text = "\n".join(f"{who}: {words}" for who, words in lines)[-MAX_TRANSCRIPT_CHARS:]
    body = {
        "contents": [{"role": "user", "parts": [{"text": PROMPT + "\n\nVERIFIED RESULTS\n" + ("\n".join("- " + o for o in outcomes) or "- Nothing was saved, booked or requested.") + "\n\nTRANSCRIPT\n" + text}]}],
        "generationConfig": {"responseMimeType": "application/json", "temperature": 0.2},
    }
    last = None
    for attempt in range(2):
        try:
            response = requests.post(URL, headers={"x-goog-api-key": key}, json=body, timeout=20)
            if response.status_code != 200:
                raise RuntimeError(f"error {response.status_code}")
            parts = response.json()["candidates"][0]["content"]["parts"]
            data = json.loads("".join(p.get("text", "") for p in parts))
            summary, conclusion = str(data["summary"]).strip(), str(data["conclusion"]).strip()
            if summary and conclusion:
                return summary, conclusion
            raise RuntimeError("empty notes")
        except Exception as error:
            last = error
    raise RuntimeError(str(last))


def save_summary(started_at, seconds, history, greeting):
    """Called after hang-up. Returns the new row id, or None when the caller said nothing."""
    lines = transcript_from(history, greeting)
    turns = sum(1 for who, _ in lines if who == "Caller")
    if turns == 0:
        return None
    outcomes = outcomes_from(history)
    try:
        summary, conclusion = ask_for_notes(lines, outcomes)
    except Exception as error:
        debug(f"(summary) the AI could not write the notes ({error}); using a plain version")
        summary, conclusion = plain_summary(lines, outcomes)
    init_table()
    conn = db.connect(tools.DB_FILE)
    try:
        cursor = conn.execute(
            "INSERT INTO call_summaries (started_at, seconds, turns, summary, conclusion, outcomes, transcript) VALUES (?,?,?,?,?,?,?)",
            (started_at.isoformat(timespec="seconds"), int(seconds), turns, summary, conclusion,
             json.dumps(outcomes), json.dumps(lines)),
        )
        conn.commit()
        return cursor.lastrowid
    finally:
        conn.close()
