"""How we speak when it matters: read-back, a declared fallback ladder, and silence around check-in.

Three borrowed mechanisms, all about the moment a message is sent rather than what it says.

READ-BACK, from air traffic control. A clearance is not accepted when the pilot says "roger"; it is
accepted when they read the numbers back and the controller confirms them. A technician saying "ja,
alles klar" has told us nothing: we do not know whether they heard the flat, the fault, the deadline or
the limit. So a dispatch stays "transmitted, not confirmed" until the items come back.

PACE, from military signal planning: primary, alternate, contingency, emergency, declared in advance
per function rather than improvised when the first one fails. The part worth stealing is that as the
channel degrades the payload narrows and the authentication strengthens — a door code typed into a chat
window is not the same act as a door code read aloud to a voice claiming to be the guest.

THE STERILE WINDOW, from the sterile flight deck rule: below ten thousand feet, nothing is said that is
not about flying the aeroplane. Every one of these 95 reservations checks in at 15:00, and most of the
message traffic is automated. Around an arrival, non-arrival traffic waits.
"""
from __future__ import annotations

import itertools
import re
from dataclasses import dataclass, field
from datetime import datetime, time, timedelta

from .obs import log

# ---------------------------------------------------------------- read-back
_rb_ids = itertools.count(1)
dispatches: dict[str, "Dispatch"] = {}


@dataclass
class Dispatch:
    """A job given to a person by voice, not accepted until they say the details back."""
    id: str
    ticket_id: str
    person: str
    items: dict                   # what they must repeat: unit, fault, deadline, limit
    state: str = "transmitted"    # transmitted | confirmed | partial | failed
    heard: dict = field(default_factory=dict)
    missing: list[str] = field(default_factory=list)
    attempts: int = 0
    at: str = ""


def expected(engine, ticket) -> dict:
    """The four things a person must repeat back before we treat the job as accepted."""
    case = engine.cases[ticket.case_id]
    r = engine.reservations[case.reservation_id]
    unit = engine.units[r["unit_id"]]
    from . import autonomy
    card = autonomy.cards().get(ticket.team, {})
    return {
        "unit": unit.get("name") or unit.get("id"),
        "fault": engine.playbook["cases"][case.type]["label"],
        "deadline": f"{ticket.due:%H:%M}",
        "limit": f"{float((card.get('limits') or {}).get('spend_eur', 0)):.0f}",
    }


def transmit(engine, ticket_id: str, person: str) -> dict:
    tk = engine.tickets[ticket_id]
    d = Dispatch(id=f"RB-{next(_rb_ids):03d}", ticket_id=ticket_id, person=person,
                 items=expected(engine, tk), at=engine.now().isoformat(timespec="minutes"))
    dispatches[d.id] = d
    tk.log(f"Dispatch transmitted to {person}; not accepted until they read it back", "dispatch")
    log("discipline", "readback_transmitted", dispatch=d.id, ticket=ticket_id, person=person)
    return {"ok": True, "dispatch": d.id, "say": _say(d.items), "expect": list(d.items)}


def _say(items: dict) -> str:
    return (f"{items['unit']}, {items['fault']}, by {items['deadline']}, "
            f"up to {items['limit']} euro without calling us. Please read that back to me.")


def hear(engine, dispatch_id: str, said: str) -> dict:
    """Did they actually repeat it, or did they just say yes?"""
    d = dispatches.get(dispatch_id)
    if not d:
        return {"ok": False, "error": "unknown dispatch"}
    d.attempts += 1
    low = " ".join((said or "").lower().split())
    heard, missing = {}, []
    for key, value in d.items.items():
        v = str(value).lower()
        token = re.sub(r"[^\w:]", "", v)[:12]
        if v and (v in low or (token and token in re.sub(r"[^\w:]", "", low))):
            heard[key] = value
        else:
            missing.append(key)
    d.heard, d.missing = heard, missing
    d.state = "confirmed" if not missing else ("partial" if heard else "failed")
    tk = engine.tickets.get(d.ticket_id)
    if tk:
        tk.log(f"Read-back from {d.person}: {d.state}"
               + (f", missing {', '.join(missing)}" if missing else ", all four items repeated"),
               "dispatch")
        if d.state == "confirmed":
            tk.status = "in_progress"
    log("discipline", "readback", dispatch=d.id, state=d.state, missing=missing, attempt=d.attempts)
    return {"ok": True, "state": d.state, "heard": heard, "missing": missing,
            "say_again": None if d.state == "confirmed"
            else "I did not get all of that. " + _say({k: d.items[k] for k in missing})}


