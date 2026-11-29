"""Agent team profile cards: how far each team may act on its own, governed by the Playbook Ledger.

Every team has a card: what it MAY do, what it MAY NOT do, and its spend limit. Each entry cites the rule in
the ledger that grants or withholds it, with Arbio's verbatim wording, so the autonomy is *their* policy and
not ours. The gate is enforcement, not advice: an action is checked before it executes, and a refusal carries
the rule that refused it.

Autonomy is dynamic. When a case touches a rule the documents leave CONTESTED or a GAP, the responsible team
drops to "ask" for that case: FixFlow takes the reversible action and puts the question to the named decider.
Cards are human-editable at runtime (PATCH /api/rulebook/teams/{team}); edits are logged with who made them.
"""
from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EDITS = ROOT / "data" / "team_card_edits.json"   # human edits, kept separate from the derived defaults

# Arbio's documents deliberately leave out money ("they leave out money amounts"), so every figure
# below is ours, an illustration to make the gate demonstrable, not Arbio policy. The cards say so.
AMOUNTS_ARE_OURS = ("Arbio's documents leave out money amounts, so these limits are our illustration, "
                    "not their policy. Change them and the next decision changes with them.")

CAPABILITIES = {
    "answer": "Answer the guest with information we hold",
    "guide": "Walk the guest through self-serve steps",
    "apply_policy": "Apply a written policy without asking (e.g. late checkout when turnover allows)",
    "dispatch": "Create tickets and hand work to a team",
    "commit_time": "Promise the guest a specific time for a visit or fix",
    "commit_money": "Promise the guest money: compensation, refund, or that we pay a hotel",
    "approve_spend": "Approve a cost (surcharge, repair) up to the team's limit",
    "relocate": "Move a guest to another apartment",
    "hold_flat": "Hold a replacement apartment before it is offered",
    "enter_flat": "Enter the apartment (announced) during a stay",
    "contact_owner": "Contact the apartment owner",
    "grant_access": "Give or extend access to the apartment (codes, keys)",
}

# Derived from Arbio's HOW_WE_WORK.md. `cite` is matched against the ledger to attach the verbatim quote.
DEFAULTS: dict[str, dict] = {
    "guest_comm": {
        "label": "Guest Communication", "icon": "ph-chats-circle",
        "may": ["answer", "guide", "apply_policy", "dispatch", "approve_spend"],
        "may_not": ["commit_time", "commit_money", "relocate"],
        # petty cash so "fix first" is possible at all: a heater, towels, a cot. Anything larger
        # still waits for Property Management.
        "limits": {"spend_eur": 50, "compensation_eur": 0},
        "cite": {"may": "Fix first, compensate second", "may_not": "Compensation",
                 "limits": "Guest Communication decides within set limits"},
        "note": "Stays responsible for the guest even after handing the case to another team.",
    },
    "property_management": {
        "label": "Property Management", "icon": "ph-buildings",
        "may": ["dispatch", "approve_spend", "enter_flat", "contact_owner", "commit_time"],
        "may_not": ["commit_money", "relocate"],
        "limits": {"spend_eur": 300, "compensation_eur": 0},
        "cite": {"may": "Property Management decides whether to fix, postpone or replace, within budget",
                 "may_not": "Owners", "limits": "within budget"},
        "note": "Over budget or any change to the flat needs the owner's consent in writing.",
    },
    "technician": {
        "label": "Technicians (external)", "icon": "ph-wrench",
        "may": ["commit_time", "enter_flat"],
        "may_not": ["commit_money", "answer", "dispatch"],
        "limits": {"spend_eur": 0, "compensation_eur": 0},
        "cite": {"may_not": "Technicians should not promise guests dates or money"},
        "note": "Arbio's own rule: technicians must not promise the guest dates or money.",
    },
    "cleaning": {
        "label": "Cleaning partner", "icon": "ph-broom",
        "may": ["enter_flat", "commit_time"], "may_not": ["commit_money", "answer", "relocate"],
        "limits": {"spend_eur": 0, "compensation_eur": 0},
        "cite": {"may": "The cleaning partner decides which of three cases it is"},
        "note": "Decides whether a flat can be cleaned quickly; never speaks for Arbio on money.",
    },
    "guest_experience": {
        "label": "Guest Experience", "icon": "ph-hand-heart",
        "may": ["commit_money", "approve_spend", "relocate", "answer"],
        "may_not": [],
        "limits": {"spend_eur": 2000, "compensation_eur": 2000},
        "cite": {"may": "Above them Guest Experience approves"},
        "note": "Approves compensation, refunds and moves. Very large cases need senior people and Finance.",
    },
    "central_ops": {
        "label": "Central Ops", "icon": "ph-calendar-check",
        "may": ["relocate", "hold_flat", "dispatch", "apply_policy"],
        "may_not": ["commit_money"],
        "limits": {"spend_eur": 0, "compensation_eur": 0},
        "cite": {"may": "Guest Communication holds the replacement before saying anything to the guest"},
        "note": "Owns the calendar, availability, relocations and double bookings.",
    },
    "finops": {
        "label": "FinOps", "icon": "ph-currency-eur",
        "may": ["approve_spend"], "may_not": ["commit_time", "answer"],
        "limits": {"spend_eur": 5000, "compensation_eur": 0},
        "cite": {}, "note": "Payments, deposits and invoices only.",
    },
}

