"""Who may decide what, tonight: night orders, whose problem it is, and consent before the money moves.

Three mechanisms that all answer the same question from different directions.

NIGHT ORDERS, from naval watchkeeping. A ship has standing orders that always hold, and night orders
the captain writes for one watch and the officer initials before taking it. Half of Arbio's written
rules cannot settle a case alone, and the people who could are asleep. So before the watch, a decider
signs orders covering the rules tonight's arrivals actually put at risk — and that signature is
delegated authority with an expiry, not a permanent rule change.

WHOSE PROBLEM, because not every fault is ours to fix. The hot water in the front building belongs to
the Hausverwaltung and we do not hold the boiler-room key. A EUR 4,380 boiler is the owner's capital
decision. A fix that was already declined in writing should not be ordered again by an agent that
never read the letter. The honest verdicts include "not ours" and "already refused".

SECOND CONSENT, from veterinary practice, where the ceiling is stated in advance and crossing it needs
a fresh, recorded agreement rather than an explanation afterwards. An estimate is issued the moment a
case will cost money, and when the running total is about to cross a team's limit the work stops and
the named approver is asked again, with both options and what each costs.
"""
from __future__ import annotations

import itertools
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from .obs import log

# ---------------------------------------------------------------- night orders
_order_ids = itertools.count(1)
orders: dict[str, "NightOrder"] = {}


@dataclass
class NightOrder:
    """Authority a named person grants for one period, over one unsettled rule."""
    id: str
    rule_id: str
    question: str
    grant: str                      # what the agent may now do without asking
    signed_by: str
    signed_at: str
    valid_from: str
    valid_to: str
    scope: str = "all"              # all | a unit id | a building id
    used: list[str] = field(default_factory=list)   # case ids it authorised

    def live(self, when: datetime) -> bool:
        return self.valid_from <= when.isoformat() <= self.valid_to


def draft(engine, hours: int = 14) -> dict:
    """What tonight actually needs signing, based on who is arriving and which rules they touch."""
    from . import ledger
    now = engine.now()
    until = now + timedelta(hours=hours)
    arriving = [r for r in engine.reservations.values()
                if r.get("check_in") and now <= r["check_in"] <= until]
    book = ledger.view()
    # one contradiction, one signature: rules posing the same question are grouped, so the decider
    # is not asked the same thing four times in a row
    risky: list[dict] = []
    by_question: dict[str, dict] = {}
    for r in book["rules"]:
        if r["status"] not in ("contested", "gap") or r.get("scope") == "internal" or r.get("amendments"):
            continue
        key = ledger.question_key(r)
        first = by_question.get(key)
        if first is None:
            by_question[key] = r
            risky.append(r)
        else:
            first.setdefault("also", []).append(r["id"])
    return {
        "watch": {"from": now.isoformat(timespec="minutes"), "to": until.isoformat(timespec="minutes")},
        "arrivals": len(arriving),
        "unsettled_rules_in_play": len(risky),
        # the honest pair: five questions standing in for twenty-one written lines
        "rules_behind_them": len(risky) + sum(len(r.get("also", [])) for r in risky),
        "proposed": [{
            "rule_id": r["id"],
            "question": r.get("note") or r["if"],
            "decider": r.get("decider") or "Property Management",
            "quote": r["source"]["quote"][:200],
            "also_settles": r.get("also", []),
            "suggest": "Grant the agent authority to take the reversible option and tell the guest, "
                       "or withhold it and be called.",
        } for r in risky[:6]],
        "already_signed": [o.__dict__ for o in orders.values() if o.live(now)],
    }


def sign(engine, rule_id: str, grant: str, by: str, hours: int = 14, scope: str = "all") -> dict:
    """A named person takes the watch for this rule. Authority expires; it does not become a rule."""
    now = engine.now()
    o = NightOrder(id=f"NO-{next(_order_ids):03d}", rule_id=rule_id, question="", grant=grant[:300],
                   signed_by=by, signed_at=now.isoformat(timespec="minutes"),
                   valid_from=now.isoformat(), valid_to=(now + timedelta(hours=hours)).isoformat(),
                   scope=scope)
    from . import ledger
    rule = next((r for r in ledger.view()["rules"] if r["id"] == rule_id), None)
    o.question = (rule or {}).get("note") or (rule or {}).get("if", "")
    orders[o.id] = o
    log("authority", "night_order_signed", order=o.id, rule=rule_id, by=by, hours=hours)
    return {"ok": True, "order": o.__dict__}


def authority_for(engine, rule_id: str, case_id: str | None = None) -> NightOrder | None:
    """Is somebody's signature covering this rule right now?"""
    now = engine.now()
    for o in orders.values():
        if o.rule_id == rule_id and o.live(now):
            if case_id and case_id not in o.used:
                o.used.append(case_id)
            return o
    return None


# ---------------------------------------------------------------- whose problem is it
THIRD_PARTY = {
    "building_management": ("the building management", "shared systems, the lift, the heating plant, "
                                                       "the front door, common areas"),
    "owner": ("the apartment's owner", "capital spend, replacing equipment, anything structural"),
    "platform": ("the booking platform", "payouts, invoices, a dispute raised on their channel"),
    "guest": ("the guest themselves", "their own property, their own travel"),
}


