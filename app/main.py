from __future__ import annotations

import os
import re
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import voice
from .engine import Engine
from .vonage_video import NoCall, NotConfigured, VideoCalls
from .widget_api import register_widget_routes

app = FastAPI(title="FixFlow")
widget_origins = [origin.strip() for origin in os.environ.get("FIXFLOW_WIDGET_ORIGINS", "").split(",") if origin.strip()]
if widget_origins:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=widget_origins,
        allow_methods=["GET", "POST"],
        allow_headers=["Authorization", "Content-Type", "X-FixFlow-Issuer-Key"],
    )
engine = Engine()
video_calls = VideoCalls()
app.include_router(register_widget_routes(engine))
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


# ---------------------------------------------------------------- phone line (public via Funnel: /api/phone/*)
from . import phone  # noqa: E402


@app.on_event("startup")
async def _warm_phone():
    import asyncio

    async def go():
        try:
            await phone.warm()
        except Exception:  # noqa: BLE001  never block startup on voice
            pass
    asyncio.get_running_loop().create_task(go())  # background: startup is not delayed


@app.get("/api/phone/audio/{aid}.wav")
def phone_audio(aid: str):
    wav = phone.audio_hold if aid == "hold" else phone.audio.get(aid)
    if wav is None:
        raise HTTPException(404, "not found")
    return Response(wav, media_type="audio/wav")


@app.get("/api/phone/answer")
async def phone_answer(request: Request):
    """Inbound call to our Vonage number: the AI concierge answers (as the Test Guest's conversation)."""
    import secrets as _s
    q = request.query_params
    caller = phone.normalize(q.get("from", "")) or "unknown"
    rid = next((r["id"] for r in engine.reservations.values() if phone.normalize(r.get("guest_phone") or "") == caller), "rsv-test-guest")
    token = _s.token_urlsafe(12)
    phone.calls[token] = {"rid": rid, "uuid": q.get("uuid"), "to": caller, "started": __import__("time").time(), "status": "answered"}
    engine.channel[rid] = "phone"
    engine.activity.append({"at": engine.now().isoformat(), "rid": rid, "agent": "phone", "tool": "call_answered",
                            "input": {"to": "inbound"}, "result": {}})
    engine.version += 1
    lang = engine.reservations[rid].get("language", "en")
    greet = "Hi, this is Arbio guest support. How can I help you today?"
    return [*(await phone.say(greet, lang, cache=True)), phone.listen(token, lang)]


@app.post("/api/phone/event/{token}")
async def phone_event(token: str, request: Request):
    call = phone.calls.get(token)
    if not call:
        raise HTTPException(404, "unknown call")
    ev = await request.json()
    call["status"] = ev.get("status", call.get("status"))
    if ev.get("status") in ("answered", "completed", "busy", "failed", "rejected", "unanswered", "timeout"):
        engine.activity.append({"at": engine.now().isoformat(), "rid": call["rid"], "agent": "phone", "tool": "call_" + ev["status"],
                                "input": {"to": "+" + call["to"][:3] + "…" + call["to"][-2:]}, "result": {}})
        engine.channel[call["rid"]] = "phone" if ev["status"] == "answered" else "chat"
        engine.version += 1
    return {"ok": True}


@app.post("/api/phone/input/{token}")
async def phone_input(token: str, request: Request):
    """Vonage speech result. Answer Vonage instantly (filler + hold) and think in the background; when the
    agents are done, transfer the reply into the live call. No Vonage timeouts, no duplicate turns."""
    import threading
    import time as _t
    call = phone.calls.get(token)
    if not call:
        raise HTTPException(404, "unknown call")
    rid = call["rid"]
    lang = engine.reservations[rid].get("language", "en")
    body = await request.json()
    call["uuid"] = call.get("uuid") or body.get("uuid")
    results = ((body.get("speech") or {}).get("results") or [])
    text = ((results[0].get("text") if results else "") or "").strip()
    if not text:
        call["silence"] = call.get("silence", 0) + 1
        if call["silence"] >= 2:
            return [*(await phone.say("I'll send you an update by message. Goodbye!", lang, cache=True))]
        return [*(await phone.say("Sorry, I didn't catch that. Could you say it again?", lang, cache=True)), phone.listen(token, lang)]
    call["silence"] = 0
    if call.get("busy") or (call.get("last_text") == text and _t.time() - call.get("last_at", 0) < 30):
        return await phone.hold_ncco(lang)  # Vonage retry or overlap: never run the same turn twice
    call.update(last_text=text, last_at=_t.time())
    if re.search(r"\b(bye|goodbye|that's all|thank you,? bye|tschüss|ciao)\b", text, re.I):
        engine.guest_message(rid, text, channel="phone")
        return [*(await phone.say("Thanks for calling. I'll keep you posted by message. Goodbye!", lang, cache=True))]
    call["busy"] = True

    def work():
        import asyncio
        try:
            replies = engine.guest_message(rid, text, None, "phone")
            say = " ".join(m["text"] for m in replies if m["from"] == "host") or "Thanks, I've noted that."
            ncco = asyncio.run(phone.say(say[:900], lang)) + [phone.listen(token, lang)]
            if call.get("uuid"):
                phone.transfer(call["uuid"], ncco)
        finally:
            call["busy"] = False
    threading.Thread(target=work, daemon=True).start()
    return await phone.hold_ncco(lang)


class ModelSwitch(BaseModel):
    fast: str | None = None   # conversation model (Concierge, phone, vision, copilot)
    smart: str | None = None  # Dispatcher model


@app.get("/api/models")
def models_get():
    from . import llm
    return {"tiers": llm.TIERS, "override": llm.OVERRIDE, "active": llm.active_model(),
            "cache": {"enabled": llm.CACHING, **llm.cache_stats}}


