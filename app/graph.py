"""Context graph: everything FixFlow knows around one guest, as nodes and edges.

Arbio's data is a linked graph (city > property > building > unit > reservation, plus knowledge, equipment,
locks, jobs, people and mail linked to those levels). FixFlow adds a live layer (case, diagnosis, verdict,
tickets, owners). build(engine, rid) walks both from the guest's booking; nodes the agents actually relied on
are flagged "used" (from the diagnosis evidence and the agents' actions), so the dashboard can show what the AI
looked at.
"""
from __future__ import annotations

import re
from datetime import datetime


def _short(t, n=220):
    t = re.sub(r"\s+", " ", str(t or "")).strip()
    return t if len(t) <= n else t[:n].rsplit(" ", 1)[0] + "…"


def build(engine, rid: str) -> dict:
    nodes: dict[str, dict] = {}
    edges: list[dict] = []

    def node(nid, kind, label, detail=""):
        nodes.setdefault(nid, {"id": nid, "kind": kind, "label": _short(label, 48), "detail": _short(detail, 600),
                               "used": False})
        return nid

    def edge(a, b, label):
        if a in nodes and b in nodes:
            edges.append({"source": a, "target": b, "label": label})

    r = engine.reservations[rid]
    u = engine.units[r["unit_id"]]
    b = engine.buildings[u["building_id"]]
    g = node(rid, "guest", r["guest_name"], f"{r['guest_name']} · {r.get('guests', 1)} guest(s) · "
             f"{r['check_in']:%d %b %H:%M} → {r['check_out']:%d %b %H:%M} · {r.get('channel', '')} · {r.get('notes') or ''}")
    un = node(u["id"], "unit", u["name"], f"Wi-Fi {u.get('wifi_ssid')} / {u.get('wifi_password')} · router: "
              f"{u.get('router_location')} · heating: {u.get('heating')} · door: {u.get('door')}")
    edge(g, un, "stays in")
    bn = node(b["id"], "building", b["name"], f"{b.get('address', '')} · local team: {b.get('local_team', '')}")
    edge(un, bn, "in building")
    ct = node("city:" + b["city"], "city", b["city"], f"City: {b['city']}")
    edge(bn, ct, "in city")

    # Arbio records around the unit (same traversal the agents use)
    if getattr(engine, "arbio", False):
        from . import world
        raw = world.raw()
        P = {p["pmsId"]: p for p in raw["properties"]}
        U = {x["resourceId"]: x for x in raw["units"]}
        ur = U.get(u["id"]) or {}
        bld = P.get(ur.get("parent")) or {}
        prop = P.get(bld.get("parent")) or {}
        if prop:
            pn = node(prop["resourceId"], "property", (prop.get("profile") or {}).get("name", "Property"),
                      (prop.get("operationalInfo") or {}).get("notes") or "")
            edge(bn, pn, "part of")
            edge(pn, ct, "in city")
            for c in (prop.get("pointOfContacts") or [])[:4]:
                cn = node(f"contact:{c.get('lastName')}", "contact", f"{c.get('firstName', '')} {c.get('lastName', '')}".strip(),
                          f"{c.get('type')} · {c.get('phone', '')}")
                edge(pn, cn, c.get("type") or "contact")
        notes = (ur.get("operationalInfo") or {}).get("notes")
        if notes:
            nn = node(f"notes:{u['id']}", "notes", "Unit notes", notes)
            edge(un, nn, "notes")
        chain = {u["id"], bld.get("resourceId"), prop.get("resourceId")} | {
            p["resourceId"] for p in raw["properties"] if p["layer"] == "city" and (p.get("idReference") == {"Berlin": "BER", "Vienna": "VIE"}.get(b["city"]))}
        for k in raw["knowledge"]:
            if k["status"] == "published" and any(l["resourceId"] in chain for l in k["links"]):
                kn = node(k["resourceId"], "knowledge", k["latestRevision"]["title"], k["latestRevision"]["bodyMarkdown"])
                target = next((l["resourceId"] for l in k["links"] if l["resourceId"] in nodes), un)
                edge(kn, target if target in nodes else un, "knowledge about")
        for e in ur.get("equipmentAndAmenities", [])[:8]:
            en = node(e["resourceId"], "equipment", e["name"], f"{e['status']} · {e.get('location') or ''} · {e.get('statusNote') or ''}")
            edge(un, en, "has")
        for s in (ur.get("accessInfo") or {}).get("checkInSteps", []):
            lock = (s.get("lock") or {}).get("smartLockResourceId")
            dev = next((d for d in raw["smart_locks"]["devices"] if d["resourceId"] == lock), None)
            if dev:
                ln = node(lock, "lock", dev["name"], f"{dev['status']} · battery {dev.get('batteryLevel')} · last seen {dev.get('lastSeenAt')}")
                edge(un, ln, s.get("name") or "lock")
        now = engine.now()
        for j in raw["cleaning_and_repairs"]:
            if j["unitResourceId"] == u["id"] and j.get("scheduledDate") and abs((datetime.fromisoformat(j["scheduledDate"]) - now).days) <= 3:
                jn = node(f"job:{j['jobId']}", "job", j["name"], f"{j['department']} · {j['status']} · {j['scheduledDate']} · "
                          f"{', '.join(j['assignees'])} · {j.get('notes') or ''}")
                edge(un, jn, "plan")
        keys = {w for w in re.findall(r"[A-Z][a-z]+", u["name"]) if len(w) > 4}
        for m in raw["emails"]:
            if any(k in m["subject"] + m["body"] for k in keys):
                mn = node(m["id"], "email", m["subject"], f"From {m['from']['name']}: {m['body']}")
                edge(mn, bn, "mentions")
        nxt = min((x for x in engine.reservations.values() if x["unit_id"] == u["id"] and x["id"] != rid
                   and x["check_in"] >= now), key=lambda x: x["check_in"], default=None)
        if nxt:
            xn = node(nxt["id"], "guest", nxt["guest_name"] + " (next guest)", f"arrives {nxt['check_in']:%a %d %b %H:%M} · {nxt.get('notes') or ''}")
            edge(un, xn, "next arrival")

    # FixFlow live layer
    for c in [c for c in engine.cases.values() if c.reservation_id == rid]:
        cn = node(c.id, "case", f"{c.id} {engine.playbook['cases'][c.type]['label']}", f"{c.status} · priority {c.priority} · "
                  + "; ".join(x["text"] for x in c.timeline[-4:]))
        edge(g, cn, "reported")
        v = engine.verdicts.get(c.id)
        if v:
            vn = node(f"verdict:{c.id}", "decision", f"Decision: {v['mode']} ({v['score']})", "; ".join(v.get("reasons", [])))
            edge(cn, vn, "decided")
        if c.diagnosis and c.diagnosis.get("hypotheses"):
            top = c.diagnosis["hypotheses"][0]
            dn = node(f"diag:{c.id}", "diagnosis", f"{top['cause']} ({round(top['likelihood'] * 100)}%)",
                      " | ".join(f"{h['cause']} {round(h['likelihood'] * 100)}% · {h.get('evidence') or ''}" for h in c.diagnosis["hypotheses"]))
            edge(cn, dn, "diagnosis")
            for src in c.diagnosis.get("sources", []):  # mark what the evidence came from
                _mark_used(nodes, src)
        for tid in c.tickets:
            t = engine.tickets.get(tid)
            if not t:
                continue
            tn = node(t.id, "ticket", f"{t.id} {t.title}", f"{t.team} · {t.status} · {t.priority} · due {t.due:%a %H:%M} · "
                      + "; ".join(h["text"] for h in t.history[-3:]))
            edge(cn, tn, "ticket")
            team = engine.playbook["teams"].get(t.team, {}).get("label", t.team)
            tm = node("team:" + t.team, "team", team, team)
            pn = node("person:" + (t.assignee or "?"), "person", t.assignee or "unassigned",
                      next((m.get("availability", "") for m in engine.playbook["teams"].get(t.team, {}).get("members", [])
                            if m["name"] == t.assignee), ""))
            edge(tn, pn, "owner")
            edge(pn, tm, "member of")
    # things the agents used: diagnosis sources + tool inputs that name records
    for a in engine.activity:
        if a.get("rid") != rid:
            continue
        for v in (a.get("input") or {}).values():
            if isinstance(v, list):
                for s in v:
                    _mark_used(nodes, str(s))
            elif isinstance(v, str):
                _mark_used(nodes, v, loose=False)
    for n in nodes.values():
        if n["kind"] in ("guest", "unit", "case", "diagnosis", "decision", "ticket"):
            n["used"] = n["used"] or n["kind"] != "guest" or n["id"] == rid
    used = sum(n["used"] for n in nodes.values())
    return {"reservation": rid, "nodes": list(nodes.values()), "edges": edges,
            "stats": {"nodes": len(nodes), "edges": len(edges), "used": used}}


def _mark_used(nodes: dict, text: str, loose: bool = True) -> None:
    t = text.lower()
    for n in nodes.values():
        lab = n["label"].lower().rstrip("…")
        if (lab and len(lab) > 5 and lab in t) or (loose and (
                ("knowledge" in t and n["kind"] == "knowledge" and any(w in t for w in lab.split()[:3] if len(w) > 4))
                or ("unit notes" in t and n["kind"] == "notes") or ("notes" in t and n["kind"] == "notes")
                or ("mailbox" in t and n["kind"] == "email") or ("lock" in t and n["kind"] == "lock")
                or ("plan" in t and n["kind"] == "job") or ("equipment" in t and n["kind"] == "equipment")
                or ("wifi" in t and n["kind"] == "unit"))):
            n["used"] = True
