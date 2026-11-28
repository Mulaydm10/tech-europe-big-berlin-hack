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


class Status(BaseModel):
    status: str


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


@app.get("/api/health")
def health():
    return {"ok": True}


@app.get("/api/state")
def state():
    return engine.snapshot()


@app.post("/api/message")
def message(m: GuestMsg):
    if m.reservation_id not in engine.reservations:
        raise HTTPException(404, "unknown reservation")
    if not m.text.strip():
        raise HTTPException(400, "empty message")
    return {"replies": engine.guest_message(m.reservation_id, m.text.strip())}


@app.post("/api/tickets/{tid}/status")
def ticket_status(tid: str, s: Status):
    if tid not in engine.tickets:
        raise HTTPException(404, "unknown ticket")
    if s.status not in {"open", "in_progress", "done"}:
        raise HTTPException(400, "bad status")
    engine.set_ticket_status(tid, s.status)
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
