from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from .engine import Engine

app = FastAPI(title="FixFlow")
engine = Engine()
STATIC = Path(__file__).parent / "static"
app.mount("/static", StaticFiles(directory=STATIC), name="static")


class GuestMsg(BaseModel):
    reservation_id: str
    text: str
    image_b64: str | None = None  # JPEG frame from a video call
    channel: str | None = None    # chat | voice | video


class Status(BaseModel):
    status: str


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


@app.get("/api/state")
def state(v: int | None = None):
    """Clients pass the last version they saw; unchanged state costs one tiny response."""
    if v is not None and v == engine.version:
        return {"unchanged": True, "version": v}
    return engine.snapshot()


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
    return {"ok": True}
