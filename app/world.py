"""Arbio's world, loaded from their data pack (data/arbio/, invented data in their real shape).

Gives the engine what it needs (buildings / units / reservations in FixFlow's shape, with
city -> property -> building -> unit inheritance applied), plus the rich context the agents read:
knowledge entries, equipment, check-in steps, the cleaning & repair plan, open repair jobs, the ops
mailbox, people and their availability, the existing guest conversations, and the 14 situations
with their timed events for replay.

The clock is simulated: it starts at Arbio's snapshot (Sat 28 Nov 2026, 10:00 Europe/Berlin) and
runs in real time from there; replaying a situation event jumps it forward to that event.
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timedelta
from functools import lru_cache
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data" / "arbio"


def available() -> bool:
    return (DATA / "units.json").exists()


def _load(name):
    return json.loads((DATA / f"{name}.json").read_text())


def _dt(s: str) -> datetime:
    """ISO with offset -> naive local (Europe/Berlin) time, which is what the engine uses."""
    return datetime.fromisoformat(s.replace("Z", "+00:00")).replace(tzinfo=None) if "+" in s or "Z" in s else datetime.fromisoformat(s)


# ---------------------------------------------------------------- clock
class Clock:
    def __init__(self, start: datetime) -> None:
        self.start = start
        self.reset()

    def reset(self) -> None:
        self.sim = self.start
        self.real = datetime.now()

    def now(self) -> datetime:
        return (self.sim + (datetime.now() - self.real)).replace(second=0, microsecond=0)

    def jump_to(self, t: datetime) -> None:
        if t > self.now():
            self.sim, self.real = t, datetime.now()


@lru_cache(maxsize=1)
def raw() -> dict:
    return {n: _load(n) for n in ["_meta", "properties", "units", "reservations", "conversations", "knowledge",
                                  "people", "cleaning_and_repairs", "smart_locks", "emails", "situations"]}


SNAPSHOT = None
CLOCK: Clock | None = None
if available():
    SNAPSHOT = _dt(raw()["_meta"]["snapshotAt"])
    CLOCK = Clock(SNAPSHOT)


# ---------------------------------------------------------------- teams and people
TEAM_KEYS = {"guest_comm_de_at": "guest_comm", "property_management_de": "property_management",
             "property_management_at": "property_management", "guest_experience": "guest_experience",
             "central_ops": "central_ops", "finops": "finops", "CleanCrew Berlin": "cleaning", "Sauber & Co Wien": "cleaning"}
SKILLS = [("heating", r"heating|boiler|gas"), ("plumbing", r"plumb|water"), ("electrics", r"electric"),
          ("appliances", r"appliance"), ("pests", r"pest|bed bug"), ("access", r"spare key|car|field|on site|locksmith"),
          ("cleaning", r"clean"), ("refunds", r"compensation|refund|payment|deposit"), ("reservations", r"calendar|relocation|availability"),
          ("guest", r"guest communication|answers guests")]


def teams() -> dict:
    p = raw()["people"]
    by_id = {x["_id"]: x for x in p}
    out = {
        "guest_comm": {"label": "Guest Communication", "color": "emerald", "members": []},
        "property_management": {"label": "Property Management", "color": "violet", "members": []},
        "technician": {"label": "Technicians (external)", "color": "amber", "members": []},
        "cleaning": {"label": "Cleaning partner", "color": "sky", "members": []},
        "guest_experience": {"label": "Guest Experience", "color": "rose", "members": []},
        "central_ops": {"label": "Central Ops", "color": "indigo", "members": []},
        "finops": {"label": "FinOps", "color": "slate", "members": []},
    }
    for x in p:
        parent = by_id.get(x.get("parent") or "")
        team = None
        if x["type"] == "Technician":
            team = "technician"
        elif x["type"] in ("Employee", "Cleaner") and parent:
            team = TEAM_KEYS.get(parent["name"])
        if not team:
            continue
        text = (x["description"] + " " + (parent["description"] if parent else "") + " " + x["attributes"].get("availability", "")).lower()
        city = "Vienna" if re.search(r"vienna|wien|_at\b|austria", text + (parent["name"] if parent else "")) else (
            "Berlin" if re.search(r"berlin|_de\b|germany", text + (parent["name"] if parent else "")) else None)
        if team in ("guest_comm", "guest_experience", "central_ops", "finops"):
            city = None  # central teams cover both cities
        skills = [k for k, rx in SKILLS if re.search(rx, text)]
        out[team]["members"].append({"name": x["name"], "skills": skills, "city": city,
                                     "availability": x["attributes"].get("availability", ""), "role": x["description"]})
    return out


def on_duty(member: dict, t: datetime) -> bool:
    """Rough availability from Arbio's free-text shifts: weekends and nights thin the roster."""
    a = (member.get("availability") or "").lower()
    a = re.sub(r"on call this weekend:\s*\w+", "", a)  # "on call this weekend: Sophie" means someone else is
    weekend = t.weekday() >= 5
    night = t.hour >= 23 or t.hour < 7
    if night:
        return "night" in a or "23:00 to 07:00" in a or "on call" in a
    if weekend:
        return bool(re.search(r"sat|sun|weekend|on call|every day|emergency", a)) and "not reachable on weekends" not in a
    return not re.search(r"^weekends$", a)


