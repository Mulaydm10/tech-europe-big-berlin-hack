"""Services the agents can actually buy, governed by the same rulebook that governs what they may say.

Routing a ticket tells a human what to do. A service *does* it: holds a flat, books the cab that takes
the guest there, sends a cleaner, delivers a heater. Each one costs money and touches the real world,
so every call goes through the team's profile card first:

    allowed            -> run it now, and tell the guest what was arranged
    over the limit     -> queue an approval for the team that may approve it, and say it is being confirmed
    capability refused -> never run; the named team owns that decision

That is the degree-of-freedom dial from the rulebook, applied to actions instead of sentences. A team
with full autonomy for a service calls it unattended; the same service from a team without that
autonomy waits for a person. Nothing here promises the guest anything until the service has confirmed.

The adapters are simulated: Arbio gave us no booking APIs, and a hackathon must not place real orders.
Every result is marked simulated=True and the dashboard shows it, so nobody mistakes a demo booking for
a real one. A real adapter drops into PROVIDERS without changing the gate or the agents.
"""
from __future__ import annotations

import itertools
import secrets
from dataclasses import dataclass, field
from typing import Any, Callable

from .obs import log  # noqa: F401


@dataclass
class Service:
    """One thing the system can buy or arrange on a guest's behalf."""
    key: str
    label: str
    capability: str              # which degree of freedom it needs on the team card
    typical_eur: float           # what it usually costs, used for the approval gate
    reversible: bool             # can it be undone without cost if the guest declines?
    describe: str
    run: Callable[..., dict]


@dataclass
class Order:
    id: str
    service: str
    label: str
    case_id: str | None
    reservation_id: str
    team: str
    params: dict
    cost_eur: float
    state: str                   # requested | awaiting_approval | confirmed | declined | failed
    simulated: bool = True
    approver: str | None = None
    detail: dict = field(default_factory=dict)
    history: list[str] = field(default_factory=list)

    def log(self, line: str) -> None:
        self.history.append(line)


_ids = itertools.count(1)
orders: dict[str, Order] = {}


# ---------------------------------------------------------------- the adapters
def _ref(prefix: str) -> str:
    return f"{prefix}-{secrets.token_hex(3).upper()}"


def _book_cab(engine, rid: str, to_label: str = "the replacement flat", when: str = "now", **_) -> dict:
    """A car to move the guest, on Arbio's account rather than theirs."""
    r = engine.reservations[rid]
    unit = engine.units[r["unit_id"]]
    return {"ok": True, "reference": _ref("CAB"), "pickup": unit.get("name") or unit["id"],
            "dropoff": to_label, "when": when, "eta_minutes": 9,
            "note": "paid by Arbio; the driver has the guest's name"}


def _book_cleaning(engine, rid: str, what: str = "clean the flat", when: str = "today", **_) -> dict:
    """The cleaning partner, for the thing the photo showed."""
    r = engine.reservations[rid]
    unit = engine.units[r["unit_id"]]
    return {"ok": True, "reference": _ref("CLN"), "unit": unit.get("name") or unit["id"],
            "scope": what, "window": when, "partner": "cleaning partner on duty"}


def _deliver_supplies(engine, rid: str, items: str = "what the guest asked for", **_) -> dict:
    """Towels, a portable heater, a cot: the small things that make a wait bearable."""
    return {"ok": True, "reference": _ref("SUP"), "items": items, "eta": "within 2 hours",
            "note": "left at the door unless the guest asks otherwise"}


def _book_hotel(engine, rid: str, nights: int = 1, **_) -> dict:
    r = engine.reservations[rid]
    return {"ok": True, "reference": _ref("HTL"), "guest": r.get("guest_name"), "nights": nights,
            "note": "nearby hotel, billed to Arbio"}


def _move_guest(engine, rid: str, unit_id: str = "", **_) -> dict:
    """Commit a relocation to a flat already held. With no flat named, take the best free one."""
    from . import interim
    if not unit_id:
        best = interim.relocation_candidates(engine, rid, limit=1)
        if not best:
            raise ValueError("no free flat to move the guest into")
        unit_id = best[0]["unit_id"] if isinstance(best[0], dict) else best[0]
    held = interim.hold_flat(engine, rid, unit_id)
    unit = engine.units.get(unit_id, {})
    return {"ok": True, "reference": _ref("MOV"), "to": unit.get("name") or unit_id, "hold": held}


def _call_technician(engine, rid: str, trade: str = "general", when: str = "today", **_) -> dict:
    return {"ok": True, "reference": _ref("TEC"), "trade": trade, "window": when,
            "note": "call-out requested; the technician confirms the time"}


def _locksmith(engine, rid: str, **_) -> dict:
    return {"ok": True, "reference": _ref("LCK"), "eta_minutes": 45, "note": "emergency call-out"}


PROVIDERS: dict[str, Service] = {
    s.key: s for s in [
        Service("supplies.deliver", "Deliver supplies", "dispatch", 25, True,
                "Towels, bedding, a portable heater, a cot: small items taken to the door.",
                _deliver_supplies),
        Service("cleaning.book", "Send a cleaner", "dispatch", 90, True,
                "Book the cleaning partner for a specific job in the flat.", _book_cleaning),
        Service("technician.callout", "Call out a technician", "dispatch", 180, True,
                "Request an external trade: heating, plumbing, electrics, appliances.", _call_technician),
        Service("locksmith.callout", "Call out a locksmith", "dispatch", 220, False,
                "Emergency access when no backup key or code works.", _locksmith),
        Service("transport.cab", "Book a cab for the guest", "approve_spend", 35, True,
                "A car that collects the guest and takes them where we are moving them, paid by Arbio.",
                _book_cab),
        Service("relocation.move", "Move the guest to another flat", "relocate", 0, False,
                "Commit a move to a flat we hold. Hold it first; never offer a flat not held.",
                _move_guest),
        Service("hotel.book", "Book a hotel night", "commit_money", 160, False,
                "A nearby hotel when no Arbio flat is free.", _book_hotel),
    ]
}


