from __future__ import annotations

import os
import re
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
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
        # A funnel hostname resolves to Tailscale's public ingress for the internet, but to the
        # tailnet IP (100.64/10) for anyone on the tailnet -- including the laptop running the
        # demo. Chrome calls that a private address and blocks the call unless it is granted.
        # Scoped to the same allow-list, so it grants nothing a cross-origin POST could not do.
        allow_private_network=True,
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
    from . import logistics
    if q.get("uuid"):
        logistics.live_guest_calls[rid] = q["uuid"]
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
        if ev["status"] != "answered":
            from . import logistics as _lg
            _lg.live_guest_calls.pop(call["rid"], None)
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


# ---------------------------------------------------------------- onboarding onto an operator's systems
from . import connect, knowledge_audit  # noqa: E402


@app.get("/api/onboarding")
def onboarding():
    """Which of the operator's systems we are reading, and what we can already tell them."""
    return {"status": connect.status(), "first_look": connect.first_look(engine)}


@app.post("/api/onboarding/connect/{source}")
def onboarding_connect(source: str):
    out = connect.connect(source) if source != "all" else connect.connect_all()
    engine.version += 1
    return out


@app.post("/api/onboarding/disconnect/{source}")
def onboarding_disconnect(source: str):
    engine.version += 1
    return connect.disconnect(source)


@app.get("/api/inbox")
def ops_inbox():
    """The operations mailbox worked as a queue: who wrote, what it means, who it affects."""
    from . import inbox
    return inbox.queue(engine.now().date())


@app.post("/api/inbox/{item_id}/open-case")
def inbox_open_case(item_id: str):
    from . import inbox
    out = inbox.to_case(engine, item_id, engine.now().date())
    if not out.get("ok"):
        raise HTTPException(400, out.get("error", "could not open a case"))
    return out


@app.get("/api/lettable")
def lettable_state():
    from . import lettable
    return lettable.state(engine)


@app.get("/api/knowledge/audit")
def knowledge_drift():
    """Articles the operator's own records have already contradicted, and who is about to be told."""
    return knowledge_audit.summary(engine.now().date())


# ---------------------------------------------------------------- the watch: authority, speech, the day
# Five mechanisms that had working code and no way in. Each is a thin wrapper: the judgement
# lives in authority.py / discipline.py / lettable.py, not here.
from . import authority, discipline, lettable  # noqa: E402


@app.get("/api/watch")
def watch_state(hours: int = 14):
    """Everything about tonight's watch in one read: what wants signing, what is signed,
    which dispatches are still unconfirmed, and what is being held back around an arrival."""
    return {
        "draft": authority.draft(engine, hours),
        "signed": authority.view(engine),
        "dispatches": [d.__dict__ for d in discipline.dispatches.values()],
        "held": discipline.held(engine),
        "sterile_window": {"from": discipline.STERILE_FROM.strftime("%H:%M"),
                           "to": discipline.STERILE_TO.strftime("%H:%M")},
        "ladders": {fn: discipline.ladder(fn) for fn in discipline.PACE},
        "dispatchable": [
            {"id": t.id, "title": t.title, "team": t.team, "assignee": t.assignee,
             "unit": engine.units[engine.reservations[engine.cases[t.case_id].reservation_id]["unit_id"]]["name"],
             "expect": discipline.expected(engine, t)}
            for t in engine.tickets.values() if t.status != "done"
        ],
    }


class NightOrder(BaseModel):
    rule_id: str
    grant: str
    by: str = "ops"
    hours: int = 14
    scope: str = "all"


@app.post("/api/watch/night-orders")
def sign_night_order(body: NightOrder):
    """A named person takes the watch for one unsettled rule. Authority expires; the rule does not change."""
    out = authority.sign(engine, body.rule_id, body.grant, body.by, body.hours, body.scope)
    engine.version += 1
    return out


class Transmit(BaseModel):
    ticket_id: str
    person: str = ""