# ---------------------------------------------------------------- places
def _layers():
    P = {p["pmsId"]: p for p in raw()["properties"]}
    return P


def _city_name(p_city) -> str:
    return {"BER": "Berlin", "VIE": "Vienna"}.get(p_city.get("idReference"), p_city.get("city") or "")


def build() -> tuple[dict, dict, dict]:
    """buildings, units, reservations in FixFlow's engine shape."""
    P = _layers()
    buildings, units, reservations = {}, {}, {}
    for p in P.values():
        if p["layer"] != "building":
            continue
        prop = P.get(p["parent"]) or {}
        city = P.get(prop.get("parent")) or {}
        cname = _city_name(city)
        buildings[p["resourceId"]] = {
            "id": p["resourceId"], "name": f"{(prop.get('profile') or {}).get('name', '')} · {(p.get('profile') or {}).get('name', p['idReference'])}",
            "city": cname, "address": _addr(prop), "local_team": "Property Management " + ("Berlin" if cname == "Berlin" else "Vienna"),
        }
    bld_by_pms = {p["pmsId"]: p["resourceId"] for p in P.values() if p["layer"] == "building"}
    for u in raw()["units"]:
        tech = u["profile"].get("technical") or {}
        wifi = u["profile"].get("wifiDetails") or {}
        door = next((s for s in (u.get("accessInfo") or {}).get("checkInSteps", []) if s.get("accessPoint") == "apartment_door"), None)
        door_txt = (door["accessMethods"][0]["instructions"] if door and door.get("accessMethods") else "See check-in guide")
        units[u["resourceId"]] = {
            "id": u["resourceId"], "building_id": bld_by_pms.get(u["parent"]), "name": u["profile"]["name"],
            "floor": u["profile"].get("floor"), "wifi_ssid": wifi.get("ssid"), "wifi_password": wifi.get("password"),
            "router_location": wifi.get("routerLocation") or "see unit notes", "wifi_notes": wifi.get("instructions"),
            "door": door_txt, "door_code": "(per reservation)", "heating": tech.get("heating") or "see unit notes",
            "boiler": tech.get("boiler") or "building central heating", "breaker_box": tech.get("electrical") or "see unit notes",
            "max_guests": u.get("maxOccupancy"), "pets_allowed": u.get("maxPetsAllowed", 0),
        }
    codes = {}
    for c in raw()["smart_locks"]["accessCodes"]:
        codes.setdefault(c["reservationResourceId"], []).append(c)
    for r in raw()["reservations"]:
        if r["unitResourceId"] not in units or r["lifecycleState"] in ("cancelled", "expired"):
            continue
        g = r["guest"]
        comp = g.get("composition") or {}
        notes = []
        if comp.get("children") or comp.get("infants"):
            notes.append(f"{comp.get('children', 0)} child(ren), {comp.get('infants', 0)} infant(s)")
        if comp.get("pets"):
            notes.append(f"{comp['pets']} pet(s)")
        if (g.get("trip") or {}).get("purposeOfTravel"):
            notes.append(g["trip"]["purposeOfTravel"])
        if (g.get("trip") or {}).get("estimatedArrivalTime"):
            notes.append("ETA " + g["trip"]["estimatedArrivalTime"])
        active = [c for c in codes.get(r["resourceId"], []) if c.get("status") in ("active", "scheduled", None)] or codes.get(r["resourceId"], [])
        reservations[r["resourceId"]] = {
            "id": r["resourceId"], "unit_id": r["unitResourceId"], "guest_name": g["fullName"], "guest_phone": g.get("phone"),
            "language": (g.get("preferredLanguage") or "en")[:2], "guests": comp.get("numberOfGuests", 1),
            "check_in": datetime.fromisoformat(f"{r['arrivalDate']}T{r.get('checkInTime') or '15:00'}"),
            "check_out": datetime.fromisoformat(f"{r['departureDate']}T{r.get('checkOutTime') or '11:00'}"),
            "channel": r["channelName"], "notes": ", ".join(notes), "lifecycle": r["lifecycleState"],
            "payment": r["paymentState"], "door_code": active[0]["code"] if active else None,
            "paid": r.get("totalPaid"), "price": r.get("totalPrice"),
            "nights": (datetime.fromisoformat(r["departureDate"]) - datetime.fromisoformat(r["arrivalDate"])).days,
        }
    return buildings, units, reservations


