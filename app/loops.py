"""FixFlow loops on top of Arbio's data.

1. Diagnosis loop  - hypotheses -> evidence from Arbio's records (+ web search) -> the most discriminating
                     test for the guest -> update -> fixed, or "not remote-fixable" -> hand off.
2. Routing loop    - Arbio's own processes (HOW_WE_WORK) as a routing matrix: per case type, which teams act
                     in which order, resolved to the person actually on duty, plus owner / building
                     management contacts from the property records.
3. Watcher loop    - deterministic, runs on every clock tick: overdue tickets escalate and re-route to whoever
                     is on duty, building emergencies get a guest update every 30 min, decisions that wait
                     too long go to the lead, "done" needs fix confirmed AND guest told.
"""
from __future__ import annotations

from datetime import timedelta

from . import decision

# ---------------------------------------------------------------- routing matrix (from HOW_WE_WORK.md)
# step: (team, what they do, when)
ROUTES: dict[str, list[tuple[str, str, str]]] = {
    "wifi": [("guest_comm", "resend wifi details, guide router restart, share neighbour wifi if possible", "first"),
             ("property_management", "create repair job, decide technician (not same day on weekends)", "if not fixed remotely"),
             ("technician", "fix router / line", "booked by Property Management"),
             ("guest_experience", "compensation within limits (guest works from the flat, 3+ nights = more urgent)", "if outage lasts")],
    "heating": [("guest_comm", "remote reset steps, electric heater, keep guest updated", "first"),
                ("property_management", "decide repair: surcharge / timing / owner consent", "if reset fails"),
                ("technician", "repair boiler / heating", "booked by Property Management"),
                ("guest_experience", "compensation, hotel or move if the flat is not usable", "if vulnerable guest or long outage")],
    "hot_water": [("guest_comm", "boiler reset steps", "first"),
                  ("property_management", "repair decision; building management if central", "if reset fails"),
                  ("technician", "repair", "booked by Property Management")],
    "access": [("guest_comm", "remote open / backup code, stay until guest is inside", "at once"),
               ("property_management", "on-call with spare key, locksmith, or move", "if remote fails"),
               ("cleaning", "check the backup key is back at next cleaning", "after"),
               ("central_ops", "relocation if there is no way in", "if needed")],
    "leak": [("guest_comm", "danger check, safety steps, first message within 5 min, update every 30 min", "at once"),
             ("property_management", "building or flat? call building management emergency line; lead decides money/move after 60 min", "at once"),
             ("technician", "plumber", "booked by Property Management")],
    "dirty": [("guest_comm", "apologise, ask for photos, give a ready-time", "first"),
              ("cleaning", "quick clean, or say it can't be done", "at once"),
              ("central_ops", "move to closest flat if no quick clean", "if needed"),
              ("guest_experience", "refund / compensation", "if moved or cancelled")],
    "appliance": [("guest_comm", "remote fix, write down what was tried", "first"),
                  ("property_management", "repair job: fix/postpone/replace within budget, owner consent above", "if not fixed"),
                  ("technician", "repair", "booked by Property Management")],
    "noise": [("guest_comm", "calm the guest, gather facts", "first"),
              ("property_management", "contact neighbours / building management / owner", "same day")],
    "checkout": [("guest_comm", "check cleaning plan and next arrival before promising", "same day"),
                 ("cleaning", "move the cleaning time with the checkout", "if approved"),
                 ("finops", "payment link for paid late checkout", "if paid")],
    "early_checkin": [("guest_comm", "check departure cleaning status in the plan", "same day"),
                      ("cleaning", "confirm the flat is ready", "if needed")],
    "extension": [("guest_comm", "check availability, accept on the platform", "same day"),
                  ("central_ops", "calendar / manual booking", "if platform fails"),
                  ("cleaning", "remove the old departure cleaning", "always")],
    "item_request": [("guest_comm", "check the building has the item", "first"),
                     ("cleaning", "bring the item (job in the plan)", "if available"),
                     ("guest_experience", "compensation if an essential item is missing (weekdays)", "if essential")],
    "pests": [("guest_comm", "photos, apologise, offer move", "at once"),
              ("property_management", "book pest control, block the flat", "at once"),
              ("technician", "pest control (two visits)", "booked by Property Management"),
              ("central_ops", "relocation and block calendar", "if needed"),
              ("guest_experience", "refund / compensation", "always")],
    "mould": [("guest_comm", "photos, health question (asthma, children)", "at once"),
              ("property_management", "inspect, owner, history of the unit", "same day"),
              ("central_ops", "move if health is at risk", "if needed"),
              ("guest_experience", "compensation", "if needed")],
    "pets": [("guest_comm", "check unit rules (maxPetsAllowed, knowledge) before saying yes", "same day"),
             ("finops", "pet fee / deposit", "if allowed")],
    "parking": [("guest_comm", "check parking calendar, hold space, payment link", "same day"),
                ("finops", "payment before access instructions", "always")],
    "double_booking": [("central_ops", "confirm both paid, hold replacement: same building & type > same building equal/better > nearby same category > city", "at once"),
                       ("guest_comm", "one option, honest apology, downgrade said clearly; closes only when guest confirms", "after hold"),
                       ("cleaning", "fix cleanings of both flats", "after move"),
                       ("guest_experience", "compensation / free cancellation of unused nights", "if no flat or guest says no")],
    "other": [("guest_comm", "answer or find the owner of the question", "first")],
}