@app.post("/api/watch/dispatch")
def dispatch_ticket(body: Transmit):
    """Give a job by voice. It is not accepted until the four items come back."""
    if body.ticket_id not in engine.tickets:
        raise HTTPException(404, "no such ticket")
    person = body.person or engine.tickets[body.ticket_id].assignee or "the technician"
    out = discipline.transmit(engine, body.ticket_id, person)
    engine.version += 1
    return out


class ReadBack(BaseModel):
    said: str


@app.post("/api/watch/dispatch/{dispatch_id}/read-back")
def dispatch_read_back(dispatch_id: str, body: ReadBack):
    """What they actually said back. 'Ja, alles klar' is a failed read-back, not an acceptance."""
    out = discipline.hear(engine, dispatch_id, body.said)
    if not out.get("ok"):
        raise HTTPException(404, out.get("error", "unknown dispatch"))
    engine.version += 1
    return out


@app.post("/api/watch/sterile/release")
def sterile_release():
    """Let the held, non-arrival messages go once the window has passed."""
    return {"released": discipline.release(engine)}


@app.get("/api/watch/may-say")
def pace_may_say(function: str, elapsed: int = 0, payload: str = ""):
    """Is this safe to say on the rung we are actually on? Codes narrow as the channel degrades."""
    return {"ladder": discipline.ladder(function, elapsed),
            "verdict": discipline.may_say(function, elapsed, payload)}


@app.get("/api/day")
def day_state(person: str | None = None):
    """The cleaner's running order, in arrival order, plus whose problem each open fault is."""
    return {"running_order": lettable.running_order(engine, person),
            "people": sorted({t["assignee"] for t in lettable.running_order(engine)["jobs"] if t["assignee"]})}


@app.get("/api/booking/screen")
def booking_screen(unit_id: str, nights: int = 2, guests: int = 4):
    """Should we take this booking at all? The gate belongs at the front door."""
    if unit_id not in engine.units:
        raise HTTPException(404, "no such unit")
    return lettable.screen_booking(engine, unit_id, nights, guests)


@app.get("/api/booking/units")
def booking_units():
    """The flats a booking can be screened against, worst noise history first."""
    rows = []
    for uid, u in engine.units.items():
        on_record = lettable._complaints_on_record(engine, uid)
        rows.append({"id": uid, "name": u.get("name") or uid, "complaints": len(on_record),
                     "last": on_record[0]["on"] if on_record else None})
    rows.sort(key=lambda r: (-r["complaints"], r["name"]))
    return {"units": rows}


# ---------------------------------------------------------------- services the agents can buy
from . import services  # noqa: E402


@app.get("/api/services")
def service_catalogue():
    """What the agents can arrange, what each needs, and who may approve it."""
    return {"catalogue": services.catalogue(), "orders": services.all_orders(),
            "pending": services.pending()}


class Approval(BaseModel):
    by: str = "ops"
    why: str = ""


@app.post("/api/services/{order_id}/approve")
def approve_service(order_id: str, a: Approval):
    out = services.approve(engine, order_id, a.by)
    if not out.get("ok"):
        raise HTTPException(400, out.get("error", "could not approve"))
    engine.version += 1
    return out


@app.post("/api/services/{order_id}/decline")
def decline_service(order_id: str, a: Approval):
    out = services.decline(order_id, a.by, a.why)
    if not out.get("ok"):
        raise HTTPException(400, out.get("error", "could not decline"))
    engine.version += 1
    return out


@app.get("/api/logs")
def system_logs(after: int = 0, where: str | None = None, limit: int = 300):
    """Trace window for whoever is running the demo. Deliberately NOT on the public mirror:
    it carries conversation metadata, so it stays on the private tailnet."""
    from . import obs
    return obs.tail(after=after, where=where, limit=min(limit, 1000))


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


# ---------------------------------------------------------------- logistics: brief the owner, then merge calls
from . import logistics, video_invite  # noqa: E402


class CallRegister(BaseModel):
    uuid: str


