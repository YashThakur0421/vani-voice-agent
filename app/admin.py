"""A password-protected page where the admission office sees what the agent collected."""
import asyncio
import base64
import hashlib
import hmac
import os
import re
import secrets
import sqlite3
import time
import unicodedata
from pathlib import Path

from dotenv import load_dotenv
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from pydantic import BaseModel

import json

from app import db, summary, tools

load_dotenv()
WEB_DIR = Path(__file__).resolve().parent.parent / "web"
STATUSES = ("pending", "done", "cancelled")
TABLES = {"callbacks": "callbacks", "visits": "visit_requests"}     # URL word -> real table (never built from user text)

router = APIRouter()
basic = HTTPBasic(auto_error=False)


# ---------- signing in ----------
# The password lives only in .env. The sign-in page sends it once; the server answers with a signed cookie that expires.
# The cookie is HttpOnly (page scripts cannot read it) and SameSite=Strict (other websites cannot use it).
# It is signed with a key made from ADMIN_PASSWORD, so changing the password signs everyone out.
# Any name can be typed on the sign-in page; it is only used to greet the person. Everyone shares the one password.
COOKIE = "admin_session"
SESSION_SECONDS = 12 * 3600                # a normal sign-in lasts half a day
REMEMBER_SECONDS = 30 * 24 * 3600          # "Remember this device"
MAX_FAILS, WINDOW = 5, 600                 # five wrong tries, then ten minutes of waiting (per address)
FAILED = {}                                # address -> times of recent wrong tries


def _key():
    return hashlib.sha256(f"admission-admin|{os.getenv('SESSION_SECRET', '')}|{os.getenv('ADMIN_PASSWORD', '')}".encode()).digest()


def clean_name(raw):
    """The name typed on the sign-in page, made safe to show: letters, spaces, dots, dashes and apostrophes only, at most 40 characters.
    It is only a label to greet the person; the password is what protects the page."""
    raw = re.sub(r"<[^>]*>", "", raw or "")                 # <b>Joy</b> -> Joy
    kept = "".join(ch for ch in raw if unicodedata.category(ch)[0] in "LM" or ch in " .'-")
    name = " ".join(kept.split())[:40].strip()
    if name and (name == name.lower() or name == name.upper()):
        name = name.title()                                  # "yash thakur" -> "Yash Thakur", but "McDonald" stays as typed
    return name or "Admin"


def make_token(seconds, name="Admin"):
    """expires.nonce.name.signature. The name is inside the signed part, so it cannot be changed in the browser."""
    shown = base64.urlsafe_b64encode(name.encode()).decode().rstrip("=")
    payload = f"{int(time.time()) + seconds}.{secrets.token_hex(8)}.{shown}"
    return f"{payload}.{hmac.new(_key(), payload.encode(), hashlib.sha256).hexdigest()}"


def token_ok(token):
    try:
        expires, nonce, shown, signature = token.split(".")
        expected = hmac.new(_key(), f"{expires}.{nonce}.{shown}".encode(), hashlib.sha256).hexdigest()
        return hmac.compare_digest(signature, expected) and int(expires) > time.time()
    except (ValueError, AttributeError):
        return False


def token_name(token):
    try:
        shown = token.split(".")[2]
        return base64.urlsafe_b64decode(shown + "=" * (-len(shown) % 4)).decode() or "Admin"
    except (ValueError, IndexError, AttributeError):
        return "Admin"


def require_admin(request: Request, credentials: HTTPBasicCredentials = Depends(basic)):
    """A valid sign-in cookie, or (for scripts and curl) the user name admin with the ADMIN_PASSWORD from .env."""
    password = os.getenv("ADMIN_PASSWORD", "")
    if not password:
        raise HTTPException(503, "The admin page is switched off. Put ADMIN_PASSWORD=... in your .env file.")
    token = request.cookies.get(COOKIE)
    if token and token_ok(token):
        return
    if credentials is not None:
        user_ok = secrets.compare_digest(credentials.username.encode(), b"admin")
        pass_ok = secrets.compare_digest(credentials.password.encode(), password.encode())
        if user_ok and pass_ok:
            return
    raise HTTPException(401, "Please sign in.")          # no WWW-Authenticate header: the browser's own password box must not appear


class Login(BaseModel):
    username: str
    password: str
    remember: bool = False


@router.post("/api/admin/login")
def login(body: Login, request: Request):
    password = os.getenv("ADMIN_PASSWORD", "")
    if not password:
        raise HTTPException(503, "The admin page is switched off. Put ADMIN_PASSWORD=... in your .env file.")
    from app.limits import client_ip
    who = client_ip(request)
    now = time.time()
    recent = [t for t in FAILED.get(who, []) if now - t < WINDOW]
    if len(recent) >= MAX_FAILS:
        wait = int(WINDOW - (now - recent[0])) + 1
        raise HTTPException(429, f"Too many wrong attempts. Try again in {wait // 60 + 1} minutes.", headers={"Retry-After": str(wait)})
    if not secrets.compare_digest(body.password.encode(), password.encode()):
        recent.append(now)
        FAILED[who] = recent
        if len(FAILED) > 500:                           # forget old addresses so the list cannot grow without end
            for key in [k for k, v in FAILED.items() if not any(now - t < WINDOW for t in v)]:
                FAILED.pop(key, None)
        time.sleep(0.4)                                 # slows down guessing
        raise HTTPException(401, "Wrong password.")
    FAILED.pop(who, None)
    seconds = REMEMBER_SECONDS if body.remember else SESSION_SECONDS
    name = clean_name(body.username)
    response = JSONResponse({"ok": True, "name": name})
    response.set_cookie(COOKIE, make_token(seconds, name), max_age=seconds if body.remember else None,
                        httponly=True, samesite="strict", secure=request.url.scheme == "https", path="/")
    return response


