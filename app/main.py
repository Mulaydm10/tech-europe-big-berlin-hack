from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import voice
from .engine import Engine
from .vonage_video import NoCall, NotConfigured, VideoCalls

app = FastAPI(title="FixFlow")
engine = Engine()
video_calls = VideoCalls()
STATIC = Path(__file__).parent / "static"
app.mount("/static", StaticFiles(directory=STATIC), name="static")


class GuestMsg(BaseModel):
    reservation_id: str
    text: str
    image_b64: str | None = None  # JPEG frame from a video call
    channel: str | None = None    # chat | voice | video


class Status(BaseModel):
    status: str


class CallRequest(BaseModel):
    reservation_id: str


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


@app.get("/guest")
def guest():
    return FileResponse(STATIC / "guest.html")


@app.get("/ops")
def ops():
    return FileResponse(STATIC / "ops.html")


@app.get("/api/health")
def health():
    return {"ok": True}


class Speak(BaseModel):
    text: str
    lang: str = "en"


@app.post("/api/tts")
async def tts(s: Speak):
    """Concierge voice via Gradium. 503 tells the browser to use its own speech engine."""
    audio = await voice.tts(s.text, s.lang)
    if audio is None:
        raise HTTPException(503, "voice unavailable")
    return Response(audio, media_type="audio/wav")


@app.post("/api/stt")
async def stt(request: Request, lang: str = "en"):
    """Guest speech (16-bit mono wav from the browser) to text via Gradium."""
    body = await request.body()
    if len(body) > 8_000_000:
        raise HTTPException(413, "audio too large")
    text = await voice.stt(body, lang)
    if text is None:
        raise HTTPException(503, "speech recognition unavailable")
    return {"text": text}


@app.get("/api/state")
def state(v: int | None = None):
    """Clients pass the last version they saw; unchanged state costs one tiny response."""
    if v is not None and v == engine.version:
        return {"unchanged": True, "version": v}
    snap = engine.snapshot()
    snap["voice"] = voice.enabled()
    snap["live_calls"] = video_calls.active()
    return snap


def _call_credentials(action, reservation_id: str):
    if reservation_id not in engine.reservations:
        raise HTTPException(404, "unknown reservation")
    try:
        return action(reservation_id)
    except NotConfigured:
        return JSONResponse(status_code=503, content={"error": "vonage not configured"})
    except NoCall:
        raise HTTPException(404, "no live call for reservation")
    except Exception as ex:
        raise HTTPException(502, "vonage video unavailable") from ex


@app.post("/api/call/start")
def call_start(request: CallRequest):
    result = _call_credentials(video_calls.start, request.reservation_id)
    if isinstance(result, dict):
        engine.version += 1
    return result


@app.post("/api/call/join")
def call_join(request: CallRequest):
    return _call_credentials(video_calls.join, request.reservation_id)


@app.post("/api/call/end")
def call_end(request: CallRequest):
    if request.reservation_id not in engine.reservations:
        raise HTTPException(404, "unknown reservation")
    video_calls.end(request.reservation_id)
    engine.version += 1
    return {"ok": True}


@app.post("/api/message")
def message(m: GuestMsg):
    if m.reservation_id not in engine.reservations:
        raise HTTPException(404, "unknown reservation")
    if not m.text.strip() and not m.image_b64:
        raise HTTPException(400, "empty message")
    if m.channel not in (None, "chat", "voice", "video"):
        raise HTTPException(400, "bad channel")
    if m.image_b64 and len(m.image_b64) > 3_000_000:
        raise HTTPException(413, "frame too large")
    return {"replies": engine.guest_message(m.reservation_id, m.text.strip() or "(showing camera)",
                                            m.image_b64, m.channel)}


class Channel(BaseModel):
    reservation_id: str
    channel: str


@app.post("/api/channel")
def set_channel(c: Channel):
    if c.reservation_id not in engine.reservations or c.channel not in ("chat", "voice", "video"):
        raise HTTPException(400, "bad request")
    engine.channel[c.reservation_id] = c.channel
    return {"ok": True}


@app.post("/api/tickets/{tid}/status")
def ticket_status(tid: str, s: Status):
    if tid not in engine.tickets:
        raise HTTPException(404, "unknown ticket")
    if s.status not in {"open", "in_progress", "done"}:
        raise HTTPException(400, "bad status")
    engine.set_ticket_status(tid, s.status)
    return {"ok": True}


class TicketPatch(BaseModel):
    status: str | None = None
    priority: str | None = None
    assignee: str | None = None
    note: str | None = None


@app.patch("/api/tickets/{tid}")
def ticket_patch(tid: str, p: TicketPatch):
    if tid not in engine.tickets:
        raise HTTPException(404, "unknown ticket")
    if p.status and p.status not in {"open", "in_progress", "done"}:
        raise HTTPException(400, "bad status")
    try:
        engine.update_ticket(tid, status=p.status, priority=p.priority, assignee=p.assignee, note=p.note)
    except ValueError as ex:
        raise HTTPException(400, str(ex)) from ex
    return {"ok": True}


@app.get("/api/cases/{cid}/copilot")
def copilot(cid: str):
    if cid not in engine.cases:
        raise HTTPException(404, "unknown case")
    return engine.copilot(cid)


@app.post("/api/reset")
def reset():
    engine.reset()
    video_calls.reset()
    return {"ok": True}