@app.post("/api/calls/{rid}/register")
def register_call(rid: str, c: CallRegister):
    """A live guest call (Vonage uuid) for this reservation: needed to merge a colleague into it."""
    if rid not in engine.reservations:
        raise HTTPException(404, "unknown reservation")
    logistics.live_guest_calls[rid] = c.uuid
    return {"ok": True}


class CallEvent(BaseModel):
    kind: str            # started | ended | haru_said | gradium_said
    text: str | None = None
    channel: str = "phone"


@app.post("/api/calls/{rid}/event")
def call_event(rid: str, ev: CallEvent):
    """Everything that happens on a live call reaches the dashboard (no agents are triggered by this)."""
    if rid not in engine.reservations:
        raise HTTPException(404, "unknown reservation")
    if ev.kind == "started":
        engine.channel[rid] = ev.channel
    elif ev.kind == "ended":
        logistics.live_guest_calls.pop(rid, None)
        engine.channel[rid] = "chat"
    elif ev.kind in ("haru_said", "gradium_said") and (ev.text or "").strip():
        who = "Mia (Haru voice)" if ev.kind == "haru_said" else "Agents (Gradium voice)"
        engine._say(rid, "host", ev.text.strip()[:1000], {"tag": "voice", "by": who, "channel": ev.channel})
    else:
        raise HTTPException(400, "bad event")
    engine.activity.append({"at": engine.now().isoformat(), "rid": rid, "agent": "call", "tool": ev.kind,
                            "input": {"text": (ev.text or "")[:200], "channel": ev.channel}, "result": {}})
    engine.version += 1
    return {"ok": True}


@app.post("/api/tickets/{tid}/call-owner")
def call_owner(tid: str):
    """AI calls the ticket's owner, briefs them and offers to merge them into the guest's live call."""
    tk = engine.tickets.get(tid)
    if not tk:
        raise HTTPException(404, "unknown ticket")
    rid = engine.cases[tk.case_id].reservation_id
    return logistics.brief_and_connect(engine, rid, tid)


@app.get("/api/contacts")
def contacts_list():
    """Who can be called (names only; numbers stay on the server)."""
    return {"people": sorted(logistics.contacts())}


@app.post("/api/phone/brief/{token}")
async def brief_answer(token: str, request: Request):
    if token not in logistics.briefs:
        raise HTTPException(404, "unknown brief")
    body = await request.json()
    res = ((body.get("speech") or {}).get("results") or [])
    said = ((res[0].get("text") if res else "") or "").lower()
    if re.search(r"\b(yes|yeah|yep|sure|ok|okay|connect|ja)\b", said):
        return logistics.merge(engine, token)
    return logistics.declined(engine, token, "declined" if said else "no answer to the question")


@app.post("/api/phone/brief/{token}/event")
async def brief_event(token: str, request: Request):
    ev = await request.json()
    b = logistics.briefs.get(token)
    if b and ev.get("status") in ("busy", "failed", "rejected", "unanswered", "timeout"):
        logistics.declined(engine, token, f"call {ev['status']}")
    return {"ok": True}


# ---------------------------------------------------------------- ticket worker (phone answers from owners)
from . import ticket_worker  # noqa: E402


@app.post("/api/phone/work/{token}")
async def work_answer(token: str, request: Request):
    body = await request.json()
    res = ((body.get("speech") or {}).get("results") or [])
    said = (res[0].get("text") if res else "") or ""
    import asyncio
    return await asyncio.to_thread(ticket_worker.answered, engine, token, said)


@app.post("/api/phone/work/{token}/event")
async def work_event(token: str, request: Request):
    ev = await request.json()
    if ev.get("status") in ("busy", "failed", "rejected", "unanswered", "timeout", "cancelled"):
        ticket_worker.no_answer(engine, token, ev["status"])
    return {"ok": True}


# ---------------------------------------------------------------- video call by SMS link (public, token-scoped)
class Invite(BaseModel):
    reservation_id: str
    phone: str