def catalogue() -> list[dict]:
    """What the agents can call, and what each one needs. Shown on the Rulebook page."""
    from . import autonomy
    cards = autonomy.cards()
    out = []
    for s in PROVIDERS.values():
        may = [c["label"] for c in cards.values() if s.capability in c["may"]]
        out.append({"key": s.key, "label": s.label, "describe": s.describe,
                    "capability": s.capability, "typical_eur": s.typical_eur,
                    "reversible": s.reversible, "teams_that_may": may, "simulated": True})
    return out


# ---------------------------------------------------------------- the gate
def call(engine, service_key: str, *, rid: str, team: str, case=None,
         params: dict[str, Any] | None = None, cost_eur: float | None = None) -> dict:
    """Run a service if this team may, queue it for approval if not, never both."""
    from . import autonomy
    svc = PROVIDERS.get(service_key)
    if not svc:
        return {"ok": False, "error": f"no such service: {service_key}"}
    params = params or {}
    cost = float(svc.typical_eur if cost_eur is None else cost_eur)
    gate = autonomy.check(team, svc.capability, amount=cost or None,
                          case_type=getattr(case, "type", None), case_id=getattr(case, "id", None))

    order = Order(id=f"SVC-{next(_ids):03d}", service=svc.key, label=svc.label,
                  case_id=getattr(case, "id", None), reservation_id=rid, team=team,
                  params=params, cost_eur=cost, state="requested")
    orders[order.id] = order

    if not gate["allowed"]:
        order.state = "awaiting_approval"
        order.approver = gate.get("escalate_to") or gate.get("decider") or "Guest Experience"
        order.log(f"{gate['reason']} -> waiting for {order.approver}")
        log("services", "approval_needed", order=order.id, service=svc.key, team=team,
            cost_eur=cost, approver=order.approver)
        if case is not None:
            case.log(f"{svc.label}: needs {order.approver} to approve (~EUR {cost:.0f}). {gate['reason']}")
        return {"ok": False, "order": order.id, "awaiting_approval": True,
                "approver": order.approver, "reason": gate["reason"],
                "tell_guest": "It is being arranged and confirmed; I will tell you as soon as it is."}

    return _execute(engine, order, svc, rid, params, case, by=f"{team} (autonomous)")


def approve(engine, order_id: str, by: str = "ops") -> dict:
    """A human releases a queued service. The same adapter runs; nothing else changes."""
    order = orders.get(order_id)
    if not order:
        return {"ok": False, "error": "unknown order"}
    if order.state != "awaiting_approval":
        return {"ok": False, "error": f"order is {order.state}"}
    svc = PROVIDERS[order.service]
    case = engine.cases.get(order.case_id) if order.case_id else None
    order.log(f"Approved by {by}")
    log("services", "approved", order=order.id, service=svc.key, by=by)
    return _execute(engine, order, svc, order.reservation_id, order.params, case, by=f"{by} (approved)")


def decline(order_id: str, by: str = "ops", why: str = "") -> dict:
    order = orders.get(order_id)
    if not order:
        return {"ok": False, "error": "unknown order"}
    order.state = "declined"
    order.log(f"Declined by {by}{': ' + why if why else ''}")
    log("services", "declined", order=order.id, by=by)
    return {"ok": True, "order": order.id, "state": order.state}


def _execute(engine, order: Order, svc: Service, rid: str, params: dict, case, by: str) -> dict:
    try:
        result = svc.run(engine, rid, **params)
    except Exception as exc:  # noqa: BLE001 - a failed booking must not break the conversation
        order.state = "failed"
        order.log(f"Failed: {type(exc).__name__}: {exc}")
        log("services", "failed", order=order.id, service=svc.key, error=str(exc)[:200])
        return {"ok": False, "order": order.id,
                "error": f"{svc.label.lower()} could not be arranged: {exc}"[:200]}
    order.state = "confirmed"
    order.detail = result
    order.log(f"Confirmed by {by}, reference {result.get('reference')}")
    log("services", "confirmed", order=order.id, service=svc.key, team=order.team,
        cost_eur=order.cost_eur, simulated=True)
    if case is not None:
        case.log(f"{svc.label} confirmed ({result.get('reference')}) by {by}. Simulated booking.")
    engine.version += 1
    return {"ok": True, "order": order.id, "service": svc.key, "confirmed": True,
            "simulated": True, **result}


def pending() -> list[dict]:
    return [view(o) for o in orders.values() if o.state == "awaiting_approval"]


def view(o: Order) -> dict:
    return {"id": o.id, "service": o.service, "label": o.label, "case_id": o.case_id,
            "reservation_id": o.reservation_id, "team": o.team, "cost_eur": o.cost_eur,
            "state": o.state, "approver": o.approver, "simulated": o.simulated,
            "params": o.params, "detail": o.detail, "history": o.history}


def all_orders() -> list[dict]:
    return [view(o) for o in orders.values()]


def reset() -> None:
    orders.clear()
