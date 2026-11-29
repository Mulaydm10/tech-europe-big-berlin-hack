"""Whether a flat may be let tonight, and in what order it gets cleaned.

THE PLACARD, from aviation's minimum equipment list. An aircraft may fly with specific things broken,
but only under a category with a hard clock (B is 72 hours, C is 240, D is 2880), signed, and with a
placard in the cockpit so the next crew knows. The source is blunt that it is "not a 'free pass'". The
same thing is missing here: a dishwasher recorded as broken in October is simply still broken, and the
next guest discovers it. A deferral becomes a typed object with an expiry, a disclosure the next guest
is owed, and an end state that takes the unit off sale rather than sending another reminder.

THE BOOKING WE SHOULD NOT TAKE. The flat with the best rating in the portfolio is also three noise
complaints into a year, in a house whose rules allow a formal warning after the third. The gate belongs
at the front door, not in the apology afterwards. And the two written sources disagree about the number,
which is exactly what a contested rule is for: the system refuses to guess and asks.

ORDER OF OPERATIONS, for the cleaner. Every job in a day carries the same scheduled time, so the order
is invented on the doorstep by somebody who cannot see the arrivals board. Cleans have finished after
the guest was due. The fix is not a new app: it is a list, in the right order, in her language.
"""
from __future__ import annotations

import itertools
import json
import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path

from .obs import log

ROOT = Path(__file__).resolve().parents[1]
D = ROOT / "data" / "arbio"

# How long a thing may stay broken before the flat stops being lettable, borrowed wholesale.
CATEGORIES = {
    "A": (24, "must be fixed now; specific conditions apply"),
    "B": (72, "three days"),
    "C": (240, "ten days"),
    "D": (2880, "four months"),
}
# What kind of fault sits in which category. Anything that makes a flat unfit is A.
BY_FAULT = {
    "heating": "A", "hot_water": "A", "leak": "A", "access": "A", "mould": "B", "pests": "A",
    "wifi": "B", "appliance": "C", "dirty": "A", "noise": "C", "other": "C",
}
# What the next guest is owed, in their words, when the flat is let with this deferred.
DISCLOSURE = {
    "wifi": "The internet in this flat is being repaired. We will tell you the moment it is back.",
    "appliance": "One appliance in the flat is out of service and being repaired: {what}.",
    "noise": "Building work is going on nearby during the day.",
    "mould": "A damp patch in the bathroom is being treated; the treatment is already underway.",
}

_ids = itertools.count(1)
placards: dict[str, "Placard"] = {}


@dataclass
class Placard:
    id: str
    unit_id: str
    what: str
    category: str
    opened: str
    expires: str
    signed_by: str
    disclosure: str
    case_id: str | None = None
    state: str = "open"            # open | cleared | expired
    history: list[str] = field(default_factory=list)

    def overdue(self, now: datetime) -> bool:
        return self.state == "open" and now.isoformat() > self.expires


def defer(engine, unit_id: str, what: str, fault: str, by: str, case_id: str | None = None) -> dict:
    """Record that a flat is being let with something broken, with a clock on it."""
    cat = BY_FAULT.get(fault, "C")
    hours, plain = CATEGORIES[cat]
    now = engine.now()
    p = Placard(id=f"PL-{next(_ids):03d}", unit_id=unit_id, what=what[:160], category=cat,
                opened=now.isoformat(timespec="minutes"),
                expires=(now + timedelta(hours=hours)).isoformat(timespec="minutes"),
                signed_by=by, case_id=case_id,
                disclosure=DISCLOSURE.get(fault, "Something in the flat is being repaired: {what}")
                .format(what=what[:80]))
    p.history.append(f"{now:%d %b %H:%M} deferred as category {cat} ({plain}) by {by}")
    placards[p.id] = p
    log("lettable", "deferred", placard=p.id, unit=unit_id, category=cat, hours=hours)
    return {"ok": True, "placard": p.__dict__, "category_means": plain}


def clear(engine, placard_id: str, by: str) -> dict:
    p = placards.get(placard_id)
    if not p:
        return {"ok": False, "error": "unknown placard"}
    p.state = "cleared"
    p.history.append(f"{engine.now():%d %b %H:%M} cleared by {by}")
    log("lettable", "cleared", placard=placard_id, by=by)
    return {"ok": True, "placard": p.__dict__}


def sweep(engine) -> dict:
    """What has run out of time. An expired deferral takes the flat off sale; it does not nag."""
    now = engine.now()
    expired = []
    for p in placards.values():
        if p.overdue(now):
            p.state = "expired"
            p.history.append(f"{now:%d %b %H:%M} time ran out; unit off sale until fixed")
            expired.append(p.__dict__)
            log("lettable", "expired", placard=p.id, unit=p.unit_id, category=p.category)
    return {"expired": expired, "off_sale": sorted({p["unit_id"] for p in expired})}