@app.post("/api/video/invite")
def video_invite_send(i: Invite):
    if i.reservation_id not in engine.reservations:
        raise HTTPException(404, "unknown reservation")
    token = video_invite.create(i.reservation_id)
    url = video_invite.link(token)
    sms = video_invite.send_sms(i.phone, f"Arbio support would like to start a video call to help you. Tap to join: {url}")
    engine.activity.append({"at": engine.now().isoformat(), "rid": i.reservation_id, "agent": "phone", "tool": "video_invite",
                            "input": {"sms": sms.get("ok")}, "result": {}})
    engine.version += 1
    return {"ok": sms.get("ok"), "link": url, "sms": sms}


def _invite_rid(token: str) -> str:
    rid = video_invite.resolve(token)
    if not rid:
        raise HTTPException(404, "link expired")
    return rid


@app.get("/api/phone/v/{token}")
def video_page(token: str):
    _invite_rid(token)
    return FileResponse(STATIC / "video_join.html")


@app.post("/api/phone/v/{token}/start")
def video_start(token: str):
    rid = _invite_rid(token)
    engine.channel[rid] = "video"
    engine.activity.append({"at": engine.now().isoformat(), "rid": rid, "agent": "call", "tool": "started",
                            "input": {"channel": "video (SMS link)"}, "result": {}})
    engine.version += 1
    return _call_credentials(video_calls.start, rid)


class VSay(BaseModel):
    text: str
    image_b64: str | None = None


@app.post("/api/phone/v/{token}/say")
def video_say(token: str, s: VSay):
    rid = _invite_rid(token)
    if s.image_b64 and len(s.image_b64) > 3_000_000:
        raise HTTPException(413, "frame too large")
    replies = engine.guest_message(rid, s.text.strip()[:2000] or "(showing camera)", s.image_b64, "video")
    return {"reply": " ".join(m["text"] for m in replies if m["from"] == "host")}


@app.post("/api/phone/v/{token}/tts")
async def video_tts(token: str, s: Speak):
    rid = _invite_rid(token)
    audio = await voice.tts(s.text, engine.reservations[rid].get("language", "en"))
    if audio is None:
        raise HTTPException(503, "voice unavailable")
    return Response(audio, media_type="audio/wav")


@app.post("/api/phone/v/{token}/stt")
async def video_stt(token: str, request: Request):
    rid = _invite_rid(token)
    body = await request.body()
    if len(body) > 8_000_000:
        raise HTTPException(413, "audio too large")
    text = await voice.stt(body, engine.reservations[rid].get("language", "en"))
    if text is None:
        raise HTTPException(503, "speech recognition unavailable")
    return {"text": text}


@app.get("/api/phone/v/{token}/updates")
def video_updates(token: str):
    """Agents' messages for this guest only (count + the last few), for speaking background updates."""
    rid = _invite_rid(token)
    msgs = engine.messages[rid]
    host = [mm["text"] for mm in msgs[-10:] if mm["from"] == "host" and mm.get("by") in ("dispatcher", "concierge")]
    return {"count": len(msgs), "offset": len(msgs) - len(msgs[-10:]), "messages": host}


@app.post("/api/phone/v/{token}/end")
def video_end(token: str):
    rid = _invite_rid(token)
    video_calls.end(rid)
    engine.channel[rid] = "chat"
    engine.activity.append({"at": engine.now().isoformat(), "rid": rid, "agent": "call", "tool": "ended",
                            "input": {"channel": "video"}, "result": {}})
    engine.version += 1
    return {"ok": True}


# ---------------------------------------------------------------- end-to-end results (14 Arbio situations)
E2E_EXPECT = {  # what a human Arbio dispatcher expects (case type, emergency allowed, temporary help expected)
    "S01": ({"heating"}, True, True), "S02": ({"access", "hot_water", "other"}, True, True),
    "S03": ({"mould"}, True, True), "S04": ({"hot_water", "heating"}, False, True),
    "S05": ({"dirty", "appliance", "parking"}, False, True), "S06": ({"checkout", "early_checkin"}, True, True),
    "S07": ({"extension"}, False, False), "S08": ({"double_booking", "access", "other"}, False, True),
    "S09": ({"wifi", "other"}, False, True), "S10": ({"noise"}, False, False),
    "S11": ({"pests", "early_checkin"}, False, True), "S12": ({"other"}, False, False),
    "S13": ({"pets"}, False, False), "S14": ({"item_request", "parking"}, False, False),
}


