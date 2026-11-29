"""Ticket worker: works a ticket as far as it can, by phone, until a human owns it with a confirmed plan.

For every open technician / Property Management ticket whose owner we can reach:
  1. call the owner, brief them (Gemini writes it, Gradium speaks it) and ask the one question that moves the
     ticket forward (technician: "when can you be there?"; Property Management: "do you take it / approve?");
  2. listen to the answer (Vonage speech) and extract the commitment: time, cost, conditions (Gemini, with a
     plain fallback);
  3. update the ticket: status in progress, deadline = the confirmed time, a note with exactly what was said;
  4. tell the guest ONLY what is confirmed; a surcharge or anything over budget goes to Property Management
     for approval first (Arbio's rule), and the guest hears "being confirmed" until then;
  5. no answer -> retry once after 15 minutes, then re-route to the next person on duty and work it again.
The Watcher loop drives it (loops.tick -> ticket_worker.tick), so it runs whether or not the guest is on a call.
"""
from __future__ import annotations

import asyncio
import os
import re
import secrets
import time
from datetime import datetime, timedelta

from . import llm, logistics, phone

TEAMS = ("technician", "property_management")
RETRY_MIN = 15
jobs: dict[str, dict] = {}   # call token -> {ticket, attempt, person, at}


def _question(team: str) -> str:
    if team == "technician":
        return ("When can you be at the apartment? Please say a time, and any extra cost like a weekend surcharge.")
    return "Can you take this and decide the next step? Please tell me what you will do and by when."


def _state(tk) -> dict:
    return tk.__dict__.setdefault("_worker", {"attempts": 0, "status": "idle", "next_try": None})


def eligible(engine, tk) -> bool:
    w = _state(tk)
    return (tk.team in TEAMS and tk.status == "open" and w["status"] in ("idle", "retry")
            and bool(logistics.phone_for(tk.assignee)) and phone.configured()
            and not any(b["ticket"] == tk.id for b in logistics.briefs.values()))


def brief_on_arrival(engine, tid: str) -> dict:
    """Call whoever is about to start work and tell them what they are walking into.

    Different call from the one that asks "can you take this": by now the job is theirs, so the point
    is that nobody arrives cold. They hear the flat's own history, what the guest already tried, what
    not to ask again, and how to reach the guest.
    """
    tk = engine.tickets.get(tid)
    if not tk:
        return {"ok": False, "error": "unknown ticket"}
    case = engine.cases[tk.case_id]
    rid = case.reservation_id
    r = engine.reservations[rid]
    number = logistics.phone_for(tk.assignee)
    if not number:
        return {"ok": False, "error": f"no phone number for {tk.assignee}"}
    if _state(tk).get("arrival_briefed"):
        return {"ok": True, "skipped": "already briefed on arrival"}

    from . import history, repair
    unit = engine.units[r["unit_id"]]
    past = history.prior(engine, r["unit_id"], case.type)
    tried = repair.tried(case)
    lines = [f"Hello {tk.assignee.split()[0]}, this is the Arbio assistant with the details for "
             f"{unit['name']} before you start."]
    lines.append(f"The guest is {r['guest_name']}. The problem is "
                 f"{engine.playbook['cases'][case.type]['label']}.")
    if tried:
        lines.append("Please do not ask them to repeat what they have already done: "
                     + "; ".join(t.split(" -> ")[0] for t in tried[:3]) + ".")
    if past:
        lines.append("This flat has history. " + past["summary"].split(";")[0] + ".")
        if past["is_recurring"]:
            lines.append("It has come back more than once, so please treat it as a proper repair "
                         "rather than a reset.")
    if r.get("guest_phone"):
        lines.append("You can reach the guest on the number in the ticket.")
    lines.append("Thank you.")
    brief = " ".join(lines)

    token = secrets.token_urlsafe(12)
    ncco = [*asyncio.run(phone.say(brief, "en"))]
    frm = os.environ.get("VONAGE_FROM_NUMBER")
    res = logistics._post_call({"to": [{"type": "phone", "number": phone.normalize(number)}], "ncco": ncco,
                                **({"from": {"type": "phone", "number": phone.normalize(frm)}} if frm
                                   else {"random_from_number": True}),
                                "event_url": [f"{phone.PUBLIC}/api/phone/work/{token}/event"]})
    ok = res.get("status") in (200, 201)
    _state(tk)["arrival_briefed"] = True
    tk.log(("Briefed " + tk.assignee + " on arrival" if ok else f"Arrival brief failed: {res}"), "worker")
    log("worker", "arrival_brief", ticket=tid, person=tk.assignee, ok=ok,
        had_history=bool(past), tried_steps=len(tried))
    return {"ok": ok, "brief": brief, "called": tk.assignee, "detail": res}