def open_loops(engine) -> list[dict]:
    """Things the records show were never finished, which is what a placard should have held."""
    out = []
    try:
        jobs = json.loads((D / "cleaning_and_repairs.json").read_text())
    except (OSError, ValueError):
        return out
    phrases = ("no date", "unknown", "waiting for", "warten auf", "follows by email", "kein termin",
               "to be confirmed", "noch offen", "maybe 1 to 2 weeks")
    for j in jobs:
        note = (j.get("notes") or "")
        if note and any(p in note.lower() for p in phrases):
            out.append({"job": j.get("jobId"), "unit": j.get("unitResourceId"),
                        "what": j.get("name"), "note": note[:200],
                        "since": (j.get("finishedAt") or j.get("scheduledDate") or "")[:10],
                        "nobody_owns_it": True})
    return out


def state(engine) -> dict:
    now = engine.now()
    live = [p.__dict__ | {"overdue": p.overdue(now)} for p in placards.values() if p.state == "open"]
    return {"placards": [p.__dict__ for p in placards.values()], "open": live,
            "off_sale": sorted({p.unit_id for p in placards.values() if p.state == "expired"}),
            "open_loops": open_loops(engine)}


# ---------------------------------------------------------------- the booking we should not take
# The threshold is written in German, as an ordinal, inside a Hausordnung. Numbers in words.
_ORDINALS = {"ersten": 1, "erste": 1, "first": 1, "one": 1, "1": 1,
             "zweiten": 2, "zweite": 2, "second": 2, "two": 2, "2": 2,
             "dritten": 3, "dritte": 3, "third": 3, "three": 3, "3": 3,
             "vierten": 4, "fourth": 4, "four": 4, "4": 4}
_THRESHOLD = re.compile(
    r"\b(" + "|".join(sorted(_ORDINALS, key=len, reverse=True)) + r")\w*\b"
    r"[^.]{0,60}?\b(beschwerde\w*|complaints?)\b[^.]{0,80}?"
    r"\b(abmahnung|warning|verwarnung|kündigung|termination)\b",
    re.I)


def _written_threshold(unit_id: str) -> list[dict]:
    """What the operator's own house rules say about how many complaints are survivable.

    Scoped the way Arbio scopes articles: a Hausordnung attached to the property speaks for every
    flat beneath it. Returns one row per written source, so a disagreement stays visible.
    """
    from . import knowledge_audit
    found = []
    for art in knowledge_audit._load("knowledge.json"):
        rev = art.get("latestRevision") or {}
        body = str(rev.get("bodyMarkdown") or rev.get("body") or "")
        if unit_id not in knowledge_audit._units_for(art):
            continue
        for m in _THRESHOLD.finditer(body):
            found.append({"article": rev.get("title") or art.get("resourceId"),
                          "after": _ORDINALS[m.group(1).lower()],
                          "then": m.group(3),
                          "quote": " ".join(m.group(0).split())[:220]})
    return found


def _clip(text: str, n: int) -> str:
    """Quoted evidence stops at a word, not mid-syllable; a cut is marked as a cut."""
    flat = " ".join((text or "").split())
    if len(flat) <= n:
        return flat
    return flat[:flat.rfind(" ", 0, n)].rstrip(",.;:") + " \u2026"


def _complaints_on_record(engine, unit_id: str, within_days: int = 365) -> list[dict]:
    """Complaints against our guests in this flat, from the two places they actually land:
    the operations mailbox (where a Hausverwaltung writes) and the job history."""
    from . import history, inbox
    today = engine.now().date()
    out: list[dict] = []
    for item in inbox.read(today):
        if item.kind != "complaint_about_us" or unit_id not in item.units:
            continue
        # the detail that changes the decision is usually in the body, not the subject line
        body = next((str(m.get("body") or "") for m in json.loads((D / "emails.json").read_text())
                     if str(m.get("subject") or "") == item.subject), "")
        out.append({"on": (item.received or "")[:10], "what": item.subject,
                    "from": item.sender, "source": "operations mailbox",
                    "police": bool(re.search(r"polizei|police", item.subject + " " + body, re.I)),
                    "said": _clip(body, 240)})
    for j in history.for_unit(unit_id, "noise", limit=8):
        if j["when"] and (today - j["when"]).days <= within_days:
            out.append({"on": j["when"].isoformat(), "what": j["name"],
                        "from": j.get("department") or "", "source": "job history", "police": False})
    out.sort(key=lambda x: x["on"], reverse=True)
    return out