@app.post("/api/models")
def models_set(s: ModelSwitch):
    from . import llm
    for tier in ("fast", "smart"):
        v = getattr(s, tier)
        if v is None:
            continue
        if v and not re.fullmatch(r"[a-z0-9.\-]{3,60}", v):
            raise HTTPException(400, "bad model name")
        if v:
            llm.OVERRIDE[tier] = v
        else:
            llm.OVERRIDE.pop(tier, None)
    return models_get()


@app.get("/test")
def test_page():
    return FileResponse(STATIC / "test.html")


@app.get("/api/partners/check")
async def partners_check():
    """Live check of every partner technology (small real calls). Used by /test."""
    import time
    from . import llm
    out = {}
    t = time.time()
    txt = llm._ask("Reply with exactly: ok", "ping", 10) if llm.enabled() else None
    out["gemini"] = {"configured": llm.enabled(), "ok": bool(txt), "model": llm.active_model(), "ms": int((time.time() - t) * 1000)}
    t = time.time()
    r = llm.web_search("Vaillant ecoTEC F.28 error meaning", 2)
    out["tavily"] = {"configured": llm.search_enabled(), "ok": "error" not in r, "ms": int((time.time() - t) * 1000),
                     "sample": (r.get("answer") or r.get("error") or "")[:140]}
    t = time.time()
    audio = await voice.tts("Test from FixFlow.", "en")
    tts_ms = int((time.time() - t) * 1000)
    text = await voice.stt(audio, "en") if audio else None
    out["gradium"] = {"configured": voice.enabled(), "ok": bool(audio and text), "tts_ms": tts_ms, "heard": text}
    vapp, vkey = video_calls._settings()
    v = {"configured": bool(vapp and vkey), "ok": False}
    if v["configured"]:
        t = time.time()
        try:
            client = video_calls._client()
            from vonage_video.models import SessionOptions
            sid = client.video.create_session(options=SessionOptions()).session_id
            v.update(ok=bool(sid), ms=int((time.time() - t) * 1000))
        except Exception as ex:  # noqa: BLE001
            v["error"] = str(ex)[:160]
    out["vonage"] = v
    return out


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
    from . import loops
    loops.tick(engine)
    if v is not None and v == engine.version:
        return {"unchanged": True, "version": v}
    snap = engine.snapshot()
    snap["voice"] = voice.enabled()
    snap["live_calls"] = video_calls.active()
    from . import llm
    snap["model"] = llm.active_model()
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
    result = _call_credentials(video_calls.join, request.reservation_id)
    if isinstance(result, dict):  # a colleague takes over the live call: the AI steps back
        rid = request.reservation_id
        engine.activity.append({"at": engine.now().isoformat(), "rid": rid, "agent": "human", "tool": "joined_call",
                                "input": {"by": "Guest Communication"}, "result": {}})
        c = engine.open_case(rid)
        if c:
            c.log("A colleague joined the guest's live call; AI concierge paused")
        engine.version += 1
    return result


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


class AgentMsg(BaseModel):
    text: str
    by: str = "Guest Communication"


@app.post("/api/conversations/{rid}/reply")
def human_reply(rid: str, m: AgentMsg):
    """A colleague answers the guest from the dashboard (usually the copilot's suggestion, edited)."""
    if rid not in engine.reservations or not m.text.strip():
        raise HTTPException(400, "bad request")
    msg = engine._say(rid, "host", m.text.strip(), {"tag": "human", "by": m.by[:60]})
    c = engine.open_case(rid)
    if c:
        c.log(f"{m.by} replied to the guest")
    return {"ok": True, "message": msg}


@app.get("/api/situations")
def situations():
    from . import world
    return {"situations": world.situations() if engine.arbio else [], "now": engine.now().isoformat()}


def _situation(sid: str) -> dict:
    from . import world
    s = next((x for x in world.situations() if x["id"] == sid), None)
    if not s:
        raise HTTPException(404, "unknown situation")
    return s


@app.post("/api/situations/{sid}/start")
def situation_start(sid: str):
    s = _situation(sid)
    rid = (s["refs"].get("reservationResourceIds") or [None])[0]
    if rid not in engine.reservations:
        raise HTTPException(409, "situation has no reservation in focus")
    return {"reservation_id": rid, "replies": engine.take_over(rid)}


@app.post("/api/situations/{sid}/events/{i}")
def situation_event(sid: str, i: int):
    from datetime import datetime
    from . import world
    s = _situation(sid)
    if not 0 <= i < len(s["events"]):
        raise HTTPException(404, "unknown event")
    ev = s["events"][i]
    rid = ev["refs"].get("reservationResourceId") or (s["refs"].get("reservationResourceIds") or [None])[0]
    if rid not in engine.reservations:
        raise HTTPException(409, "event has no reservation in focus")
    world.CLOCK.jump_to(datetime.fromisoformat(ev["at"]).replace(tzinfo=None))
    from . import loops
    loops.tick(engine)
    if ev["kind"] == "guest_message":
        replies = engine.guest_message(rid, ev["text"])
    else:
        replies = engine.world_event(rid, ev["kind"], ev["by"], ev["text"])
    return {"reservation_id": rid, "now": engine.now().isoformat(), "replies": replies}


@app.post("/api/calls/{rid}/review")
def after_call_review(rid: str):
    """Called when a live call ends: Argon re-checks what the fast models decided during the call."""
    if rid not in engine.reservations:
        raise HTTPException(404, "unknown reservation")
    import threading
    threading.Thread(target=engine.agent.after_call_review, args=(rid,), daemon=True).start()
    return {"ok": True, "started": True}


@app.post("/api/reset")
def reset():
    engine.reset()
    video_calls.reset()
    return {"ok": True}