def route_plan(engine, case) -> list[dict]:
    """Arbio's process for this case type, resolved to real people who are on duty now."""
    r = engine.reservations[case.reservation_id]
    unit = engine.units[r["unit_id"]]
    steps = []
    for team, what, when in ROUTES.get(case.type, ROUTES["other"]):
        if team not in engine.playbook["teams"]:
            continue
        who, why = decision.pick_assignee(engine, team, case.type, unit["building_id"])
        steps.append({"team": team, "team_label": engine.playbook["teams"][team]["label"], "do": what, "when": when,
                      "person": who, "why": why})
    contacts = []
    if getattr(engine, "arbio", False):
        from . import world
        ctx = world.context_for(case.reservation_id, engine.now(), engine.reservations[case.reservation_id]["unit_id"])
        contacts = [{"type": c.get("type"), "name": (c.get("firstName", "") + " " + c.get("lastName", "")).strip(),
                     "phone": c.get("phone"), "email": c.get("email")} for c in ctx.get("property_contacts", [])]
    case.routing = {"steps": steps, "contacts": contacts}
    return steps


# ---------------------------------------------------------------- diagnosis loop state
def update_diagnosis(case, hypotheses: list[dict], next_test: str | None, remote_fixable: bool, evidence_sources: list[str]):
    hyps = sorted(({"cause": h.get("cause", "?")[:120], "likelihood": max(0.0, min(1.0, float(h.get("likelihood", 0)))),
                    "evidence": (h.get("evidence") or "")[:240]} for h in hypotheses), key=lambda h: -h["likelihood"])[:5]
    d = case.diagnosis or {"rounds": 0, "history": []}
    d["rounds"] += 1
    d.update(hypotheses=hyps, next_test=next_test, remote_fixable=bool(remote_fixable), sources=evidence_sources[:8])
    top = hyps[0] if hyps else None
    d["history"].append({"round": d["rounds"], "top": top["cause"] if top else None,
                         "p": top["likelihood"] if top else None, "test": next_test})
    case.diagnosis = d
    case.log(f"Diagnosis round {d['rounds']}: " + (f"{top['cause']} ({top['likelihood']:.0%})" if top else "no hypothesis")
             + ("" if remote_fixable else " · not remote-fixable"))
    return d


def rule_diagnosis(engine, case, latest_text: str) -> None:
    """No-model fallback: playbook steps as hypotheses, so the loop is always visible."""
    spec = engine.playbook["cases"].get(case.type, {})
    steps = spec.get("self_serve") or []
    tried = case.step
    hyps = [{"cause": f"Fixable by: {s.split('.')[0][:80]}", "likelihood": round(0.6 / (i + 1), 2),
             "evidence": "playbook step"} for i, s in enumerate(steps[tried:])]
    hyps.append({"cause": "Needs someone on site", "likelihood": round(0.3 + 0.2 * tried, 2), "evidence": "after %d remote step(s)" % tried})
    update_diagnosis(case, hyps, steps[tried] if tried < len(steps) else None, tried < len(steps), ["playbook"])


