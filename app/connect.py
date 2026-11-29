"""Onboarding: connect to the systems an operator already runs, and prove your worth before they trust you.

Nobody adopts a guest-operations product by replacing their PMS. They already have one, plus a channel
manager, a cleaning app, a smart-lock vendor, a shared mailbox and a knowledge base that somebody wrote
in 2019. So the question at the start is never "will you move to us", it is "what can you tell me about
my own operation that I do not already know".

That is what this does. It connects to each source, says plainly what it found and what is missing, and
then runs the checks that need no setup at all: which of your written articles your own job records have
already contradicted, and which of your guests are about to be told the wrong thing. An operator sees a
real fault in their own data inside the first minute, before a single guest message has been handled.

Connectors are declared, not hardcoded into the engine: a new one is a row here plus a reader function.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable

from .obs import log

ROOT = Path(__file__).resolve().parents[1]
ARBIO = ROOT / "data" / "arbio"
STATE = ROOT / "data" / "onboarding.json"


@dataclass
class Source:
    """One system an operator already runs."""
    key: str
    label: str
    kind: str                     # pms | channel | housekeeping | locks | mail | knowledge | finance
    gives: tuple[str, ...]        # what the product gets out of it
    needed_for: tuple[str, ...]   # what stops working without it
    read: Callable[[], dict]
    optional: bool = False


@dataclass
class Connection:
    key: str
    state: str = "not_connected"   # not_connected | connected | failed
    rows: int = 0
    detail: dict = field(default_factory=dict)
    at: str | None = None
    error: str | None = None


def _count(name: str) -> int:
    try:
        d = json.loads((ARBIO / name).read_text())
        return len(d) if isinstance(d, list) else len(d.keys())
    except (OSError, ValueError):
        return 0


def _read_pms() -> dict:
    """Units, properties and the reservation calendar: the spine everything else hangs off."""
    return {"units": _count("units.json"), "properties": _count("properties.json"),
            "reservations": _count("reservations.json")}


def _read_housekeeping() -> dict:
    jobs = json.loads((ARBIO / "cleaning_and_repairs.json").read_text())
    return {"jobs": len(jobs),
            "cleaning": sum(1 for j in jobs if j.get("department") == "housekeeping"),
            "maintenance": sum(1 for j in jobs if j.get("department") == "maintenance"),
            "with_notes": sum(1 for j in jobs if (j.get("notes") or "").strip())}


def _read_knowledge() -> dict:
    kn = json.loads((ARBIO / "knowledge.json").read_text())
    return {"articles": len(kn),
            "guest_facing": sum(1 for k in kn if k.get("aiEligible")),
            "oldest": min((k["latestRevision"]["createdAt"][:10] for k in kn), default=None)}


def _read_mail() -> dict:
    mails = json.loads((ARBIO / "emails.json").read_text())
    return {"messages": len(mails), "unread": sum(1 for m in mails if not m.get("isRead"))}


def _read_people() -> dict:
    people = json.loads((ARBIO / "people.json").read_text())
    with_time = sum(1 for p in people if any(c.isdigit() for c in str(p.get("availability", ""))))
    return {"people": len(people), "with_stated_hours": with_time}


def _read_locks() -> dict:
    locks = json.loads((ARBIO / "smart_locks.json").read_text())
    return {"devices": len(locks)}


def _read_messaging() -> dict:
    convs = json.loads((ARBIO / "conversations.json").read_text())
    msgs = sum(len(c.get("messages", [])) for c in convs)
    return {"threads": len(convs), "messages": msgs}


SOURCES: dict[str, Source] = {s.key: s for s in [
    Source("pms", "Property management system", "pms",
           gives=("apartments", "bookings", "guest names", "check-in and check-out times"),
           needed_for=("knowing which flat and which guest a problem belongs to",), read=_read_pms),
    Source("housekeeping", "Cleaning and maintenance app", "housekeeping",
           gives=("cleaning schedule", "repair history", "what the technician wrote"),
           needed_for=("knowing what already broke here", "sending somebody"), read=_read_housekeeping),
    Source("knowledge", "Knowledge base", "knowledge",
           gives=("what guests are told about each flat and building",),
           needed_for=("answering without inventing", "spotting what is out of date"), read=_read_knowledge),
    Source("mail", "Operations mailbox", "mail",
           gives=("building management notices", "owner decisions", "third-party notices"),
           needed_for=("catching a problem before the guest does",), read=_read_mail),
    Source("messaging", "Guest messaging", "channel",
           gives=("guest conversations across channels",),
           needed_for=("talking to the guest at all",), read=_read_messaging),
    Source("people", "Team and shifts", "pms",
           gives=("who works where", "when they are reachable"),
           needed_for=("routing to a person rather than a team",), read=_read_people),
    Source("locks", "Smart locks", "locks",
           gives=("door codes", "battery levels"),
           needed_for=("getting a locked-out guest in",), read=_read_locks, optional=True),
]}

_conns: dict[str, Connection] = {}


def _load_state() -> None:
    if _conns or not STATE.exists():
        return
    try:
        for k, v in json.loads(STATE.read_text()).items():
            _conns[k] = Connection(**v)
    except (OSError, ValueError, TypeError):
        _conns.clear()


def _save() -> None:
    try:
        STATE.write_text(json.dumps({k: v.__dict__ for k, v in _conns.items()}, indent=1))
    except OSError:
        pass


def connect(key: str) -> dict:
    """Read one source and record what came back."""
    src = SOURCES.get(key)
    if not src:
        return {"ok": False, "error": f"no connector called {key!r}"}
    _load_state()
    try:
        detail = src.read()
        rows = sum(v for v in detail.values() if isinstance(v, int))
        c = Connection(key=key, state="connected" if rows else "failed", rows=rows, detail=detail,
                       at=datetime.now().isoformat(timespec="seconds"),
                       error=None if rows else "connected but returned nothing")
    except Exception as exc:  # noqa: BLE001 - a bad connector must not take the onboarding down
        c = Connection(key=key, state="failed", error=f"{type(exc).__name__}: {exc}"[:200],
                       at=datetime.now().isoformat(timespec="seconds"))
    _conns[key] = c
    _save()
    log("onboarding", "connected" if c.state == "connected" else "connect_failed",
        source=key, rows=c.rows, error=c.error)
    return {"ok": c.state == "connected", **c.__dict__, "label": src.label}


def connect_all() -> dict:
    for key in SOURCES:
        connect(key)
    return status()


def disconnect(key: str) -> dict:
    _load_state()
    _conns.pop(key, None)
    _save()
    return status()


def status() -> dict:
    """What is connected, what is missing, and what that costs."""
    _load_state()
    rows = []
    for key, src in SOURCES.items():
        c = _conns.get(key) or Connection(key=key)
        rows.append({"key": key, "label": src.label, "kind": src.kind, "optional": src.optional,
                     "gives": list(src.gives), "needed_for": list(src.needed_for),
                     "state": c.state, "rows": c.rows, "detail": c.detail, "at": c.at, "error": c.error})
    connected = [r for r in rows if r["state"] == "connected"]
    missing = [r for r in rows if r["state"] != "connected" and not r["optional"]]
    return {
        "sources": rows,
        "connected": len(connected),
        "total": len(rows),
        "records": sum(r["rows"] for r in connected),
        "ready": not missing,
        "blocked_by": [{"label": r["label"], "costs": r["needed_for"]} for r in missing],
    }


def first_look(engine=None) -> dict:
    """The point of connecting: what we can already tell them about their own operation.

    Deliberately only things that need no configuration, no training and no guest traffic, so the
    value lands before anybody has to trust us with a conversation.
    """
    from datetime import date

    from . import knowledge_audit, ledger
    st = status()
    today = engine.now().date() if engine else date.today()

    findings: list[dict] = []

    stale = knowledge_audit.summary(today)
    if stale["articles_contradicted"]:
        findings.append({
            "severity": "high",
            "headline": f"{stale['articles_contradicted']} of your guest-facing articles are already "
                        f"contradicted by your own records",
            "detail": f"{stale['guests_about_to_be_told']} arriving guests would be told something that "
                      f"is no longer true.",
            "evidence": [{"article": f["article"]["title"], "says": f["article_says"],
                          "actually": f["reality_is"],
                          "guests": f["exposed"]["count_upcoming"]} for f in stale["findings"]],
            "where": "knowledge base vs cleaning and maintenance app",
        })

    try:
        book = ledger.view()
        c = book["counts"]
        unsettled = c.get("contested", 0) + c.get("gap", 0) + c.get("stale", 0)
        if unsettled:
            findings.append({
                "severity": "medium",
                "headline": f"{unsettled} of your {c['total']} written rules cannot settle a case on their own",
                "detail": f"{c.get('contested', 0)} contradict another page, {c.get('gap', 0)} have no "
                          f"written process at all, {c.get('stale', 0)} are out of date.",
                "evidence": [{"rule": r["id"], "question": r.get("note") or r["if"]}
                             for r in book["rules"] if r["status"] in ("contested", "gap")][:4],
                "where": "your own written procedures",
            })
    except Exception:  # noqa: BLE001
        pass

    hk = next((s for s in st["sources"] if s["key"] == "housekeeping"), None)
    if hk and hk["state"] == "connected":
        d = hk["detail"]
        if d.get("jobs") and d.get("with_notes", 0) < d["jobs"] * 0.2:
            findings.append({
                "severity": "low",
                "headline": f"only {d['with_notes']} of {d['jobs']} jobs carry a note",
                "detail": "What was actually done is mostly not written down, so the next person starts "
                          "from nothing. We capture it from the call instead.",
                "evidence": [], "where": "cleaning and maintenance app",
            })

    mail = next((s for s in st["sources"] if s["key"] == "mail"), None)
    if mail and mail["state"] == "connected" and mail["detail"].get("unread"):
        findings.append({
            "severity": "medium",
            "headline": f"{mail['detail']['unread']} unread messages in the operations mailbox",
            "detail": "Building notices and owner decisions arrive here, not in guest chat. "
                      "Unread, they become a guest problem later.",
            "evidence": [], "where": "operations mailbox",
        })

    return {"connected": st["connected"], "of": st["total"], "records": st["records"],
            "ready": st["ready"], "blocked_by": st["blocked_by"], "findings": findings,
            "found": len(findings)}


def reset() -> None:
    _conns.clear()
    STATE.unlink(missing_ok=True)
