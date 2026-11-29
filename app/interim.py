"""Interim relief: what the guest gets NOW while the real fix (ticket) is still pending.

Severity-graded options per problem type (from Arbio's HOW_WE_WORK), plus a relocation finder that checks the
bookings: which flats are actually free for the guest's remaining nights, with enough beds, in Arbio's order
(same building > same property > same city). Arbio's rules: hold a flat before offering it; one clear offer;
money (hotel, refund, compensation) needs Guest Experience approval, so the guest is never promised it directly.
"""
from __future__ import annotations

from datetime import timedelta

# level: always | vulnerable | no_fix_today | unusable  (when the option applies)
OPTIONS: dict[str, list[tuple[str, str]]] = {
    "heating": [("always", "Use the electric heater from the flat (check the equipment list) and extra blankets"),
                ("vulnerable", "Offer to move the family to a warm flat tonight (relocation) because a child/vulnerable person is affected"),
                ("no_fix_today", "If no technician today and no flat is free: offer a nearby hotel for tonight (Guest Experience approves) or free cancellation of the unused nights")],
    "hot_water": [("always", "Explain the boiler reset; offer a shower in a vacant flat nearby if one is free"),
                  ("no_fix_today", "Offer relocation or a partial refund for the nights without hot water (Guest Experience approves)")],
    "wifi": [("always", "Share a neighbouring flat's wifi where possible, or suggest the phone hotspot / a nearby café"),
             ("vulnerable", "Guest works from the flat (business trip / important call): prioritise and offer a coworking/café tip now"),
             ("no_fix_today", "Compensation within limits once fixed (Guest Experience); repair is often next working day")],
    "access": [("always", "Give the backup code / key box; stay in contact until the guest is inside"),
               ("unusable", "If there is no way in: relocation is mandatory; if refused, full refund")],
    "leak": [("always", "Safety first: power off near water, close the tap, move belongings away"),
             ("unusable", "If the flat is not usable: relocation tonight, hotel if no flat is free")],
    "mould": [("always", "Air the rooms, keep the child away from the affected rooms"),
              ("vulnerable", "Health risk (asthma/child): offer relocation now, hotel if no flat is free")],
    "pests": [("always", "Do not sleep in the affected bed; keep luggage closed and off the floor"),
              ("unusable", "Relocation now (pest control needs days); hotel or full refund of the remaining nights")],
    "dirty": [("always", "Give a clear ready-time, let the guest drop the luggage, suggest a café nearby"),
              ("unusable", "If it can't be cleaned quickly: move to the closest flat, else full refund")],
    "appliance": [("always", "Suggest the nearest alternative (e.g. a laundromat for a broken washing machine)")],
    "noise": [("always", "Tell the guest we are contacting the neighbours/building management; earplugs if available")],
    "double_booking": [("always", "Hold the best replacement flat before telling anyone; one honest offer")],
}


def _free(engine, unit_id: str, start, end, ignore: str) -> bool:
    return not any(r["unit_id"] == unit_id and r["id"] != ignore and r["check_in"] < end and r["check_out"] > start
                   and r.get("lifecycle") not in ("cancelled", "expired") for r in engine.reservations.values())


def relocation_candidates(engine, rid: str, limit: int = 3) -> list[dict]:
    r = engine.reservations[rid]
    here = engine.units[r["unit_id"]]
    hb = engine.buildings[here["building_id"]]
    start = max(engine.now(), r["check_in"])
    out = []
    for uid, u in engine.units.items():
        if uid == r["unit_id"] or (u.get("max_guests") or 9) < (r.get("guests") or 1):
            continue
        b = engine.buildings[u["building_id"]]
        if b["city"] != hb["city"] or not _free(engine, uid, start, r["check_out"], rid):
            continue
        rank = 0 if u["building_id"] == here["building_id"] else 1 if b["name"].split(" · ")[0] == hb["name"].split(" · ")[0] else 2
        out.append({"unit_id": uid, "name": u["name"], "where": ["same building", "same property", "same city"][rank],
                    "max_guests": u.get("max_guests"), "_rank": rank})
    return [{k: v for k, v in c.items() if k != "_rank"} for c in sorted(out, key=lambda c: c["_rank"])[:limit]]