# ---------------------------------------------------------------- PACE
@dataclass
class Rung:
    name: str
    channel: str
    carries: str                  # what may be said on this rung
    auth: str                     # how sure we must be of who we are talking to
    after_seconds: int


PACE: dict[str, list[Rung]] = {
    "reach_the_guest": [
        Rung("primary", "chat", "anything, including codes and times", "the thread itself", 0),
        Rung("alternate", "sms", "short facts, a link, no codes", "the number on the booking", 600),
        Rung("contingency", "voice", "spoken help; a code only after verifying", "one-time code (Vonage Verify)", 1800),
        Rung("emergency", "the door", "a person goes there", "in person", 5400),
    ],
    "get_access": [
        Rung("primary", "existing code", "the code they already have", "the booking", 0),
        Rung("alternate", "backup key box", "location and box code", "verified number", 300),
        Rung("contingency", "property management", "a person opens it", "staff identity", 900),
        Rung("emergency", "locksmith", "forced entry, logged and charged", "named approver", 2700),
    ],
    "reach_a_decider": [
        Rung("primary", "the named decider", "the full case", "internal", 0),
        Rung("alternate", "their team on shift", "the full case", "internal", 900),
        Rung("contingency", "a signed night order", "only what the order grants", "the signature", 1800),
        Rung("emergency", "on-call lead", "safety and money only", "internal", 3600),
    ],
}


def ladder(function: str, elapsed_seconds: int = 0) -> dict:
    """Where we are on the ladder for this function, and what we may say from here."""
    rungs = PACE.get(function)
    if not rungs:
        return {"error": f"no ladder for {function!r}", "functions": list(PACE)}
    at = rungs[0]
    for r in rungs:
        if elapsed_seconds >= r.after_seconds:
            at = r
    return {"function": function, "on": at.name, "channel": at.channel, "carries": at.carries,
            "authentication": at.auth,
            "ladder": [{"name": r.name, "channel": r.channel, "carries": r.carries,
                        "authentication": r.auth, "after_minutes": r.after_seconds // 60} for r in rungs],
            "rule": "as the channel degrades the payload narrows and the proof of identity strengthens"}


def may_say(function: str, elapsed_seconds: int, payload: str) -> dict:
    """Is this safe to say on the rung we are actually on?"""
    at = ladder(function, elapsed_seconds)
    sensitive = bool(re.search(r"\b\d{4,6}\s*#|\bcode\b|\bpassword\b|\bkey ?box\b", payload or "", re.I))
    narrow = at.get("on") in ("alternate",)
    if sensitive and narrow:
        return {"allowed": False, "on": at["on"],
                "why": "a code does not go out on this rung",
                "instead": "move to the next rung and verify who you are talking to first"}
    if sensitive and at.get("on") == "contingency":
        return {"allowed": False, "on": at["on"], "needs": "one-time code first",
                "why": "spoken codes are where impersonation happens",
                "instead": "verify the caller with a one-time code, then say it"}
    return {"allowed": True, "on": at["on"]}


# ---------------------------------------------------------------- sterile window
STERILE_FROM, STERILE_TO = time(14, 30), time(15, 45)
_held: list[dict] = []


def sterile_now(engine, rid: str) -> bool:
    """Is this flat inside the window around its own arrival?"""
    r = engine.reservations.get(rid) or {}
    now = engine.now()
    ci = r.get("check_in")
    if not ci or ci.date() != now.date():
        return False
    return STERILE_FROM <= now.time() <= STERILE_TO


def hold_or_send(engine, rid: str, text: str, urgent: bool = False) -> dict:
    """Around an arrival, only arrival traffic goes out. Everything else waits and is shown waiting."""
    if urgent or not sterile_now(engine, rid):
        return {"send": True}
    arrival_words = ("code", "key", "check-in", "checkin", "arriv", "door", "address", "wifi", "entry")
    if any(w in (text or "").lower() for w in arrival_words):
        return {"send": True, "reason": "arrival-critical"}
    item = {"rid": rid, "text": text[:300], "held_at": engine.now().isoformat(timespec="minutes"),
            "release_at": datetime.combine(engine.now().date(), STERILE_TO).isoformat(timespec="minutes")}
    _held.append(item)
    log("discipline", "sterile_hold", rid=rid, chars=len(text or ""))
    return {"send": False, "held": item,
            "why": "this flat is inside its arrival window; non-arrival messages wait until 15:45"}


def held(engine=None) -> list[dict]:
    return list(_held)


def release(engine) -> list[dict]:
    out, _held[:] = list(_held), []
    if out:
        log("discipline", "sterile_release", count=len(out))
    return out


def reset() -> None:
    dispatches.clear()
    _held.clear()