def screen_booking(engine, unit_id: str, nights: int, guests: int, arrival: date | None = None) -> dict:
    """Should we take this booking at all? The check belongs before the stay, not in the apology after.

    Nothing here is guessed. A flag names its evidence, and when the written sources disagree about
    the threshold the gate refuses to pick a number and hands the decision to a person.
    """
    unit = engine.units.get(unit_id, {})
    complaints = _complaints_on_record(engine, unit_id)
    thresholds = _written_threshold(unit_id)
    limits = sorted({t["after"] for t in thresholds})

    flags = []
    if complaints:
        police = [c for c in complaints if c["police"]]
        flags.append({"flag": "complaint on record",
                      "detail": f"{len(complaints)} complaint(s) about this flat in the last year"
                                + (", one with the police called" if police else ""),
                      "evidence": [f"{c['on']} · {c['what']}" for c in complaints[:3]]})
    if guests >= 6:
        flags.append({"flag": "party shape", "detail": f"{guests} guests for {nights} night(s)",
                      "evidence": []})
    elif nights <= 2 and guests >= 4:
        flags.append({"flag": "party shape", "detail": f"short stay, {guests} guests over {nights} night(s)",
                      "evidence": []})

    headroom = None
    if limits and complaints:
        nearest = min(limits)
        headroom = {"allowed": nearest, "on_record": len(complaints),
                    "left": max(nearest - len(complaints), 0),
                    "then": thresholds[0]["then"]}

    contested = None
    if len(limits) > 1:
        contested = {"question": "how many complaints before the owner is warned",
                     "sources_disagree": [{"article": t["article"], "after": t["after"]} for t in thresholds],
                     "so": "we do not guess; the decision goes to a person"}

    log("lettable", "booking_screened", unit=unit_id, guests=guests, nights=nights,
        flags=len(flags), complaints=len(complaints))
    return {
        "unit": unit.get("name") or unit_id,
        "unit_id": unit_id,
        "take_it": not flags,
        "flags": flags,
        "complaints": complaints,
        "written_threshold": thresholds,
        "headroom": headroom,
        "contested": contested,
        "ask": ("This flat has a complaint on record and this booking looks like the one that caused it. "
                "Take it, take it with the house rules in writing, or decline?") if flags else None,
        "options": [
            {"key": "take", "label": "Take it", "costs": "nothing now"},
            {"key": "take_with_note", "label": "Take it, house rules in writing",
             "costs": "one message before arrival", "reversible": True},
            {"key": "decline", "label": "Decline", "costs": f"{nights} night(s) of revenue",
             "reversible": False},
        ] if flags else [],
        "decider": "Guest Experience",
    }


# ---------------------------------------------------------------- the cleaner's running order
def running_order(engine, person: str | None = None, day: date | None = None) -> dict:
    """Today's cleans, in the order the arrivals board says they should happen."""
    day = day or engine.now().date()
    try:
        jobs = json.loads((D / "cleaning_and_repairs.json").read_text())
        res = json.loads((D / "reservations.json").read_text())
    except (OSError, ValueError):
        return {"jobs": []}

    arrivals: dict[str, list[dict]] = {}
    for r in res:
        a = str(r.get("arrivalDate") or "")[:10]
        if a == day.isoformat():
            arrivals.setdefault(r.get("unitResourceId"), []).append(
                {"guest": (r.get("guest") or {}).get("fullName", "guest"),
                 "at": r.get("checkInTime") or "15:00"})

    todo = []
    for j in jobs:
        if str(j.get("scheduledDate") or "")[:10] != day.isoformat():
            continue
        if j.get("department") != "housekeeping":
            continue
        who = ", ".join(a.get("name", "") if isinstance(a, dict) else str(a)
                        for a in (j.get("assignees") or []))
        if person and person.lower() not in who.lower():
            continue
        unit = j.get("unitResourceId")
        arriving = arrivals.get(unit) or []
        todo.append({
            "job": j.get("jobId"), "unit": unit,
            "unit_name": (engine.units.get(unit) or {}).get("name", unit),
            "what": j.get("name"), "status": j.get("status"), "assignee": who,
            "someone_arriving": bool(arriving),
            "arrives_at": arriving[0]["at"] if arriving else None,
            "guest": arriving[0]["guest"] if arriving else None,
        })

    # the order is: somebody is arriving, earliest first; then the rest
    todo.sort(key=lambda t: (not t["someone_arriving"], t["arrives_at"] or "23:59"))
    for i, t in enumerate(todo, 1):
        t["order"] = i
        t["why"] = (f"{t['guest']} arrives at {t['arrives_at']}" if t["someone_arriving"]
                    else "nobody arriving today")
    at_risk = [t for t in todo if t["someone_arriving"] and t["status"] == "not_started"]
    return {"day": day.isoformat(), "person": person, "jobs": todo,
            "with_an_arrival": sum(1 for t in todo if t["someone_arriving"]),
            "at_risk": at_risk,
            "say_it": _spoken(todo)}


def _spoken(todo: list[dict]) -> str:
    """The same list, as it would be read out to somebody holding a mop."""
    if not todo:
        return "Nothing scheduled for you today."
    lines = ["Here is today's order."]
    for t in todo[:6]:
        lines.append(f"{t['order']}. {t['unit_name']}"
                     + (f", guest arrives {t['arrives_at']}." if t["someone_arriving"] else ", no arrival."))
    return " ".join(lines)


def reset() -> None:
    placards.clear()