# Arbio's own confessed trap, instantiated at the apartment door instead of the garage:
# "if the booking is made before the payment, the guest sees the access instructions and can park without paying."
UNPAID_STATES = ("pending", "payment_invalid", "charge_failed")


def payment_gate(engine, rid: str) -> dict:
    """May we grant MORE stay or MORE access to this reservation? Narrow on purpose: charging at check-in
    (awaiting_charge) for a future arrival is normal and must not be flagged. The real case is a guest who is
    already mid-stay and has paid nothing."""
    r = engine.reservations.get(rid) or {}
    state, paid = r.get("payment"), float(r.get("paid") or 0)
    now = engine.now()
    mid_stay = r.get("check_in") and r["check_in"] <= now < r.get("check_out", now)
    if not mid_stay or state not in UNPAID_STATES or paid > 0:
        return {"allowed": True, "reason": f"payment state {state or 'unknown'} is not a blocker"}
    return {"allowed": False, "ask": True, "decider": "FinOps",
            "reason": f"{r.get('guest_name')} is mid-stay with payment {state} and nothing paid"
                      f"{f' of {r.get("price"):.2f} EUR' if r.get('price') else ''}; "
                      "do not grant more stay or more access before FinOps confirms",
            "rule": {"id": "R-PAY", "status": "derived", "section": "4. A guest asks for a parking space",
                     "quote": "if the booking is made before the payment, the guest sees the access instructions "
                              "and can park without paying"}}


# What a reply to the guest must never contain unless the team may commit it
PROMISE_TIME = re.compile(r"\b(?:at|by|before|around)\s+\d{1,2}[:.]?\d{0,2}\s*(?:am|pm|o'clock|uhr)?\b|"
                          r"\b(?:today|tomorrow|tonight|this (?:morning|afternoon|evening))\b.{0,30}"
                          r"\b(?:technician|plumber|someone|a colleague|cleaner)\b|"
                          r"\b(?:technician|plumber|someone|cleaner)\b.{0,40}\b(?:will (?:be there|come|arrive)|is coming)\b", re.I)
GRANT_STAY = re.compile(
    r"\b(?:you can (?:stay|check in|arrive)|we(?:'ve| have)? (?:extended|confirmed)|"
    r"(?:extension|early check-?in|late check-?out) is (?:confirmed|approved|possible|fine|free)|"
    r"your (?:stay|booking) (?:is|has been) extended|i(?:'ve| have) extended)\b", re.I)
PROMISE_MONEY = re.compile(r"\b(?:we(?:'ll| will)? (?:refund|reimburse|pay|cover)|you(?:'ll| will)? (?:get|receive) "
                           r"(?:a refund|compensation|your money)|free of charge|at no cost|we are paying|"
                           r"book(?:ing)? you a hotel|pay for the hotel)\b", re.I)
_edits: dict = {}
_log: list[dict] = []


def _load_edits() -> dict:
    global _edits
    if not _edits and EDITS.exists():
        try:
            _edits = json.loads(EDITS.read_text())
        except ValueError:
            _edits = {}
    return _edits


def cards() -> dict[str, dict]:
    """Team cards: defaults from Arbio's rules, with any human edits applied on top."""
    from . import ledger
    out = {}
    rules = ledger.extract()["rules"]
    for key, base in DEFAULTS.items():
        card = {**base, "may": list(base["may"]), "may_not": list(base["may_not"]),
                "limits": dict(base["limits"]), "team": key, "edited": False}
        for field, phrase in (base.get("cite") or {}).items():
            r = next((x for x in rules if phrase.lower() in x["source"]["quote"].lower()), None)
            if r:
                card.setdefault("sources", {})[field] = {
                    "rule": r["id"], "quote": r["source"]["quote"][:220], "doc": r["source"]["doc"],
                    "section": r["source"]["section"], "status": r["status"]}
        e = _load_edits().get(key)
        if e:
            card.update({k: v for k, v in e.items() if k in ("may", "may_not", "limits")})
            card["edited"] = True
            card["edited_by"] = e.get("by")
            card["edited_at"] = e.get("at")
        out[key] = card
    return out