def work(engine, tid: str, why: str = "new ticket") -> dict:
    """Call the ticket owner with a brief and a question; the answer comes back to /api/phone/work/{token}."""
    tk = engine.tickets[tid]
    rid = engine.cases[tk.case_id].reservation_id
    number = logistics.phone_for(tk.assignee)
    if not number:
        return {"ok": False, "error": f"no phone number for {tk.assignee}"}
    w = _state(tk)
    w["attempts"] += 1
    w["status"] = "calling"
    token = secrets.token_urlsafe(12)
    brief = logistics.write_brief(engine, rid, tk)
    ncco = [*asyncio.run(phone.say(brief, "en")), *asyncio.run(phone.say(_question(tk.team), "en", cache=True)),
            {"action": "input", "type": ["speech"], "eventUrl": [f"{phone.PUBLIC}/api/phone/work/{token}"],
             "speech": {"language": "en-GB", "endOnSilence": 1.5, "maxDuration": 20, "startTimeout": 10}}]
    frm = os.environ.get("VONAGE_FROM_NUMBER")
    res = logistics._post_call({"to": [{"type": "phone", "number": phone.normalize(number)}], "ncco": ncco,
                                **({"from": {"type": "phone", "number": phone.normalize(frm)}} if frm else {"random_from_number": True}),
                                "event_url": [f"{phone.PUBLIC}/api/phone/work/{token}/event"]})
    ok = res.get("status") in (200, 201)
    jobs[token] = {"ticket": tid, "person": tk.assignee, "at": time.time(), "rid": rid}
    tk.log(f"Ticket worker called {tk.assignee} ({why}, attempt {w['attempts']})" + ("" if ok else f": failed {res}"), "worker")
    if not ok:
        w["status"] = "retry"
        w["next_try"] = engine.now() + timedelta(minutes=RETRY_MIN)
    engine.activity.append({"at": engine.now().isoformat(), "rid": rid, "agent": "worker", "tool": "call_owner",
                            "input": {"person": tk.assignee, "ticket": tid}, "result": {"ok": ok}})
    engine.version += 1
    return {"ok": ok, "token": token, "person": tk.assignee}


def extract(text: str) -> dict:
    """What did the owner commit to? Gemini first, plain parsing as the fallback."""
    out = llm._json(llm._ask(
        'Extract the commitment from a technician/manager phone answer. JSON only: {"accepted": true|false, '
        '"time": "HH:MM" or null, "day": "today"|"tomorrow"|"monday"|null, "extra_cost_eur": number or null, '
        '"needs_approval": true|false, "summary": "one short sentence"}', text, 120))
    if out and "accepted" in out:
        return out
    t = text.lower()
    m = re.search(r"\b(\d{1,2})(?:[:.](\d{2}))?\s*(am|pm|uhr|o'clock)?", t)
    hhmm = None
    if m:
        h, mi = int(m.group(1)), int(m.group(2) or 0)
        if m.group(3) == "pm" and h < 12:
            h += 12
        hhmm = f"{h:02d}:{mi:02d}" if h < 24 else None
    cost = re.search(r"(\d{2,4})\s*(?:€|eur|euro)", t)
    day = "tomorrow" if "tomorrow" in t else "monday" if "monday" in t else "today" if hhmm else None
    accepted = not re.search(r"\b(no|can't|cannot|not possible|busy)\b", t) or bool(hhmm)
    return {"accepted": accepted, "time": hhmm, "day": day, "extra_cost_eur": float(cost.group(1)) if cost else None,
            "needs_approval": bool(cost or "surcharge" in t), "summary": text.strip()[:200]}


