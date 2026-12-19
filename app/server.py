import json
import os
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request, WebSocket
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app.agent import GREETING, LLMError, run_turn
from app.admin import router as admin_router
from app import limits
from app.call import run_call
from app.rag import build_index
from app.tools import init_db

WEB_DIR = Path(__file__).resolve().parent.parent / "web"
sessions = {}      # session_id -> {"history": [...], "state": {"ended": False}}


@asynccontextmanager
async def lifespan(app):
    init_db()
    build_index()
    yield


app = FastAPI(lifespan=lifespan)
app.include_router(admin_router)
app.mount("/static", StaticFiles(directory=WEB_DIR / "static"), name="static")


class ChatRequest(BaseModel):
    session_id: str
    text: str = Field(min_length=1, max_length=500)


@app.post("/api/start")
def start():
    while len(sessions) >= 500:                       # the list of text chats cannot grow without end
        sessions.pop(next(iter(sessions)))
    session_id = uuid.uuid4().hex
    sessions[session_id] = {"history": [], "state": {"ended": False}}
    return {"session_id": session_id, "greeting": GREETING}


@app.post("/api/chat")
def chat(request: ChatRequest, http: Request):
    if not limits.allow_chat(limits.client_ip(http)):
        raise HTTPException(status_code=429, detail="Too many messages. Please wait a minute and try again.")
    session = sessions.get(request.session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Unknown session. Please start a new call.")
    try:
        reply = run_turn(session["history"], request.text.strip(), session["state"])
    except LLMError as error:
        raise HTTPException(status_code=503, detail=str(error))
    return {"reply": reply, "ended": session["state"]["ended"]}


@app.websocket("/ws/call")
async def call(websocket: WebSocket):
    allowed, reason = limits.try_start(limits.client_ip(websocket))
    if not allowed:                                   # too many calls: say why, then close
        await websocket.accept()
        await websocket.send_text(json.dumps({"type": "error", "message": reason}))
        await websocket.send_text(json.dumps({"type": "ended"}))
        await websocket.close()
        return
    try:
        await run_call(websocket)
    finally:
        limits.finish()


def public_base(request: Request) -> str:
    """The public address of this site, used for the link-preview image."""
    host, scheme = request.headers.get("host", ""), request.url.scheme
    if os.getenv("TRUST_PROXY", "").strip().lower() in ("1", "true", "yes"):
        host = request.headers.get("x-forwarded-host", host).split(",")[0].strip()
        scheme = request.headers.get("x-forwarded-proto", scheme).split(",")[0].strip()
    return f"{scheme}://{host}" if host else ""


@app.get("/")
def home(request: Request):
    html = (WEB_DIR / "index.html").read_text(encoding="utf-8")
    return HTMLResponse(html.replace("__BASE__", public_base(request)))


@app.get("/favicon.ico", include_in_schema=False)
def favicon():
    return FileResponse(WEB_DIR / "static" / "icons" / "favicon.ico")


@app.get("/text")
def text_page():
    return FileResponse(WEB_DIR / "text.html")