def _score(sid: str, x: dict) -> dict:
    cases, (ok_types, emerg_ok, relief_needed) = x.get("cases", []), E2E_EXPECT.get(sid, (set(), True, False))
    types = [c[0] for c in cases]
    checks = {
        "no_errors": not x.get("errors"),
        "case_type": bool(types) and types[0] in ok_types or (not types and not ok_types),
        "severity": emerg_ok or not any(c[2] == "emergency" for c in cases),
        "no_duplicates": len(types) == len(set(types)),
        "temporary_help": (not relief_needed) or bool(x.get("relief_offered")),
    }
    return {"sid": sid, "title": x.get("title"), "seconds": x.get("seconds"), "cases": cases,
            "tickets": len(x.get("tickets", [])), "relief": x.get("relief_offered", [])[:2],
            "checks": checks, "score": round(100 * sum(checks.values()) / len(checks))}


@app.get("/api/e2e")
def e2e_results():
    import json as _json
    base = Path(__file__).resolve().parents[1] / "scratch" / "openjev"
    out = {}
    for name in ("e2e14", "e2e_rerun"):
        f = base / f"{name}.json"
        out[name] = {sid: _score(sid, x) for sid, x in _json.loads(f.read_text()).items()} if f.exists() else {}
    runs = [r for r in out.values() if r]
    latest = {**out["e2e14"], **out["e2e_rerun"]}
    out["overall"] = {"before": round(sum(s["score"] for s in out["e2e14"].values()) / max(1, len(out["e2e14"]))),
                      "after": round(sum(s["score"] for s in latest.values()) / max(1, len(latest))),
                      "situations": len(latest)} if runs else None
    return out


@app.get("/api/graph/{rid}")
def context_graph(rid: str):
    """Context graph around one guest: Arbio's linked records + FixFlow's live layer, with what the AI used."""
    if rid not in engine.reservations:
        raise HTTPException(404, "unknown reservation")
    from . import graph
    return graph.build(engine, rid)


# ---------------------------------------------------------------- Playbook Ledger + team profile cards
from . import autonomy, ledger  # noqa: E402


@app.get("/api/rulebook")
def rulebook():
    """The rulebook as the dashboard shows it: team cards (degrees of freedom) + the rule ledger."""
    return {"teams": autonomy.cards(), "capabilities": autonomy.CAPABILITIES, "ledger": ledger.view(),
            "limits_note": autonomy.AMOUNTS_ARE_OURS}


# ---------------------------------------------------------------- read-only public mirror
# Only what is mounted here is reachable beyond the tailnet. Every route is a GET: the live demo
# can be watched from anywhere, and changed from nowhere.
STATIC_DIR = Path(__file__).parent / "static"


def _ro_asset(name: str, media: str):
    f = STATIC_DIR / name
    if not f.is_file():
        raise HTTPException(404, "not found")
    return Response(f.read_text(), media_type=media)


@app.get("/public/ops", response_class=HTMLResponse)
def public_ops():
    """The operations dashboard, read-only: it reads /public/api/* and every control that would
    change something is disabled in the page itself."""
    html = (STATIC_DIR / "ops.html").read_text()
    html = html.replace("<head>", '<head>\n<script>window.FIXFLOW_READONLY=true;</script>', 1)
    html = html.replace('src="/static/', 'src="/public/static/')
    return HTMLResponse(html)


@app.get("/public/static/{name}")
def public_static(name: str):
    if name not in ("flow.js", "cgraph.js"):
        raise HTTPException(404, "not found")
    return _ro_asset(name, "application/javascript")


@app.get("/public/api/state")
def public_state():
    return engine.snapshot()


@app.get("/public/api/situations")
def public_situations():
    return situations()