def _addr(prop) -> str:
    a = (prop.get("profile") or {}).get("address") or {}
    return f"{a.get('street', '')} {a.get('houseNumber', '')}, {a.get('zipCode', '')} {a.get('city', '')}".strip(" ,")


# ---------------------------------------------------------------- conversations
def conversation_history(rid: str) -> list[dict]:
    out = []
    for c in raw()["conversations"]:
        if c["reservationResourceId"] != rid:
            continue
        for m in sorted(c["messages"], key=lambda m: m["date"]):
            who = "guest" if m["isIncoming"] else "host"
            out.append({"at": _dt(m["date"]).isoformat(), "from": who, "text": m["body"],
                        "by": m.get("sentBy") or ("guest" if m["isIncoming"] else "Arbio"), "tag": "history"})
    return out


def interesting_reservations(t: datetime) -> list[str]:
    """Situation guests first, then everyone in house or arriving within a day."""
    sit = [r for s in raw()["situations"] for r in s["refs"].get("reservationResourceIds", [])]
    sit += [e["refs"]["reservationResourceId"] for s in raw()["situations"] for e in s["whatCanStillHappen"]
            if (e.get("refs") or {}).get("reservationResourceId")]
    seen, out = set(), []
    for rid in sit:
        if rid not in seen:
            seen.add(rid); out.append(rid)
    for r in raw()["reservations"]:
        if r["resourceId"] in seen or r["lifecycleState"] not in ("during_stay", "pre_checkin", "confirmed"):
            continue
        a = datetime.fromisoformat(r["arrivalDate"])
        if r["lifecycleState"] == "during_stay" or timedelta(0) <= a - t.replace(hour=0, minute=0) <= timedelta(days=1):
            seen.add(r["resourceId"]); out.append(r["resourceId"])
    return out


