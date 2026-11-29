"""FixFlow decision engine: deterministic, explainable, and the final word over the LLM agents.

Design (from support-escalation and dispatch practice):
- Two gates, not one confidence number: CAN the AI ground a fix (playbook / guide / search evidence)?
  SHOULD it act alone given the stakes (safety, money, vulnerable guest, anger)?
- Hard triggers that always override the model: guest asks for a human, safety risk, refund/compensation,
  repeated failed attempts, SLA breach risk.
- Three tiers: AUTO (AI solves), ASSIST (AI drafts, a human approves), ESCALATE (dispatch a team),
  plus EMERGENCY (escalate now, safety first).
- Priority comes from a weighted score of signals, never from how loudly the guest says "urgent".
- Routing is skill + location + live load, and deterministic so the same case routes the same way.
Every verdict carries its reasons so ops (and judges) can see why.
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta

SAFETY = re.compile(r"\b(gas|smell of gas|smoke|fire|sparks?|burning|electric shock|flood(ing)?|pouring|ceiling)\b", re.I)
HUMAN = re.compile(r"\b(human|real person|someone real|manager|speak to (someone|a person)|call me|agent)\b", re.I)
ANGER = re.compile(r"(unacceptable|ridiculous|worst|terrible|disgusting|angry|furious|joke|never again|!!+|\b[A-Z]{5,}\b)")
MONEY = re.compile(r"\b(refund|compensat\w*|money back|discount|charge(d)?|pay(ment)?)\b", re.I)

SEVERITY_POINTS = {"low": 5, "normal": 15, "high": 30, "urgent": 45, "emergency": 70}
BANDS = [(70, "emergency"), (50, "urgent"), (32, "high"), (15, "normal"), (0, "low")]
MAX_SELF_SERVE_ATTEMPTS = 3

# skill each case needs, used to pick the right person inside the team
CASE_SKILL = {"wifi": "internet", "heating": "heating", "hot_water": "plumbing", "leak": "plumbing",
              "appliance": "appliances", "access": "access", "dirty": "cleaning", "noise": "neighbours",
              "checkout": "reservations", "other": "guest"}


@dataclass
class Verdict:
    mode: str                      # auto | assist | escalate | emergency
    priority: str
    score: int
    can_ground: bool
    should_automate: bool
    reasons: list[str] = field(default_factory=list)
    signals: dict = field(default_factory=dict)

    def as_dict(self) -> dict:
        return asdict(self)


_gem_cache: dict[str, dict] = {}


def _gemini_yes_no(name: str, text: str) -> bool | None:
    """Fallback when OpenJev is unsure/paused: ONE Gemini call answers all signals for a message (cached)."""
    from . import decider, llm
    if not llm.enabled():
        return None
    if text not in _gem_cache:
        qs = "\n".join(f"{k}: {v}" for k, v in decider.SIGNALS.items())
        out = llm._ask('Answer each question with yes or no. Reply as JSON like {"safety": "no", ...} only.',
                       qs + "\n\nGuest message: " + text, 60)
        _gem_cache[text] = llm._json(out) or {}
    v = _gem_cache[text].get(name)
    return None if v is None else str(v).strip().lower().startswith("y")


def assess(engine, case, latest_text: str, now: datetime, wait: float | None = None) -> Verdict:
    """Score a case after the guest's latest message and decide how it must be handled."""
    pb = engine.playbook["cases"][case.type]
    r = engine.reservations[case.reservation_id]
    unit_id = r["unit_id"]
    guest_texts = " ".join(m["text"] for m in engine.messages[case.reservation_id] if m["from"] == "guest")
    reasons: list[str] = []
    score = 0

    sev = case.priority if SEVERITY_POINTS.get(case.priority, 0) > SEVERITY_POINTS[pb["severity"]] else pb["severity"]
    score += SEVERITY_POINTS[sev]
    reasons.append(f"base severity {sev} (+{SEVERITY_POINTS[sev]})")

    from . import decider
    jd = decider.latest(case.reservation_id, wait=wait) if wait is not None else None

    def pick(name, regex_value):
        v = decider.signal(jd, name)
        if v is not None:
            src[name] = "openjev"
            return v
        g = _gemini_yes_no(name, latest_text) if wait is not None else None  # OpenJev unsure/unavailable -> Gemini
        if g is not None:
            src[name] = "gemini"
            return g
        src[name] = "rules"
        return regex_value
    src: dict[str, str] = {}
    sig = {
        "safety": pick("safety", bool(SAFETY.search(latest_text))) or pb["severity"] == "emergency",
        "asked_for_human": pick("human", bool(HUMAN.search(latest_text))),
        "angry": pick("upset", bool(ANGER.search(latest_text))),
        "money": pick("money", bool(MONEY.search(latest_text))),
        "attempts": case.step,
        "chasing": bool(re.search(r"still waiting|nobody came|no one came|how long", latest_text, re.I)),
        "vulnerable": pick("vulnerable", bool(re.search(r"toddler|baby|child|elderly|wheelchair|pregnan|asthma",
                                                       (r.get("notes") or "") + guest_texts, re.I))),
    }
    sig["decided_by"] = src
    nxt = _next_arrival(engine, unit_id, now)
    sig["next_arrival_hours"] = round((nxt - now).total_seconds() / 3600, 1) if nxt else None
    sig["checkout_hours"] = round((r["check_out"] - now).total_seconds() / 3600, 1)
    sig["repeat_issue"] = sum(1 for c in engine.cases.values()
                              if c.id != case.id and c.type == case.type
                              and engine.reservations[c.reservation_id]["unit_id"] == unit_id)
    open_t = [engine.tickets[t] for t in case.tickets if engine.tickets[t].status != "done"]
    sig["sla_risk"] = any(t.due - now < timedelta(minutes=30) for t in open_t)

    def add(cond, pts, why):
        nonlocal score
        if cond:
            score += pts
            reasons.append(f"{why} (+{pts})")

    add(sig["safety"] and case.type not in ("dirty", "parking", "item_request", "pets", "extension", "noise", "other"),
        40, "safety risk")
    add(sig["vulnerable"], 10, "vulnerable guest in the unit")
    add(sig["angry"], 10, "guest is upset")
    add(sig["chasing"], 15, "guest is chasing")
    add(sig["sla_risk"], 15, "deadline under 30 min")
    add(sig["repeat_issue"] > 0, 10, f"repeat issue in this unit ({sig['repeat_issue']}x)")
    add(nxt is not None and sig["next_arrival_hours"] < 24 and case.type not in ("checkout", "noise", "other"), 10,
        "next guest arrives within 24h")
    add(sig["attempts"] >= 2, 5, f"{sig['attempts']} self-serve attempts already")

    score = min(score, 100)
    priority = next(p for t, p in BANDS if score >= t)

    # gate 1: can the AI ground a fix?
    can_ground = bool(pb.get("self_serve") or pb.get("guide") or pb.get("policy")) and sig["attempts"] < MAX_SELF_SERVE_ATTEMPTS
    if case.diagnosis and case.diagnosis.get("remote_fixable") is False:
        can_ground = False
        reasons.append("diagnosis loop: not fixable remotely")
    elif case.diagnosis and case.diagnosis.get("hypotheses") and case.diagnosis["hypotheses"][0]["likelihood"] >= 0.6:
        can_ground = True
    # gate 2: should it act alone?
    should_automate = not (sig["safety"] or sig["asked_for_human"] or sig["money"] or sig["chasing"])

    danger_types = {"leak", "access", "mould", "heating", "hot_water", "pests", "checkout", "early_checkin"}
    real_danger = sig["safety"] and (case.type in danger_types or pb["severity"] == "emergency") and (
        case.type not in ("checkout", "early_checkin") or re.search(r"smoke|rauchmelder|fire|gas", guest_texts, re.I))
    if case.type in ("heating", "hot_water") and sig["safety"] and not sig["vulnerable"]:
        real_danger = False  # cold without a vulnerable person is urgent, not an emergency
    from . import autonomy, ledger
    pay = None
    if case.type in ("extension", "checkout", "early_checkin", "access", "parking"):
        pay = autonomy.payment_gate(engine, case.reservation_id)
        if not pay["allowed"]:
            reasons.append(f"rulebook: {pay['reason']}")
    open_q = ledger.open_question(case.type, scope="guest")
    internal_q = ledger.open_question(case.type, scope="internal")
    if internal_q:
        ledger.blocked(case.id, internal_q["id"])
        reasons.append(f"rulebook: {internal_q['id']} is {internal_q['status']} internally "
                       f"({internal_q.get('note')}) - noted on the ticket, does not block the guest")
    if open_q:
        ledger.blocked(case.id, open_q["id"])
        reasons.append(f"rulebook: {open_q['id']} is {open_q['status']} ({open_q.get('note') or 'no written process'})")
    if real_danger:
        mode = "emergency"
        reasons.append("hard trigger: safety -> dispatch now, safety instructions first")
    elif pay and not pay["allowed"]:
        mode = "assist"
        reasons.append(f"payment gate: {pay['decider']} must confirm before more stay or access is granted")
    elif (getattr(case, "repair", None) or {}).get("stopped"):
        mode = "assist"
        reasons.append("the guest asked us to stop troubleshooting and take it over")
    elif sig["asked_for_human"] or sig["money"]:
        mode = "assist"
        reasons.append("hard trigger: " + ("guest asked for a person" if sig["asked_for_human"] else "money involved")
                       + " -> human approves the reply")
    elif open_q:
        mode = "assist"
        reasons.append(f"the documents do not settle this ({open_q['id']}): ask {open_q.get('decider')}, do not guess")
    elif sig["chasing"] or (case.status == "escalated"):
        mode = "escalate"
        reasons.append("already with a team: update tickets, keep the guest informed")
    elif not can_ground:
        mode = "escalate"
        reasons.append("no remote fix left (playbook exhausted or none exists)")
    elif sig["angry"]:
        mode = "assist"
        reasons.append("upset guest: AI drafts, human sends")
    else:
        mode = "auto"
        reasons.append("AI can solve this remotely")
    try:
        from . import authority, history
        r_ = engine.reservations.get(case.reservation_id) or {}
        own = authority.ownership(engine, case,
                                  history.prior(engine, r_.get("unit_id"), case.type)
                                  if r_.get("unit_id") else None)
    except Exception:  # noqa: BLE001 - never let this break a verdict
        own = None
    if own and own["verdict"] != "ours":
        reasons.append(f"whose problem: {own['label']} ({own['why']})")
    v = Verdict(mode, priority, score, can_ground, should_automate, reasons, sig)
    if own:
        v.signals["ownership"] = own
    if pay and not pay["allowed"]:
        v.signals["payment_gate"] = {"decider": pay["decider"], "reason": pay["reason"], "rule": pay["rule"]}
    if open_q:
        v.signals["open_rule"] = {"id": open_q["id"], "status": open_q["status"],
                                  "question": open_q.get("note") or open_q["if"],
                                  "decider": open_q.get("decider"), "quote": open_q["source"]["quote"][:200]}
    return v