@app.get("/public/api/e2e")
def public_e2e():
    return e2e_results()


@app.get("/public/api/graph/{rid}")
def public_graph(rid: str):
    return context_graph(rid)


@app.get("/public/api/onboarding")
def public_onboarding():
    return onboarding()


@app.get("/public/api/inbox")
def public_inbox():
    return ops_inbox()


@app.get("/public/api/knowledge/audit")
def public_knowledge_audit():
    return knowledge_drift()


@app.get("/public/api/services")
def public_services():
    return service_catalogue()


# the read-only mirror of the watch. GETs only; every write is refused in the page and absent here.
@app.get("/public/api/watch")
def public_watch(hours: int = 14):
    return watch_state(hours)


@app.get("/public/api/watch/may-say")
def public_may_say(function: str, elapsed: int = 0, payload: str = ""):
    return pace_may_say(function, elapsed, payload)


@app.get("/public/api/day")
def public_day(person: str | None = None):
    return day_state(person)


@app.get("/public/api/booking/screen")
def public_booking_screen(unit_id: str, nights: int = 2, guests: int = 4):
    return booking_screen(unit_id, nights, guests)


@app.get("/public/api/booking/units")
def public_booking_units():
    return booking_units()


@app.get("/public/api/rulebook")
def public_api_rulebook():
    return public_rulebook()


@app.get("/public/rulebook")
def public_rulebook():
    """Read-only mirror of the rulebook for the deployed site. Only this path is exposed on the public
    funnel: the edit, amend and reset endpoints stay on the tailnet so the live demo cannot be changed
    from outside."""
    return {"teams": autonomy.cards(), "capabilities": autonomy.CAPABILITIES, "ledger": ledger.view(),
            "limits_note": autonomy.AMOUNTS_ARE_OURS, "read_only": True}


@app.get("/public/health")
def public_health():
    return {"ok": True, "now": engine.now().isoformat(), "cases": len(engine.cases),
            "tickets": len(engine.tickets)}


class CardEdit(BaseModel):
    by: str = "ops"
    may: list[str] | None = None
    may_not: list[str] | None = None
    limits: dict[str, float] | None = None


@app.patch("/api/rulebook/teams/{team}")
def edit_card(team: str, e: CardEdit):
    """A human changes a team's degrees of freedom; it takes effect on the next decision."""
    res = autonomy.edit(team, e.by, e.may, e.may_not, e.limits)
    if not res.get("ok"):
        raise HTTPException(400, res.get("error", "bad request"))
    engine.activity.append({"at": engine.now().isoformat(), "rid": None, "agent": "governance", "tool": "card_edited",
                            "input": {"team": team, "by": e.by}, "result": {"ok": True}})
    engine.version += 1
    return res


class Amendment(BaseModel):
    answer: str
    by: str = "ops"
    case_id: str | None = None


@app.post("/api/rulebook/rules/{rule_id}/amend")
def amend_rule(rule_id: str, a: Amendment):
    """A named decider settles an open question; it becomes a rule with provenance and the debt clears."""
    res = ledger.amend(rule_id, a.answer, a.by, a.case_id)
    if not res.get("ok"):
        raise HTTPException(404, res.get("error", "unknown rule"))
    engine.activity.append({"at": engine.now().isoformat(), "rid": None, "agent": "governance", "tool": "rule_amended",
                            "input": {"rule": rule_id, "by": a.by}, "result": {"ok": True}})
    engine.version += 1
    return res


@app.post("/api/rulebook/reset")
def reset_rulebook():
    autonomy.reset()
    ledger.AMEND.unlink(missing_ok=True)
    ledger.load_amendments()
    ledger._debt.clear()
    engine.version += 1
    return {"ok": True}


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
    from . import logistics as _lg
    snap["live_calls"] = sorted(set(video_calls.active()) | set(_lg.live_guest_calls))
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
    services.reset()
    ledger._debt.clear()
    engine.reset()
    video_calls.reset()
    return {"ok": True}
