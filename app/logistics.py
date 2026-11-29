"""Logistics on the phone: the AI calls the person who owns the work, briefs them, then merges them into the
guest's live call.

Flow (Vonage Voice):
  1. The routing loop / OpenJev has put the case on a person (e.g. Haustechnik Kowalczyk, Sophie on call).
  2. brief_and_connect(): Gemini writes a short brief from the case and tickets; the AI calls that person,
     speaks the brief (Gradium) and asks "Shall I connect you to the guest now?"
  3. Their answer arrives at /api/phone/brief/{token}. Yes -> the guest hears "I'm connecting you with ..."
     and the guest's live call is moved into a Vonage conversation that the colleague joins: merged.
     No / no answer -> logged on the ticket, the guest is told the team will follow up.

Contacts live in data/contacts.local.yaml (git-ignored: real phone numbers never enter the repo):
    Haustechnik Kowalczyk: "+49175..."
    Sophie Wendt: "+49151..."
"""
from __future__ import annotations

import asyncio
import os
import secrets
import threading
import time
from pathlib import Path

import httpx
import yaml

from . import llm, phone

ROOT = Path(__file__).resolve().parents[1]
CONTACTS_FILE = ROOT / "data" / "contacts.local.yaml"
briefs: dict[str, dict] = {}         # brief token -> {rid, ticket, person, conv, status}
live_guest_calls: dict[str, str] = {}  # reservation -> Vonage call uuid of the guest's live call


def contacts() -> dict[str, str]:
    if not CONTACTS_FILE.exists():
        return {}
    try:
        return {str(k): str(v) for k, v in (yaml.safe_load(CONTACTS_FILE.read_text()) or {}).items()}
    except Exception:  # noqa: BLE001
        return {}


def phone_for(person: str | None) -> str | None:
    if not person:
        return None
    book = contacts()
    if person in book:
        return book[person]
    first = person.split(" ")[0].lower()
    return next((v for k, v in book.items() if k.split(" ")[0].lower() == first), None)


def conversation_name(rid: str) -> str:
    return f"fixflow-{rid}"


def write_brief(engine, rid: str, ticket) -> str:
    """A 3-sentence phone brief for the person who owns the ticket (Gemini, with a plain fallback)."""
    r = engine.reservations[rid]
    unit = engine.units[r["unit_id"]]["name"]
    case = engine.cases[ticket.case_id]
    label = engine.playbook["cases"][case.type]["label"]
    from . import history, repair
    past = history.prior(engine, r["unit_id"], case.type)
    tried = repair.tried(case)
    facts = (f"Guest {r['guest_name']} in {unit}. Case: {label}. Ticket for {ticket.team}: {ticket.title}. "
             f"Priority {ticket.priority}, due {ticket.due:%H:%M}. Recent timeline: "
             + "; ".join(x["text"] for x in case.timeline[-5:]))
    if tried:
        # so nobody arrives and asks the guest to restart the thing they restarted an hour ago
        facts += ". The guest already tried: " + "; ".join(tried[:4])
    if past:
        facts += ". This flat's own history: " + past["summary"]
        if past["is_recurring"]:
            facts += ". This is a repeat, so it needs fixing properly rather than resetting again"
    text = llm._ask("You brief a colleague by phone for Arbio, a short-stay apartment operator. Three or four "
                    "short spoken sentences: who and where, what is wrong, what the guest already tried so they "
                    "do not repeat it, anything this flat has a history of, and what we need from them now. "
                    "No markdown, no IDs, nothing they cannot act on.", facts, 240)
    fallback = (f"Hi, this is the Arbio assistant. {r['guest_name']} in {unit} has an urgent issue: {label}. "
                f"We need you on it, priority {ticket.priority}.")
    if tried:
        fallback += f" The guest already tried {tried[0].split(' -> ')[0]}."
    if past and past["is_recurring"]:
        fallback += " Note this flat has had the same problem before."
    return text or fallback


def _post_call(body: dict) -> dict:
    r = httpx.post("https://api.nexmo.com/v1/calls", json=body, timeout=20,
                   headers={"Authorization": "Bearer " + phone._jwt()})
    # Vonage's own body carries a "status" too ("started"), which would overwrite the HTTP code
    # and make every successful call look like a failure. Keep ours under a key it cannot collide with.
    body = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
    return {"http": r.status_code, **body}