def _next_arrival(engine, unit_id: str, now: datetime) -> datetime | None:
    ins = [r["check_in"] for r in engine.reservations.values() if r["unit_id"] == unit_id and r["check_in"] > now]
    return min(ins) if ins else None


def pick_assignee(engine, team: str, case_type: str, building_id: str) -> tuple[str, str]:
    """Skill match, then location, then lowest live load; ties broken by roster order (deterministic)."""
    members = engine.playbook["teams"][team]["members"]
    need = CASE_SKILL.get(case_type)
    city = engine.buildings[building_id]["city"]
    load = {m["name"]: sum(t.assignee == m["name"] and t.status != "done" for t in engine.tickets.values()) for m in members}

    from . import world
    t = engine.now()

    def rank(i_m):
        i, m = i_m
        duty = world.on_duty(m, t) if m.get("availability") else True
        return (not duty, m.get("city") not in (None, city), need not in m.get("skills", []), load[m["name"]], i)
    i, best = min(enumerate(members), key=rank)
    why = ([] if not best.get("availability") else ["on duty now" if world.on_duty(best, t) else "nobody on duty: next available"]) + [f"skill {need}" if need in best.get("skills", []) else "no exact skill match",
           f"in {city}" if best.get("city") in (None, city) else f"based in {best.get('city')}",
           f"{load[best['name']]} open tickets"]
    return best["name"], ", ".join(why)