def answered(engine, token: str, said: str) -> list[dict]:
    job = jobs.get(token)
    if not job:
        return [{"action": "talk", "text": "Thank you.", "language": "en-GB"}]
    tk = engine.tickets[job["ticket"]]
    rid = job["rid"]
    w = _state(tk)
    if not said.strip():
        w["status"] = "retry"
        w["next_try"] = engine.now() + timedelta(minutes=RETRY_MIN)
        tk.log(f"{job['person']} picked up but gave no answer; retry in {RETRY_MIN} min", "worker")
        engine.version += 1
        return [{"action": "talk", "text": "I'll call you back shortly. Thank you.", "language": "en-GB"}]
    c = extract(said)
    note = f"{job['person']} said: “{said.strip()[:200]}”"
    if not c.get("accepted"):
        w["status"] = "declined"
        tk.log(note + " -> declined; re-routing", "worker")
        _reroute(engine, tk)
        engine.version += 1
        return [{"action": "talk", "text": "Understood, I'll ask someone else. Thank you.", "language": "en-GB"}]
    tk.status = "in_progress"
    w["status"] = "committed"
    when = None
    if c.get("time"):
        h, mi = map(int, c["time"].split(":"))
        base = engine.now()
        day = {"tomorrow": 1, "monday": (7 - base.weekday()) % 7 or 7}.get(c.get("day") or "today", 0)
        when = (base + timedelta(days=day)).replace(hour=h, minute=mi)
        tk.due = when
    extra = c.get("extra_cost_eur")
    tk.log(note + f" -> in progress{f', ETA {when:%a %H:%M}' if when else ''}"
           + (f", extra cost {extra:.0f} EUR needs approval" if extra or c.get("needs_approval") else ""), "worker")
    if extra:
        from . import autonomy
        gate = autonomy.check("property_management", "approve_spend", amount=float(extra),
                              case_type=engine.cases[tk.case_id].type, case_id=tk.case_id)
        tk.log(("Rulebook: " + gate["reason"]) + ("" if gate["allowed"] else f" -> {gate.get('escalate_to')} must approve"), "worker")
    if extra or c.get("needs_approval"):
        # Arbio: costs beyond the plan need Property Management's OK before anything is promised to the guest
        pm = next((t for t in engine.tickets.values() if t.case_id == tk.case_id and t.team == "property_management"
                   and t.status != "done"), None)
        if pm:
            pm.log(f"Approval needed: {job['person']} offers {f'{when:%a %H:%M}' if when else 'a visit'}"
                   + (f" with {extra:.0f} EUR extra" if extra else ""), "worker")
        engine._host(rid, "Our technician can come, and we're confirming the details right now. I'll tell you "
                          "the exact time as soon as it's approved.", {"tag": "update", "by": "dispatcher"})
    elif when:
        engine._host(rid, f"Good news: {job['person'].split(' ')[0]} will be at the apartment {_fmt(when, engine.now())}. "
                          "I'll let you know if anything changes.", {"tag": "update", "by": "dispatcher"})
    engine.activity.append({"at": engine.now().isoformat(), "rid": rid, "agent": "worker", "tool": "committed",
                            "input": {"person": job["person"], "ticket": tk.id},
                            "result": {"eta": c.get("time"), "extra": extra, "needs_approval": bool(extra or c.get("needs_approval"))}})
    engine.version += 1
    return [{"action": "talk", "text": "Perfect, it's on the ticket and I've informed the guest. Thank you.",
             "language": "en-GB"}]


def _fmt(when: datetime, now: datetime) -> str:
    return f"today at {when:%H:%M}" if when.date() == now.date() else f"on {when:%A at %H:%M}"


def no_answer(engine, token: str, status: str) -> None:
    job = jobs.get(token)
    if not job:
        return
    tk = engine.tickets[job["ticket"]]
    w = _state(tk)
    if w["status"] != "calling":
        return
    if w["attempts"] >= 2:
        tk.log(f"{job['person']}: {status} twice -> re-routing to the next person on duty", "worker")
        _reroute(engine, tk)
    else:
        w["status"] = "retry"
        w["next_try"] = engine.now() + timedelta(minutes=RETRY_MIN)
        tk.log(f"{job['person']}: {status}; retry in {RETRY_MIN} min", "worker")
    engine.version += 1


def _reroute(engine, tk) -> None:
    from . import decision
    tried = tk.__dict__.setdefault("_tried", set())
    tried.add(tk.assignee)
    members = [m for m in engine.playbook["teams"][tk.team]["members"] if m["name"] not in tried]
    if not members:
        tk.log("Nobody else in the team to call; left for the Property Management lead", "worker")
        _state(tk)["status"] = "exhausted"
        return
    unit = engine.units[tk.unit_id]
    who, why = decision.pick_assignee(engine, tk.team, engine.cases[tk.case_id].type, unit["building_id"])
    if who in tried:
        who = members[0]["name"]
    tk.log(f"Re-routed {tk.assignee} -> {who} ({why})", "worker")
    tk.assignee = who
    w = _state(tk)
    w.update(attempts=0, status="retry", next_try=engine.now())


def tick(engine) -> list[str]:
    """Called by the Watcher loop: start or retry work on eligible tickets (one call per ticket at a time)."""
    import threading
    started = []
    now = engine.now()
    for tk in list(engine.tickets.values()):
        if not eligible(engine, tk):
            continue
        w = _state(tk)
        if w["status"] == "retry" and w["next_try"] and now < w["next_try"]:
            continue
        w["status"] = "calling"  # claim before the thread starts (no double calls)
        threading.Thread(target=work, args=(engine, tk.id, "retry" if w["attempts"] else "new ticket"), daemon=True).start()
        started.append(tk.id)
    return started