# Relief that applies to any problem at all, including one nobody wrote a playbook for. Without this,
# an unfamiliar case fell through OPTIONS.get(type, []) and the guest was offered nothing while they
# waited.
GENERIC: list[tuple[str, str]] = [
    ("always", "Say plainly what is happening, who is dealing with it, and when you will next update them"),
    ("vulnerable", "Someone here is vulnerable (a child, an infant, illness, mobility): raise the urgency "
                   "and offer to move them rather than make them wait it out"),
    ("no_fix_today", "If nobody can fix it today, say so honestly and offer what makes the wait bearable "
                     "for this particular problem"),
    ("unusable", "If the flat is not reasonably usable tonight, offer a move to another Arbio flat; if "
                 "none is free, a nearby hotel or free cancellation of the unused nights (Guest "
                 "Experience approves, so say it is being arranged, never promise it)"),
]

# A flat nobody should be expected to sleep in tonight, whatever we called the problem.
UNUSABLE_WORDS = ("cockroach", "bed bug", "bedbug", "infest", "mould", "mold", "sewage", "flood",
                  "no water", "no heating", "no electricity", "cannot get in", "locked out",
                  "smoke", "gas", "faeces", "feces", "vomit", "rats", "mice", "maggots")


def plan(engine, case) -> dict:
    """Interim relief for this case now: which options apply at this severity, and whether a move is possible."""
    v = engine.verdicts.get(case.id) or {}
    sig = v.get("signals") or {}
    r = engine.reservations[case.reservation_id]
    nights_left = max(0, (r["check_out"] - engine.now()).days)
    vulnerable = bool(sig.get("vulnerable")) or any(w in (r.get("notes") or "") for w in ("child", "infant"))
    tickets = [engine.tickets[t] for t in case.tickets if engine.tickets[t].status != "done"]
    fix_today = any(t.due.date() == engine.now().date() and t.team == "technician" and t.status == "in_progress" for t in tickets)
    # Unusable is a judgement about the night ahead, not a list of case types: an unfamiliar problem
    # can make a flat just as unliveable as a known one.
    said = " ".join(m.get("text", "") for m in engine.messages.get(case.reservation_id, [])
                    if m.get("from") == "guest")[-1200:].lower()
    unusable = (case.priority in ("urgent", "emergency")
                or case.type in ("pests", "mould", "leak", "access", "double_booking")
                or bool(sig.get("safety"))
                or any(w in said for w in UNUSABLE_WORDS))
    applies = {"always": True, "vulnerable": vulnerable, "no_fix_today": case.status == "escalated" and not fix_today,
               "unusable": unusable}
    # the specific options for this kind of problem, then the ones that hold for anything
    known = OPTIONS.get(case.type, [])
    opts = [text for level, text in known if applies.get(level)]
    opts += [text for level, text in GENERIC
             if applies.get(level) and not any(text[:28].lower() in o.lower() for o in opts)]
    wants_move = any("relocation" in o.lower() or "move" in o.lower() for o in opts)
    cands = relocation_candidates(engine, case.reservation_id) if wants_move else []
    return {"severity": v.get("priority") or case.priority, "vulnerable": vulnerable, "nights_left": nights_left,
            "options": opts, "relocation_possible": bool(cands), "free_flats": cands,
            "if_no_flat": "No Arbio flat is free: offer a nearby hotel tonight or free cancellation of the unused nights "
                          "(Guest Experience must approve; say it is being arranged, never promise money)." if wants_move and not cands else None}


def hold_flat(engine, rid: str, unit_id: str) -> dict:
    """Arbio: hold the replacement before offering it (Central Ops), and check it is still free."""
    case = engine.open_case(rid)
    if not case:
        return {"ok": False, "error": "no open case"}
    if unit_id not in {c["unit_id"] for c in relocation_candidates(engine, rid, limit=20)}:
        return {"ok": False, "error": "that flat is not free for the guest's dates"}
    u = engine.units[unit_id]
    r = engine.reservations[rid]
    tk, _ = engine.add_ticket(case, "central_ops", "reservation",
                              f"Hold {u['name']} for {r['guest_name']} (relocation), move booking, fix both cleanings",
                              "urgent", 1, "Interim relief: relocation offered to the guest")
    case.log(f"Interim relief: {u['name']} held for a move")
    engine.version += 1
    return {"ok": True, "held": u["name"], "ticket": tk.id}