def brief_and_connect(engine, rid: str, ticket_id: str, auto: bool = False) -> dict:
    """Call the ticket owner, brief them, offer to merge them into the guest's call."""
    tk = engine.tickets.get(ticket_id)
    if not tk:
        return {"ok": False, "error": "unknown ticket"}
    number = phone_for(tk.assignee)
    if not number:
        return {"ok": False, "error": f"no phone number for {tk.assignee} (add it to data/contacts.local.yaml)"}
    if not phone.configured():
        return {"ok": False, "error": "Vonage not configured"}
    token = secrets.token_urlsafe(12)
    lang = "en"
    brief = write_brief(engine, rid, tk)
    has_guest_call = rid in live_guest_calls
    ask = ("Shall I connect you to the guest right now? Say yes or no." if has_guest_call
           else "Please confirm you have it by saying yes.")
    ncco = [*asyncio.run(phone.say(brief, lang)), *asyncio.run(phone.say(ask, lang, cache=True)),
            {"action": "input", "type": ["speech"], "eventUrl": [f"{phone.PUBLIC}/api/phone/brief/{token}"],
             "speech": {"language": "en-GB", "endOnSilence": 1.0, "maxDuration": 8, "startTimeout": 8}}]
    frm = os.environ.get("VONAGE_FROM_NUMBER")
    res = _post_call({"to": [{"type": "phone", "number": phone.normalize(number)}], "ncco": ncco,
                      **({"from": {"type": "phone", "number": phone.normalize(frm)}} if frm else {"random_from_number": True}),
                      "event_url": [f"{phone.PUBLIC}/api/phone/brief/{token}/event"]})
    ok = res.get("http") in (200, 201)
    briefs[token] = {"rid": rid, "ticket": ticket_id, "person": tk.assignee, "conv": conversation_name(rid),
                     "status": "calling" if ok else "failed", "brief": brief, "at": time.time(), "call": res.get("uuid")}
    tk.log(f"{'Auto: ' if auto else ''}AI called {tk.assignee} to brief them" + ("" if ok else f" (failed: {res})"), "phone")
    engine.activity.append({"at": engine.now().isoformat(), "rid": rid, "agent": "logistics", "tool": "brief_call",
                            "input": {"person": tk.assignee, "ticket": ticket_id}, "result": {"ok": ok}})
    engine.version += 1
    return {"ok": ok, "token": token, "person": tk.assignee, "brief": brief,
            "vonage": res.get("status"), "http": res.get("http"), "call": res.get("uuid")}


def merge(engine, token: str) -> list[dict]:
    """Colleague said yes: tell the guest, move the guest's live call into the conversation, add the colleague."""
    b = briefs[token]
    rid, conv = b["rid"], b["conv"]
    b["status"] = "merging"
    engine._say(rid, "host", f"I'm connecting you with {b['person'].split(' ')[0]} from our team now.",
                {"tag": "update", "by": "dispatcher"})  # the Haru bridge speaks this (Gradium) before the merge
    guest_uuid = live_guest_calls.get(rid)

    def move_guest():
        time.sleep(7)  # let the announcement play on the guest's call
        if guest_uuid:
            code = phone.transfer(guest_uuid, [{"action": "conversation", "name": conv}])
            b["status"] = "merged" if code in (200, 204) else f"merge failed ({code})"
        else:
            b["status"] = "no live guest call"
        tk = engine.tickets.get(b["ticket"])
        if tk:
            tk.log(f"{b['person']} joined the guest's call ({b['status']})", "phone")
        engine.activity.append({"at": engine.now().isoformat(), "rid": rid, "agent": "logistics", "tool": "merge",
                                "input": {"person": b["person"]}, "result": {"status": b["status"]}})
        engine.version += 1
    threading.Thread(target=move_guest, daemon=True).start()
    return [{"action": "talk", "text": "Connecting you to the guest now.", "language": "en-GB"},
            {"action": "conversation", "name": conv, "startOnEnter": True}]


def declined(engine, token: str, reason: str) -> list[dict]:
    b = briefs[token]
    b["status"] = reason
    tk = engine.tickets.get(b["ticket"])
    if tk:
        tk.log(f"{b['person']}: {reason}; follow-up stays on the ticket", "phone")
    engine.version += 1
    return [{"action": "talk", "text": "Okay, it's on your ticket. Thank you.", "language": "en-GB"}]