# ---------------------------------------------------------------- agent context
def context_for(rid: str, t: datetime, unit_id: str | None = None) -> dict:
    """Everything Arbio knows that matters for this guest's case, layered unit -> building -> property -> city."""
    R = {r["resourceId"]: r for r in raw()["reservations"]}
    U = {u["resourceId"]: u for u in raw()["units"]}
    r = R.get(rid) or {"resourceId": rid, "unitResourceId": unit_id or next(iter(U)), "lifecycleState": "during_stay",
                       "paymentState": "paid", "totalPaid": 0, "totalPrice": 0, "cancellationPolicy": "n/a",
                       "pricing": {"extras": []}}  # live test guest: unit records only
    u = U[r["unitResourceId"]]
    P = _layers()
    bld = P.get(u["parent"]) or {}
    prop = P.get(bld.get("parent")) or {}
    city = P.get(prop.get("parent")) or {}
    chain = [x["resourceId"] for x in (u, bld, prop, city) if x]

    def notes(x):
        oi = x.get("operationalInfo") or {}
        return {"notes": oi.get("notes"), "faqs": [f"{f.get('title')}: {f.get('description')}" for f in (oi.get("faqs") or [])]}

    knowledge = [{"title": k["latestRevision"]["title"], "body": k["latestRevision"]["bodyMarkdown"][:1500],
                  "written": k["latestRevision"]["createdAt"][:10], "ai_eligible": k["aiEligible"]}
                 for k in raw()["knowledge"] if k["status"] == "published" and any(l["resourceId"] in chain for l in k["links"])]
    jobs = [{"job": j["jobId"], "name": j["name"], "department": j["department"], "status": j["status"],
             "scheduled": f"{j.get('scheduledDate') or 'unscheduled'} {j.get('scheduledTime') or ''}".strip(), "assignees": j["assignees"],
             "notes": (j.get("notes") or "")[:300]}
            for j in raw()["cleaning_and_repairs"] if j["unitResourceId"] == u["resourceId"]
            and (not j.get("scheduledDate") or abs((datetime.fromisoformat(j["scheduledDate"]) - t).days) <= 7)]
    name = u["profile"]["name"]
    keys = {w for w in re.findall(r"[A-Z][a-z]+", name) if len(w) > 4}
    mails = [{"at": e["receivedAt"][:16], "from": e["from"]["name"], "subject": e["subject"], "body": e["body"][:800]}
             for e in raw()["emails"] if any(k in e["subject"] + e["body"] for k in keys)]
    locks = [d for d in raw()["smart_locks"]["devices"]
             if any(s.get("lock", {}).get("smartLockResourceId") == d["resourceId"] for s in (u.get("accessInfo") or {}).get("checkInSteps", []))]
    return {
        "unit_profile": {k: u["profile"].get(k) for k in ("name", "unitType", "floor", "beds", "facilities", "technical", "wifiDetails")},
        "unit": notes(u), "building": notes(bld), "property": notes(prop), "city": notes(city),
        "property_contacts": (prop.get("pointOfContacts") or [])[:4],
        "equipment": [f"{e['name']} ({e['status']}{', ' + e['statusNote'] if e.get('statusNote') else ''}) @ {e.get('location')}"
                      for e in u.get("equipmentAndAmenities", [])],
        "check_in_steps": [f"{s.get('name')}: {(s.get('accessMethods') or [{}])[0].get('instructions')}" for s in (u.get("accessInfo") or {}).get("checkInSteps", [])],
        "smart_locks": [{"name": d["name"], "status": d["status"], "battery": d.get("batteryLevel"), "last_seen": d.get("lastSeenAt")} for d in locks],
        "knowledge": knowledge,
        "cleaning_and_repair_plan": jobs,
        "ops_mailbox": mails,
        "reservation_raw": {"lifecycle": r["lifecycleState"], "payment": r["paymentState"], "paid": r["totalPaid"],
                            "price": r["totalPrice"], "cancellation": r["cancellationPolicy"], "extras": r["pricing"].get("extras")},
    }


# ---------------------------------------------------------------- situations
def situations() -> list[dict]:
    out = []
    for s in raw()["situations"]:
        out.append({"id": s["id"], "title": s["title"], "going_on": s["whatIsGoingOn"], "refs": s["refs"],
                    "events": [{"i": i, "at": e["at"], "kind": e["kind"], "by": e["by"], "text": e["text"],
                                "conditional": e["text"].strip().startswith("If "), "refs": e.get("refs", {})}
                               for i, e in enumerate(s["whatCanStillHappen"])]})
    return out