def edit(team: str, by: str, may: list | None = None, may_not: list | None = None,
         limits: dict | None = None) -> dict:
    """A human changes a team's degrees of freedom. Logged, takes effect on the next decision."""
    if team not in DEFAULTS:
        return {"ok": False, "error": "unknown team"}
    bad = [c for c in (may or []) + (may_not or []) if c not in CAPABILITIES]
    if bad:
        return {"ok": False, "error": f"unknown capability: {bad[0]}"}
    e = _load_edits().setdefault(team, {})
    if may is not None:
        e["may"] = may
    if may_not is not None:
        e["may_not"] = may_not
    if limits is not None:
        e["limits"] = {**DEFAULTS[team]["limits"], **{k: float(v) for k, v in limits.items()}}
    e.update(by=by, at=datetime.now().isoformat(timespec="seconds"))
    EDITS.write_text(json.dumps(_edits, indent=1, ensure_ascii=False))
    _log.append({"at": e["at"], "team": team, "by": by, "change": {k: v for k, v in e.items() if k in ("may", "may_not", "limits")}})
    return {"ok": True, "card": cards()[team]}


def reset() -> None:
    global _edits
    _edits = {}
    EDITS.unlink(missing_ok=True)
    _log.clear()


# ---------------------------------------------------------------- the gate
def check(team: str, capability: str, *, amount: float | None = None, case_type: str | None = None,
          case_id: str | None = None) -> dict:
    """May this team do this, right now? Returns allow/deny with the rule that decided it."""
    from . import ledger
    card = cards().get(team)
    if not card:
        return {"allowed": False, "reason": f"unknown team {team}", "rule": None}
    # dynamic: an unsettled rule for this case type removes autonomy for this case
    if case_type:
        open_q = ledger.open_question(case_type, capability=capability)
        if open_q:
            # somebody with the authority may already have signed for this rule, for tonight only
            from . import authority
            from .main import engine as _e  # the running world
            signed = authority.authority_for(_e, open_q["id"], case_id)
            if signed:
                return {"allowed": True,
                        "reason": f"{signed.signed_by} signed for this until "
                                  f"{signed.valid_to[11:16]}: {signed.grant}",
                        "rule": {"id": open_q["id"], "status": "delegated", "order": signed.id}}
            if case_id:
                ledger.blocked(case_id, open_q["id"])
            return {"allowed": False, "ask": True, "decider": open_q.get("decider") or "Property Management",
                    "reason": f"the rules are {open_q['status']} here: {open_q.get('note') or open_q['if']}",
                    "rule": {"id": open_q["id"], "status": open_q["status"], "quote": open_q["source"]["quote"][:220],
                             "section": open_q["source"]["section"], "note": open_q.get("note")}}
    src = (card.get("sources") or {})
    if capability in card["may_not"]:
        return {"allowed": False, "reason": f"{card['label']} may not {capability.replace('_', ' ')}",
                "rule": src.get("may_not"), "escalate_to": _who_may(capability)}
    if capability not in card["may"]:
        return {"allowed": False, "reason": f"{card['label']} has no autonomy for {capability.replace('_', ' ')}",
                "rule": None, "escalate_to": _who_may(capability)}
    if amount is not None:
        cap = float(card["limits"].get("compensation_eur" if capability == "commit_money" else "spend_eur", 0))
        if amount > cap:
            return {"allowed": False, "reason": f"{amount:.0f} EUR is over {card['label']}'s limit of {cap:.0f} EUR",
                    "rule": src.get("limits"), "escalate_to": _who_may(capability, amount)}
    return {"allowed": True, "reason": f"{card['label']} may {capability.replace('_', ' ')}", "rule": src.get("may")}


def _who_may(capability: str, amount: float | None = None) -> str | None:
    for key, c in cards().items():
        if capability in c["may"] and (amount is None or float(c["limits"].get("spend_eur", 0)) >= amount):
            return c["label"]
    return None


def screen_reply(text: str, team: str = "guest_comm", case_type: str | None = None,
                 case_id: str | None = None, engine=None, rid: str | None = None) -> dict:
    """Check an outgoing guest message against the sending team's card before it is sent.
    Also enforces the payment & access gate on any reply that grants more stay or more access,
    whether or not a case was ever opened."""
    if engine is not None and rid and GRANT_STAY.search(text):
        pay = payment_gate(engine, rid)
        if not pay["allowed"]:
            return {"ok": False, "capability": "grant_access", "snippet": GRANT_STAY.search(text).group(0),
                    "allowed": False, "ask": True, "decider": pay["decider"], "reason": pay["reason"],
                    "rule": pay["rule"], "escalate_to": pay["decider"]}
    hits = []
    if PROMISE_TIME.search(text):
        hits.append(("commit_time", PROMISE_TIME.search(text).group(0)))
    if PROMISE_MONEY.search(text):
        hits.append(("commit_money", PROMISE_MONEY.search(text).group(0)))
    for cap, snippet in hits:
        v = check(team, cap, case_type=case_type, case_id=case_id)
        if not v["allowed"]:
            return {"ok": False, "capability": cap, "snippet": snippet, **v}
    return {"ok": True}