@router.get("/api/admin/me", dependencies=[Depends(require_admin)])
def me(request: Request):
    """Who is signed in, so the page can greet them by name. Scripts that use the password box method are just 'Admin'."""
    token = request.cookies.get(COOKIE)
    return {"name": token_name(token) if token and token_ok(token) else "Admin"}


@router.post("/api/admin/logout")
def logout():
    response = JSONResponse({"ok": True})
    response.delete_cookie(COOKIE, path="/")
    return response


@router.get("/admin/login")
def login_page(request: Request):
    token = request.cookies.get(COOKIE)
    if os.getenv("ADMIN_PASSWORD") and token and token_ok(token):
        return RedirectResponse("/admin", status_code=303)       # already signed in
    return FileResponse(WEB_DIR / "login.html")


def rows(conn, sql):
    return [dict(row) for row in conn.execute(sql).fetchall()]


@router.get("/admin")
def admin_page(request: Request):
    """The page itself needs the sign-in cookie. A browser that remembers an old password box login must not skip the sign-in page."""
    if not os.getenv("ADMIN_PASSWORD", ""):
        raise HTTPException(503, "The admin page is switched off. Put ADMIN_PASSWORD=... in your .env file.")
    token = request.cookies.get(COOKIE)
    if not (token and token_ok(token)):
        return RedirectResponse("/admin/login", status_code=303)         # not signed in: go to the sign-in page
    return FileResponse(WEB_DIR / "admin.html")


@router.get("/api/admin/data", dependencies=[Depends(require_admin)])
def admin_data():
    summary.init_table()
    conn = db.connect(tools.DB_FILE)
    conn.row_factory = sqlite3.Row
    try:
        return {
            "callbacks": rows(conn, "SELECT id, name, phone, reason, status, created_at FROM callbacks ORDER BY id DESC"),
            "visits": rows(conn, """SELECT v.id, i.name, i.phone, v.visit_date, v.visit_time, v.status, v.created_at
                                    FROM visit_requests v JOIN inquiries i ON i.id = v.inquiry_id ORDER BY v.id DESC"""),
            "inquiries": rows(conn, "SELECT id, name, phone, course, created_at FROM inquiries ORDER BY id DESC"),
            "calls": [dict(r, outcomes=json.loads(r["outcomes"] or "[]"), created_at=r["started_at"]) for r in rows(
                conn, "SELECT id, started_at, seconds, turns, summary, conclusion, outcomes FROM call_summaries ORDER BY started_at DESC, id DESC")],
        }
    finally:
        conn.close()


class StatusChange(BaseModel):
    status: str


@router.post("/api/admin/{kind}/{item_id}/status", dependencies=[Depends(require_admin)])
def change_status(kind: str, item_id: int, change: StatusChange):
    table = TABLES.get(kind)
    if table is None:
        raise HTTPException(404, "Unknown list.")
    if change.status not in STATUSES:
        raise HTTPException(422, f"Status must be one of: {', '.join(STATUSES)}.")
    conn = db.connect(tools.DB_FILE)
    try:
        cursor = conn.execute(f"UPDATE {table} SET status = ? WHERE id = ?", (change.status, item_id))
        conn.commit()
        if cursor.rowcount == 0:
            raise HTTPException(404, "No such item.")
    finally:
        conn.close()
    return {"ok": True, "id": item_id, "status": change.status}


@router.get("/api/admin/calls/{call_id}", dependencies=[Depends(require_admin)])
def admin_call(call_id: int):
    """The full conversation of one call, loaded only when someone opens it."""
    summary.init_table()
    conn = db.connect(tools.DB_FILE)
    try:
        row = conn.execute("SELECT transcript FROM call_summaries WHERE id = ?", (call_id,)).fetchone()
    finally:
        conn.close()
    if row is None:
        raise HTTPException(404, "No such call.")
    return {"transcript": [{"who": who, "text": text} for who, text in json.loads(row[0])]}


class SpeakRequest(BaseModel):
    text: str


SPEECH_CACHE = {}          # summary text -> mp3: the same summary is not made twice


async def make_voice(text):
    """Neerja's voice for the whole summary: sentences are made at the same time (not one after another), then joined."""
    from app.voice import fetch_mp3, split_sentences          # imported here so the admin page still works without the voice library

    async def one(sentence):
        for attempt in range(3):
            try:
                data = await fetch_mp3(sentence)
                if data:
                    return data
            except Exception:
                pass
            await asyncio.sleep(0.2 * (attempt + 1))
        return b""

    parts = await asyncio.gather(*[one(sentence) for sentence in (split_sentences(text) or [text])])
    return b"" if any(not part for part in parts) else b"".join(parts)


@router.post("/api/admin/speak", dependencies=[Depends(require_admin)])
async def admin_speak(request: SpeakRequest):
    """Read the summary aloud in the same woman's voice the callers hear (the browser's own voice is often a man's)."""
    text = request.text.strip()
    if not text or len(text) > 1500:
        raise HTTPException(400, "Send between 1 and 1500 characters.")
    sound = SPEECH_CACHE.get(text)
    if not sound:
        sound = await make_voice(text)
        if sound:
            SPEECH_CACHE[text] = sound
            while len(SPEECH_CACHE) > 20:
                SPEECH_CACHE.pop(next(iter(SPEECH_CACHE)))
    if not sound:
        raise HTTPException(502, "The voice could not be made right now.")
    return Response(content=sound, media_type="audio/mpeg")
