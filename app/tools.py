import re
import sqlite3
from datetime import date, datetime, time, timedelta
from pathlib import Path

from app import clock, db

DB_FILE = Path(__file__).resolve().parent.parent / "data" / "inquiries.db"

# When campus visits can be requested: Monday to Friday, from 10 am until 4 pm. Saturday and Sunday are holidays.
VISIT_DAYS = (0, 1, 2, 3, 4)                  # Monday = 0 ... Friday = 4
VISIT_OPENS, VISIT_CLOSES = time(10, 0), time(16, 0)
VISIT_RULE = "Campus visits can be requested Monday to Friday, between 10 am and 4 pm."


def init_db():
    conn = db.connect(DB_FILE)
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS inquiries (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            phone TEXT NOT NULL,
            course TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS visit_requests (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            inquiry_id INTEGER NOT NULL REFERENCES inquiries(id),
            visit_date TEXT NOT NULL,
            visit_time TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending',
            created_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS callbacks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            phone TEXT NOT NULL,
            reason TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending',
            created_at TEXT NOT NULL
        )
        """
    )
    conn.commit()
    conn.close()


def valid_name(name):
    """A real-looking name: 2 to 80 characters, letters with spaces, dots, apostrophes or hyphens. No digits."""
    name = str(name).strip()
    if not 2 <= len(name) <= 80:
        return False
    if sum(ch.isalpha() for ch in name) < 2:
        return False
    return all(ch.isalpha() or ch in " .'-" for ch in name)


def clean_phone(phone):
    digits = re.sub(r"\D", "", str(phone))
    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    elif len(digits) == 11 and digits.startswith("0"):        # 09876543210: the usual way to write it in India
        digits = digits[1:]
    if len(digits) != 10 or digits[0] not in "6789":
        return None
    return digits


RECENT_MINUTES = 30      # the same phone number within this time is treated as the same call


def recent_cutoff():
    """Rows created before this moment are too old to be 'the same call'."""
    return (clock.now() - timedelta(minutes=RECENT_MINUTES)).isoformat(timespec="seconds")


def save_inquiry(name, phone, course):
    name, course = str(name).strip(), str(course).strip()[:80]
    digits = clean_phone(phone)

    if not valid_name(name):
        return {"ok": False, "error": "Please give the student's full name."}
    if digits is None:
        return {"ok": False, "error": "The phone number must be a 10-digit Indian mobile number that starts with 6, 7, 8 or 9."}
    if not course:
        return {"ok": False, "error": "Please say which course the student is interested in."}

    conn = db.connect(DB_FILE)
    existing = conn.execute(
        "SELECT id FROM inquiries WHERE phone = ? AND created_at >= ? ORDER BY id DESC LIMIT 1",
        (digits, recent_cutoff()),
    ).fetchone()
    if existing:                      # a correction during the same call: keep one row, one id
        conn.execute("UPDATE inquiries SET name = ?, course = ? WHERE id = ?", (name, course, existing[0]))
        conn.commit()
        conn.close()
        return {"ok": True, "inquiry_id": existing[0], "updated": True}
    cursor = conn.execute(
        "INSERT INTO inquiries (name, phone, course, created_at) VALUES (?, ?, ?, ?)",
        (name, digits, course, clock.now().isoformat(timespec="seconds")),
    )
    conn.commit()
    inquiry_id = cursor.lastrowid
    conn.close()
    return {"ok": True, "inquiry_id": inquiry_id}


def book_visit(inquiry_id, visit_date, visit_time):
    try:
        inquiry_id = int(inquiry_id)
    except (TypeError, ValueError):
        return {"ok": False, "error": "inquiry_id must be a number."}

    try:
        day = datetime.strptime(visit_date, "%Y-%m-%d").date()
    except ValueError:
        return {"ok": False, "error": "The date must look like 2026-12-15 (year-month-day)."}
    try:
        at = datetime.strptime(visit_time, "%H:%M").time()
    except ValueError:
        return {"ok": False, "error": "The time must look like 11:00 (24 hour clock)."}

    today = clock.today()
    if day < today:
        return {"ok": False, "error": "That date has already passed."}
    if day > today + timedelta(days=60):
        return {"ok": False, "error": "Visits can be requested up to 60 days ahead."}
    if day.weekday() not in VISIT_DAYS:
        return {"ok": False, "error": f"{day.strftime('%A')} is a holiday. The college is closed on Saturday and Sunday, so a visit is not available that day. {VISIT_RULE}"}
    if not (VISIT_OPENS <= at < VISIT_CLOSES):
        return {"ok": False, "error": f"That time is outside visiting hours. {VISIT_RULE} Please choose a time before 4 pm."}
    if day == today and at <= clock.now().time():
        return {"ok": False, "error": "That time has already passed today. Please choose a later time or another day."}

    conn = db.connect(DB_FILE)
    exists = conn.execute("SELECT 1 FROM inquiries WHERE id = ?", (inquiry_id,)).fetchone()
    if exists is None:
        conn.close()
        return {"ok": False, "error": "No saved inquiry with that id. Save the student's details first."}
    cursor = conn.execute(
        "INSERT INTO visit_requests (inquiry_id, visit_date, visit_time, created_at) VALUES (?, ?, ?, ?)",
        (inquiry_id, visit_date, visit_time, clock.now().isoformat(timespec="seconds")),
    )
    conn.commit()
    request_id = cursor.lastrowid
    conn.close()
    return {"ok": True, "request_id": request_id, "status": "pending"}


def request_callback(name, phone, reason):
    name, reason = str(name).strip(), str(reason).strip()[:300]
    digits = clean_phone(phone)

    if not valid_name(name):
        return {"ok": False, "error": "Please give the student's full name."}
    if digits is None:
        return {"ok": False, "error": "The phone number must be a 10-digit Indian mobile number that starts with 6, 7, 8 or 9."}
    if not reason:
        return {"ok": False, "error": "Please say briefly what the student wants to talk about."}

    conn = db.connect(DB_FILE)
    existing = conn.execute(
        "SELECT id FROM callbacks WHERE phone = ? AND status = 'pending' AND created_at >= ? "
        "ORDER BY id DESC LIMIT 1",
        (digits, recent_cutoff()),
    ).fetchone()
    if existing:                      # a correction during the same call: keep one row
        conn.execute("UPDATE callbacks SET name = ?, reason = ? WHERE id = ?", (name, reason, existing[0]))
        conn.commit()
        conn.close()
        return {"ok": True, "callback_id": existing[0], "status": "pending", "updated": True}
    cursor = conn.execute(
        "INSERT INTO callbacks (name, phone, reason, created_at) VALUES (?, ?, ?, ?)",
        (name, digits, reason, clock.now().isoformat(timespec="seconds")),
    )
    conn.commit()
    callback_id = cursor.lastrowid
    conn.close()
    return {"ok": True, "callback_id": callback_id, "status": "pending"}


def list_inquiries():
    conn = db.connect(DB_FILE)
    rows = conn.execute(
        "SELECT id, name, phone, course, created_at FROM inquiries ORDER BY id"
    ).fetchall()
    conn.close()
    return rows


def list_visit_requests():
    conn = db.connect(DB_FILE)
    rows = conn.execute(
        """
        SELECT v.id, i.name, i.phone, v.visit_date, v.visit_time, v.status
        FROM visit_requests v JOIN inquiries i ON i.id = v.inquiry_id
        ORDER BY v.id
        """
    ).fetchall()
    conn.close()
    return rows


def list_callbacks():
    conn = db.connect(DB_FILE)
    rows = conn.execute(
        "SELECT id, name, phone, reason, status FROM callbacks ORDER BY id"
    ).fetchall()
    conn.close()
    return rows


# ---- the registry: must come AFTER the functions it points to ----

TOOLS = {
    "save_inquiry": save_inquiry,
    "book_visit": book_visit,
    "request_callback": request_callback,
}

TOOL_DECLARATIONS = [
    {
        "name": "save_inquiry",
        "description": (
            "Save a prospective student's contact details so the admission office can follow up. "
            "Call this only after the student has given their name, a 10 digit mobile number "
            "and the course they are interested in. Returns an inquiry_id."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "name": {"type": "STRING", "description": "Student's full name"},
                "phone": {"type": "STRING", "description": "10 digit Indian mobile number"},
                "course": {"type": "STRING", "description": "Course the student is interested in, e.g. BCA"},
            },
            "required": ["name", "phone", "course"],
        },
    },
    {
        "name": "book_visit",
        "description": (
            "Request a campus visit for a student whose details were already saved with save_inquiry. "
            "This creates a PENDING request; the admission office confirms it later. "
            "Use the inquiry_id returned by save_inquiry."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "inquiry_id": {"type": "INTEGER", "description": "The id returned by save_inquiry"},
                "visit_date": {"type": "STRING", "description": "Date as YYYY-MM-DD"},
                "visit_time": {"type": "STRING", "description": "Time as HH:MM, 24 hour clock"},
            },
            "required": ["inquiry_id", "visit_date", "visit_time"],
        },
    },
    {
        "name": "request_callback",
        "description": (
            "Ask the admission office to call the student back. Use it when the student wants to "
            "speak to a person, or needs something the facts do not cover and wants staff to answer. "
            "Needs the student's name, a 10 digit mobile number and a short reason. "
            "The office calls back later; never promise a time."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "name": {"type": "STRING", "description": "Student's full name"},
                "phone": {"type": "STRING", "description": "10 digit Indian mobile number"},
                "reason": {"type": "STRING", "description": "What the student wants to talk about, in a few words"},
            },
            "required": ["name", "phone", "reason"],
        },
    },
]


def run_tool(name, args):
    function = TOOLS.get(name)
    if function is None:
        return {"ok": False, "error": f"Unknown tool: {name}"}
    try:
        return function(**args)
    except TypeError:
        return {"ok": False, "error": "The tool was called with the wrong arguments."}


def end_call(reason):
    """The student wants to finish. The program hangs up after the goodbye."""
    return {"ok": True}


TOOLS["end_call"] = end_call
TOOL_DECLARATIONS.append({
    "name": "end_call",
    "description": (
        "Call this when the student clearly wants to finish the call, for example "
        "'that is all', 'we will talk later', 'hang up', 'cut the call', 'okay bye', 'good night'."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "reason": {"type": "STRING", "description": "What the student said, in a few words"},
        },
        "required": ["reason"],
    },
})


if __name__ == "__main__":
    init_db()
    print(request_callback("Meera Roy", "91234 56780", "Wants to ask about scholarships"))
    print(request_callback("Meera Roy", "123", "Wants to ask about scholarships"))
    print(list_callbacks())