"""The operations mailbox, worked as a queue: the problem before the guest finds it.

Guest chat is the channel everybody watches. It is also the late one. A building manager writes that
the door code changes on Monday, a landlord forwards a maintenance notice, a neighbour's agent reports
a party: none of that arrives in guest chat, and by the time it does it is a guest standing outside a
door that will not open.

So each message is resolved the way an operations person would resolve it: who sent it, which building
they mean, which flats are inside it, which reservations are in those flats, and which named guests are
therefore about to be affected. Then what it actually asks of us, and who owns the answer.

The counterparties here are real and have no rows in people.json: Hausverwaltungen hold the boiler-room
key, the monthly door code, and the power to escalate to the owner. Treating them as actors rather than
as text is most of the value.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path

from .obs import log

ROOT = Path(__file__).resolve().parents[1]
D = ROOT / "data" / "arbio"

# What a message is asking of us. Order matters: the first match wins.
KINDS: list[tuple[str, str, tuple[str, ...]]] = [
    ("access_change", "A code or key changes on a date",
     ("türcode", "turcode", "door code", "code ab", "schlüssel", "zugangscode", "neuer code")),
    ("complaint_about_us", "Somebody is complaining about our guest",
     ("lärmbeschwerde", "beschwerde", "complaint", "ruhestörung", "noise", "polizei", "police")),
    ("works_notice", "Work in the building that will affect guests",
     ("wartung", "wartungsarbeiten", "maintenance", "sperrung", "abstellung", "ausfall", "arbeiten")),
    ("quote", "A price we have to decide on",
     ("angebot", "kostenvoranschlag", "quote", "offer", "eur", "€")),
    ("invoice", "Money out, no guest impact", ("invoice", "rechnung", "payment", "abrechnung")),
]

OWNER = {
    "access_change": ("property_management", "the code has to reach every arriving guest before it changes"),
    "complaint_about_us": ("guest_experience", "a complaint against our guest can cost us the flat"),
    "works_notice": ("property_management", "guests in that building need telling before they find out"),
    "quote": ("property_management", "spending decision, and over budget it is the owner's call"),
    "invoice": ("finops", "finance only"),
}

_DATE = re.compile(r"\b(\d{1,2})[./](\d{1,2})[./](\d{4})\b")
_CODE = re.compile(r"\b(\d{4,6})\s*#")
_MONEY = re.compile(r"(?:€|EUR)\s?([\d.]+(?:,\d{2})?)|([\d.]+(?:,\d{2})?)\s?(?:€|EUR)")
_TIME_RANGE = re.compile(r"\b(\d{1,2}[:.]\d{2})\s*(?:-|bis|to|–)\s*(\d{1,2}[:.]\d{2})\b")


def _load(name: str) -> list[dict]:
    try:
        return json.loads((D / name).read_text())
    except (OSError, ValueError):
        return []


def _day(raw) -> date | None:
    try:
        return datetime.fromisoformat(str(raw)[:10]).date()
    except (TypeError, ValueError):
        return None


@dataclass
class Item:
    """One message, resolved into something somebody can act on."""
    id: str
    received: str
    sender: str
    sender_kind: str
    subject: str
    kind: str
    means: str
    owner: str
    why_owner: str
    effective: str | None = None
    units: list[str] = field(default_factory=list)
    guests: list[dict] = field(default_factory=list)
    facts: dict = field(default_factory=dict)
    unread: bool = True
    acted: bool = False


def _sender_kind(name: str, email: str) -> str:
    text = f"{name} {email}".lower()
    if any(w in text for w in ("hausverwaltung", "verwaltung", "hv ", "grundbesitz", "sömmer", "sommer")):
        return "building_management"
    if any(w in text for w in ("haustechnik", "technik", "sanitär", "elektro", "installateur")):
        return "technician"
    if any(w in text for w in ("booking.com", "airbnb", "expedia", "partner hub")):
        return "platform"
    if any(w in text for w in ("eigentümer", "owner", "gmbh")):
        return "owner"
    return "other"


def _classify(subject: str, body: str) -> tuple[str, str]:
    text = f"{subject} {body}".lower()
    for key, means, words in KINDS:
        if any(w in text for w in words):
            return key, means
    return "other", "Unclear; a person should read it"


def _units_in(text: str) -> list[str]:
    """Which flats a message is about.

    Matched the way a person reads an address line: the street and number the building sits on, the
    property's own name, or a specific flat's name. A street match means the whole building, which is
    correct for a door code and for maintenance; a flat name narrows it to that flat.
    """
    low = " ".join(text.lower().split())
    units = _load("units.json")
    props = {p["resourceId"]: p for p in _load("properties.json")}

    # a named flat beats everything else: "Top 12" is one flat, not a building
    named = [u["resourceId"] for u in units
             if (n := str((u.get("profile") or {}).get("name") or "")) and len(n) > 4 and n.lower() in low]
    if not named:
        # Arbio's Viennese flats are written "Top 12" in letters but carry a different internal name,
        # so match the listing name the operator sees on the booking instead
        for u in units:
            listing = str(u.get("idReference") or "")
            for r in _load("reservations.json"):
                if r.get("unitResourceId") != u["resourceId"]:
                    continue
                ln = str(r.get("listingName") or "")
                if ln and len(ln) > 4 and ln.lower() in low:
                    named.append(u["resourceId"])
                    break
            if listing and listing.lower() in low:
                named.append(u["resourceId"])
    if not named:
        # The operator's own knowledge base is the alias dictionary: an article titled "Penthouse
        # Top 12" links to the flat a Hausverwaltung calls "Top 12". Their vocabulary, not ours.
        for art in _load("knowledge.json"):
            title = str(((art.get("latestRevision") or {}).get("title") or ""))
            links = [l.get("resourceId", "") for l in art.get("links", [])]
            flats = [r for r in links if r.startswith("unt-")]
            if not flats:
                continue
            for token in re.findall(r"\b(?:top|apt|apartment|flat|wohnung|studio)\s?\d{1,3}\b", title, re.I):
                if token.lower() in low:
                    named += flats
                    break
    if named:
        return list(dict.fromkeys(named))

    roots: set[str] = set()
    for p in props.values():
        prof = p.get("profile") or {}
        addr = prof.get("address") or {}
        street, number = str(addr.get("street") or ""), str(addr.get("houseNumber") or "")
        name = str(prof.get("name") or "")
        hit = False
        if street and len(street) > 5 and street.lower() in low:
            # a street alone is enough; with the number it is certain
            hit = not number or f"{street} {number}".lower() in low or f"{street.lower()} {number}" in low
        if not hit and name and len(name) > 4 and name.lower() in low:
            hit = True
        if hit and p.get("pmsId"):
            roots.add(str(p["pmsId"]))

    if not roots:
        return []
    out = []
    for u in units:
        path = str(u.get("pmsId") or "")
        if any(path == r or path.startswith(r + ".") for r in roots):
            out.append(u["resourceId"])
    return out


def _guests_for(units: list[str], since: date, horizon_days: int = 21) -> list[dict]:
    out = []
    for r in _load("reservations.json"):
        if r.get("unitResourceId") not in units:
            continue
        arr = _day(r.get("arrivalDate") or r.get("checkInDate"))
        dep = _day(r.get("departureDate") or r.get("checkOutDate"))
        if not arr:
            continue
        here_now = dep and arr <= since <= dep
        soon = since <= arr <= date.fromordinal(since.toordinal() + horizon_days)
        if here_now or soon:
            g = r.get("guest") or {}
            out.append({"reservation": r.get("resourceId"),
                        "guest": g.get("fullName") or r.get("guestName") or "guest",
                        "arrival": arr.isoformat(), "in_flat_now": bool(here_now),
                        "unit": r.get("unitResourceId")})
    out.sort(key=lambda x: (not x["in_flat_now"], x["arrival"]))
    return out


def _facts(kind: str, body: str) -> dict:
    f: dict = {}
    if codes := _CODE.findall(body):
        f["new_code"] = codes[0]
    if m := re.search(r"\bab (?:dem )?(\d{1,2}[./]\d{1,2}[./]\d{4})", body, re.I):
        f["from"] = m.group(1)
    if t := _TIME_RANGE.search(body):
        f["window"] = f"{t.group(1)}-{t.group(2)}"
    if kind == "quote":
        amounts = [a or b for a, b in _MONEY.findall(body)]
        if amounts:
            f["amount_eur"] = max(amounts, key=lambda x: float(x.replace(".", "").replace(",", ".")))
    if m := re.search(r"\b(\d{1,2}[./]\d{1,2}\.?(?:\s*[-–]\s*\d{1,2}[./]\d{1,2}\.?)?)\b", body):
        f.setdefault("dates_mentioned", m.group(1))
    return f


def _effective(facts: dict, received: date | None) -> date | None:
    raw = facts.get("from")
    if not raw:
        return received
    try:
        d, m, y = (int(x) for x in raw.replace("/", ".").split("."))
        return date(y, m, d)
    except ValueError:
        return received


def read(today: date | None = None) -> list[Item]:
    """Work the mailbox: every message, resolved and owned."""
    today = today or date.today()
    items: list[Item] = []
    for m in _load("emails.json"):
        sender = m.get("from") or {}
        name = sender.get("name", "") if isinstance(sender, dict) else str(sender)
        addr = sender.get("email", "") if isinstance(sender, dict) else ""
        subject = str(m.get("subject") or "")
        body = str(m.get("body") or "")
        kind, means = _classify(subject, body)
        owner, why = OWNER.get(kind, ("guest_comm", "somebody has to read it"))
        facts = _facts(kind, body)
        received = _day(m.get("receivedAt"))
        eff = _effective(facts, received)
        units = _units_in(f"{subject} {body}")
        items.append(Item(
            id=str(m.get("id") or subject[:24]), received=str(m.get("receivedAt"))[:16],
            sender=name or addr, sender_kind=_sender_kind(name, addr), subject=subject,
            kind=kind, means=means, owner=owner, why_owner=why,
            effective=eff.isoformat() if eff else None, units=units,
            guests=_guests_for(units, eff or today) if units else [],
            facts=facts, unread=not (m.get("isRead") or m.get("read")),
        ))
    items.sort(key=lambda i: (not i.unread, i.received), reverse=False)
    return items


def queue(today: date | None = None) -> dict:
    """The inbox as work: what is waiting, who it affects, and what it is costing to leave it."""
    items = read(today)
    actionable = [i for i in items if i.kind != "invoice"]
    exposed = sum(len(i.guests) for i in actionable)
    now_in_flat = sum(1 for i in actionable for g in i.guests if g["in_flat_now"])
    return {
        "messages": len(items),
        "unread": sum(1 for i in items if i.unread),
        "needing_action": len(actionable),
        "guests_affected": exposed,
        "guests_in_the_flat_right_now": now_in_flat,
        "counterparties": sorted({i.sender_kind for i in items}),
        "items": [i.__dict__ for i in items],
    }


def to_case(engine, item_id: str, today: date | None = None) -> dict:
    """Open the case this message implies, before a guest has to report it."""
    item = next((i for i in read(today) if i.id == item_id), None)
    if not item:
        return {"ok": False, "error": "no such message"}
    if not item.guests:
        return {"ok": False, "error": "nobody is affected by this one"}
    target = item.guests[0]
    rid = next((k for k, v in engine.reservations.items()
                if v.get("id") == target["reservation"] or k == target["reservation"]), None)
    if rid is None:
        return {"ok": False, "error": "that reservation is not loaded in this world"}
    kind_to_case = {"access_change": "access", "works_notice": "heating",
                    "complaint_about_us": "noise", "quote": "appliance"}
    ctype = kind_to_case.get(item.kind, "other")
    case = engine.new_case(rid, ctype, "high",
                           f"From the operations mailbox: {item.subject}")
    case.log(f"Opened from mail, not from the guest. {item.sender} ({item.sender_kind}) wrote on "
             f"{item.received}. {item.means}. Affects {len(item.guests)} guests"
             + (f", effective {item.effective}" if item.effective else "") + ".")
    log("inbox", "case_from_mail", mail=item.id, kind=item.kind, case=case.id,
        guests=len(item.guests), owner=item.owner)
    engine.version += 1
    return {"ok": True, "case": case.id, "reservation": rid, "affects": item.guests,
            "owner": item.owner, "why": item.why_owner}