def ownership(engine, case, history_prior: dict | None = None) -> dict:
    """Whose problem is this, before deciding what to do about it.

    Returns a verdict the loop respects, including the two honest ones nobody builds: it is not ours,
    and it has already been refused.
    """
    from . import inbox
    r = engine.reservations.get(case.reservation_id) or {}
    unit = engine.units.get(r.get("unit_id"), {})
    ctype = case.type

    shared = ctype in ("heating", "hot_water", "noise", "access") and _is_shared(engine, case)
    if shared:
        mail = [i for i in inbox.read(engine.now().date())
                if i.kind == "works_notice" and r.get("unit_id") in i.units]
        return {
            "owner": "building_management", "verdict": "not_ours",
            "label": THIRD_PARTY["building_management"][0],
            "why": "this is a shared system in the building, not something inside the flat",
            "we_still_do": "tell the guest honestly, chase the building, and make the wait bearable",
            "evidence": [{"mail": m.subject, "received": m.received} for m in mail[:2]],
            "blocked_because": _no_key(unit),
        }

    refused = _already_refused(engine, case, history_prior)
    if refused:
        return {"owner": "owner", "verdict": "already_refused",
                "label": THIRD_PARTY["owner"][0],
                "why": "this exact fix was declined in writing before; ordering it again wastes "
                       "everyone's time and the guest's patience",
                "we_still_do": "say what was decided and offer what we can actually give",
                "evidence": refused}

    return {"owner": "arbio", "verdict": "ours", "label": "us",
            "why": "inside the flat and within what we run", "we_still_do": "fix it", "evidence": []}


def _is_shared(engine, case) -> bool:
    from . import inbox
    r = engine.reservations.get(case.reservation_id) or {}
    for item in inbox.read(engine.now().date()):
        if item.kind == "works_notice" and r.get("unit_id") in item.units:
            return True
    return False


def _no_key(unit: dict) -> str | None:
    text = " ".join(str(v) for v in unit.values() if isinstance(v, str)).lower()
    if "no key" in text or "kein schlüssel" in text or "boiler room" in text:
        return "we do not hold a key to that room"
    return None


def _already_refused(engine, case, prior: dict | None) -> list[dict]:
    """A fix the owner declined in writing, found in what the records actually say."""
    out = []
    for j in (prior or {}).get("jobs", []):
        note = (j.get("notes") or "").lower()
        if any(w in note for w in ("declined", "abgelehnt", "refused", "owner says", "not approved",
                                   "will look", "spring 2027", "no budget")):
            out.append({"when": j.get("when"), "what": j.get("name"), "note": j.get("notes", "")[:200]})
    return out


# ---------------------------------------------------------------- consent before the money moves
_estimates: dict[str, dict] = {}


def estimate(engine, case, low: float, high: float, what: str) -> dict:
    """State the ceiling in advance, in writing, the moment a case will cost money."""
    _estimates[case.id] = {"case": case.id, "low": float(low), "high": float(high), "what": what,
                           "issued": engine.now().isoformat(timespec="minutes"),
                           "committed": 0.0, "consents": []}
    case.log(f"Estimate issued: {what}, EUR {low:.0f} to {high:.0f}")
    log("authority", "estimate", case=case.id, low=low, high=high)
    return _estimates[case.id]


def would_cross(engine, case, add: float, team: str) -> dict:
    """Before committing more money: does this cross what that team may approve?"""
    from . import autonomy
    est = _estimates.get(case.id)
    running = (est or {}).get("committed", 0.0)
    total = running + float(add)
    card = autonomy.cards().get(team, {})
    limit = float((card.get("limits") or {}).get("spend_eur", 0))
    crossing = total > limit
    return {
        "running": running, "adding": float(add), "total": total, "limit": limit,
        "team": card.get("label", team), "crosses": crossing,
        "approver": autonomy._who_may("approve_spend", total) if crossing else None,
        "ask": ("The work so far comes to EUR {:.0f} and the next step takes it to EUR {:.0f}, which is "
                "over {}'s limit of EUR {:.0f}. Approve the full amount, or stop at what is done and "
                "tell the guest what that leaves them with?").format(running, total,
                                                                      card.get("label", team), limit)
        if crossing else None,
    }


def consent(engine, case_id: str, by: str, approved: float, note: str = "") -> dict:
    """A recorded second agreement, which is the only thing that lets the work continue."""
    est = _estimates.get(case_id)
    if not est:
        return {"ok": False, "error": "no estimate was issued for this case"}
    est["committed"] = float(approved)
    est["consents"].append({"by": by, "at": datetime.now().isoformat(timespec="minutes"),
                            "approved_to": float(approved), "note": note[:200]})
    log("authority", "second_consent", case=case_id, by=by, approved=approved)
    return {"ok": True, **est}


def view(engine) -> dict:
    now = engine.now()
    return {"night_orders": [o.__dict__ for o in orders.values()],
            "live_orders": [o.__dict__ for o in orders.values() if o.live(now)],
            "estimates": list(_estimates.values())}


def reset() -> None:
    orders.clear()
    _estimates.clear()