# ---------------------------------------------------------------- watcher loop
def tick(engine) -> list[str]:
    """Deterministic follow-up loop. Safe to call often; acts at most once per ticket/case per condition."""
    now = engine.now()
    acted = []
    from . import ticket_worker
    for tid in ticket_worker.tick(engine):  # work tickets by phone until a human owns them with a plan
        acted.append(f"{tid} worker call")
    for tk in list(engine.tickets.values()):
        if tk.status == "done":
            continue
        flags = tk.__dict__.setdefault("_watch", set())
        unit = engine.units[tk.unit_id]
        # 1) overdue -> escalate one level and re-route to someone on duty
        if tk.due < now and "overdue" not in flags:
            flags.add("overdue")
            old_p, old_a = tk.priority, tk.assignee
            ladder = ["low", "normal", "high", "urgent", "emergency"]
            tk.priority = ladder[min(ladder.index(tk.priority) + 1, len(ladder) - 1)]
            who, why = decision.pick_assignee(engine, tk.team, engine.cases[tk.case_id].type, unit["building_id"])
            if who != tk.assignee:
                tk.assignee = who
            tk.due = now + timedelta(hours=1)
            tk.log(f"Watcher: overdue -> priority {old_p}->{tk.priority}" + (f", re-routed {old_a}->{who} ({why})" if who != old_a else ""), "watcher")
            acted.append(f"{tk.id} overdue")
        # 2) assignee went off shift -> re-route
        member = next((m for m in engine.playbook["teams"][tk.team]["members"] if m["name"] == tk.assignee), None)
        if member and member.get("availability"):
            from . import world
            if not world.on_duty(member, now):
                key = f"offshift-{now:%Y%m%d%H}"
                if key not in flags:
                    flags.add(key)
                    who, why = decision.pick_assignee(engine, tk.team, engine.cases[tk.case_id].type, unit["building_id"])
                    if who != tk.assignee:
                        tk.log(f"Watcher: {tk.assignee} is off shift now -> handed over to {who} ({why})", "watcher")
                        tk.assignee = who
                        acted.append(f"{tk.id} handover")
    for c in engine.cases.values():
        if c.status == "resolved":
            continue
        flags = c.__dict__.setdefault("_watch", set())
        if c.type == "double_booking":
            continue  # Arbio: hold a replacement before telling the guest anything
        opened = c.opened.isoformat()
        last_host = max((m["at"] for m in engine.messages[c.reservation_id]
                         if m["from"] == "host" and m.get("tag") != "history" and m["at"] >= opened), default=opened)
        # 3) emergencies: guest update at least every 30 min (Arbio building-emergency rule)
        if c.priority in ("urgent", "emergency") and c.status == "escalated" and last_host:
            from datetime import datetime
            gap = now - datetime.fromisoformat(last_host)
            slot = f"upd-{int((now - c.opened).total_seconds() // 1800)}"
            if gap >= timedelta(minutes=30) and slot not in flags:
                flags.add(slot)
                engine._host(c.reservation_id, "Quick update: we are still on it and I'll keep you posted. "
                             "Reply here any time if anything changes.", {"tag": "update", "by": "watcher"})
                c.log("Watcher: 30-minute guest update sent")
                acted.append(f"{c.id} guest update")
        # 4) decisions waiting > 60 min -> property management lead
        waiting = [engine.tickets[t] for t in c.tickets if engine.tickets[t].status == "open"
                   and engine.tickets[t].team == "property_management"]
        for tk in waiting:
            if now - tk.created > timedelta(minutes=60) and "lead" not in tk.__dict__.setdefault("_watch", set()):
                tk._watch.add("lead")
                tk.log("Watcher: no decision for 60 min -> flagged to the Property Management lead (spend / move)", "watcher")
                acted.append(f"{tk.id} lead")
    if acted:
        engine.activity.append({"at": now.isoformat(), "rid": None, "agent": "watcher", "tool": "tick",
                                "input": {"actions": ", ".join(acted)}, "result": {}})
        engine.version += 1
    return acted


# ---------------------------------------------------------------- conflict detector (proactive, cross-booking)
def scan_conflicts(engine) -> list[str]:
    """Find problems before a guest does: double bookings in the same unit. Opens a proactive case once."""
    found = []
    seen = engine.__dict__.setdefault("_conflicts", set())
    res = [r for r in engine.reservations.values() if r["id"] != "rsv-test-guest" and r.get("lifecycle") not in ("cancelled", "expired", "no_show", "completed", "post_checkout")]
    for i, a in enumerate(res):
        for b in res[i + 1:]:
            if a["unit_id"] != b["unit_id"] or not (a["check_in"] < b["check_out"] and b["check_in"] < a["check_out"]):
                continue
            key = tuple(sorted((a["id"], b["id"])))
            if key in seen:
                continue
            seen.add(key)
            later = max(a, b, key=lambda r: r["check_in"])
            earlier = a if later is b else b
            for rid in (a["id"], b["id"]):
                if rid not in engine.focus:
                    engine.focus.append(rid)
                    engine.messages.setdefault(rid, [])
            unit = engine.units[later["unit_id"]]
            case = engine.new_case(later["id"], "double_booking", "urgent",
                                   f"Conflict detector: {unit['name']} is double-booked: {earlier['guest_name']} "
                                   f"({earlier['channel']}, {earlier['check_in']:%d %b}-{earlier['check_out']:%d %b}) overlaps "
                                   f"{later['guest_name']} ({later['channel']}, {later['check_in']:%d %b}-{later['check_out']:%d %b})")
            case.status = "escalated"
            engine.add_ticket(case, "central_ops", "unit", f"Double booking {unit['name']}: hold a replacement flat for "
                              f"{later['guest_name']} before telling anyone", "urgent", 4,
                              "Arbio process 10: check both are paid, hold the best replacement (same building first), one honest offer")
            engine.add_ticket(case, "guest_comm", "reservation", f"Offer {later['guest_name']} the held flat (one option, apology, "
                              "downgrade said clearly); case closes only when the guest confirms", "high", 24,
                              "Arbio process 10: no answer is not a yes")
            route_plan(engine, case)
            found.append(f"double booking {unit['name']}")
    if found:
        engine.activity.append({"at": engine.now().isoformat(), "rid": None, "agent": "watcher", "tool": "conflict_scan",
                                "input": {"actions": ", ".join(found)}, "result": {}})
        engine.version += 1
    return found
