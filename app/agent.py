"""The AI core: a Claude tool-use agent that owns the guest conversation and the tickets.

The agent decides; the engine's tools enforce the guardrails (valid teams/scopes, no duplicate
tickets, deadlines pulled before the next guest's arrival, late-checkout policy). If the model is
unavailable the engine's rule path answers instead, so the demo never goes silent.
"""
from __future__ import annotations

import json
import os
from datetime import timedelta

import yaml

from . import data, llm

MAX_STEPS = 10

TOOLS = [
    {"name": "reply_to_guest",
     "description": "Send a message to the guest in their language. Short, warm, concrete. Tell them only what they need: what happens next and when. Use **bold** for codes/passwords/times.",
     "input_schema": {"type": "object", "properties": {
         "text": {"type": "string"},
         "kind": {"type": "string", "enum": ["self_serve", "safety", "escalated", "update", "info"]}},
         "required": ["text", "kind"]}},
    {"name": "open_case",
     "description": "Open a case for a new guest problem. Call once per distinct problem, before tickets.",
     "input_schema": {"type": "object", "properties": {
         "case_type": {"type": "string", "description": "A key from the playbook cases"},
         "priority": {"type": "string", "enum": ["low", "normal", "high", "urgent", "emergency"]},
         "summary": {"type": "string"}}, "required": ["case_type", "priority", "summary"]}},
    {"name": "create_ticket",
     "description": "Open a ticket for a team. If an open ticket for the same problem/place exists, the system links the case to it instead and tells you. Due time is moved earlier automatically if the next guest arrives before it.",
     "input_schema": {"type": "object", "properties": {
         "case_id": {"type": "string"},
         "team": {"type": "string", "enum": ["maintenance", "cleaning", "field", "guest_comms", "revenue"]},
         "scope": {"type": "string", "enum": ["reservation", "unit", "building"]},
         "title": {"type": "string"},
         "priority": {"type": "string", "enum": ["low", "normal", "high", "urgent", "emergency"]},
         "due_in_hours": {"type": "number"},
         "reason": {"type": "string", "description": "Why this team, scope and deadline (shown to ops)"}},
         "required": ["case_id", "team", "scope", "title", "priority", "due_in_hours", "reason"]}},
    {"name": "update_ticket",
     "description": "Change an open ticket when something new happens: priority, deadline, title, scope, or add a note for the team. Always say why.",
     "input_schema": {"type": "object", "properties": {
         "ticket_id": {"type": "string"},
         "priority": {"type": "string", "enum": ["low", "normal", "high", "urgent", "emergency"]},
         "due_in_hours": {"type": "number"},
         "title": {"type": "string"},
         "scope": {"type": "string", "enum": ["reservation", "unit", "building"]},
         "close": {"type": "boolean", "description": "Close it (only reservation-scope, or if clearly no longer needed)"},
         "note": {"type": "string"}}, "required": ["ticket_id", "note"]}},
    {"name": "resolve_case",
     "description": "Mark a case resolved (guest confirmed fixed, or solved by a self-serve step or policy).",
     "input_schema": {"type": "object", "properties": {
         "case_id": {"type": "string"},
         "resolved_by": {"type": "string", "enum": ["ai_self_serve", "ai_policy", "guest_confirmed", "team"]},
         "summary": {"type": "string"}}, "required": ["case_id", "resolved_by", "summary"]}},
    {"name": "change_checkout",
     "description": "Move this guest's checkout later. The system checks turnover policy (>= 8h before the next arrival) and refuses if it would break it.",
     "input_schema": {"type": "object", "properties": {
         "hours_later": {"type": "number"}}, "required": ["hours_later"]}},
]

SYSTEM = """You are FixFlow, the AI operations agent for Arbio, which runs hundreds of furnished short-stay apartments across Europe.
A guest is messaging you from their apartment. Your job is to take their problem all the way to fixed.

How you work:
1. Understand the problem. If it is a new problem, open_case (one per distinct problem; a guest can have several).
2. If the guest can fix it themselves, walk them through the playbook's self-serve steps ONE at a time, using the unit's real details (codes, passwords, where things are). Solving it without a person is the best outcome.
3. Escalate when self-serve steps are used up, the guest says it did not work, the playbook has no self-serve, or it is unsafe. For emergencies give the safety instruction first and escalate immediately.
4. When escalating, create the tickets the playbook suggests, but think: the right team, the right scope (reservation = only this stay; unit = the apartment, outlives the stay; building = shared areas/neighbours), a deadline that respects the next guest's arrival, and a clear reason. Use the playbook as guidance, not a cage: add or skip tickets when the situation calls for it.
5. When the guest adds information (it got worse, new detail, still waiting), UPDATE the existing tickets (priority, deadline, note) instead of creating duplicates. If they are chasing, raise priority and create a guest_comms ticket to call them.
6. When the guest confirms it is fixed, close reservation-scope tickets and resolve the case. Unit/building tickets stay open for the team to verify; add a note.
7. Always finish with reply_to_guest. Tell the guest what happens next and when, without internal detail (no ticket IDs, no team politics).

Never invent facts about the apartment that are not in the context. Write to the guest in their language (reservation.language)."""


def _iso(v):
    return v.strftime("%a %d %b %H:%M") if hasattr(v, "strftime") else v


class Agent:
    def __init__(self, engine) -> None:
        self.e = engine

    @staticmethod
    def enabled() -> bool:
        return llm.enabled()

    # ---------- context ----------
    def _context(self, rid: str) -> str:
        e = self.e
        r = e.reservations[rid]
        u = e.units[r["unit_id"]]
        b = e.buildings[u["building_id"]]
        nxt = data.next_check_in(e.reservations, u["id"], e.now())
        cases = [c for c in e.cases.values() if c.reservation_id == rid]
        related = [t for t in e.tickets.values() if t.status != "done" and
                   (t.unit_id == u["id"] or (t.scope == "building" and t.building_id == b["id"]) or t.reservation_id == rid)]
        ctx = {
            "now": _iso(e.now()),
            "reservation": {k: _iso(v) for k, v in r.items()},
            "unit": u, "building": b,
            "next_guest_in_this_unit": {"name": nxt["guest_name"], "check_in": _iso(nxt["check_in"]),
                                        "guests": nxt["guests"], "notes": nxt["notes"]} if nxt else None,
            "this_guest_cases": [{"id": c.id, "type": c.type, "status": c.status, "priority": c.priority,
                                  "self_serve_steps_sent": c.step, "tickets": c.tickets,
                                  "timeline": [x["text"] for x in c.timeline][-6:]} for c in cases],
            "open_tickets_here": [{"id": t.id, "team": t.team, "scope": t.scope, "title": t.title, "status": t.status,
                                   "priority": t.priority, "due": _iso(t.due), "cases": t.linked_cases} for t in related],
        }
        return json.dumps(ctx, default=str, ensure_ascii=False, indent=1)

    def _transcript(self, rid: str) -> list[dict]:
        msgs = []
        for m in self.e.messages[rid][-16:]:
            role = "user" if m["from"] == "guest" else "assistant"
            text = m["text"] if role == "user" else f"[sent to guest] {m['text']}"
            if msgs and msgs[-1]["role"] == role:
                msgs[-1]["content"] += "\n" + text
            else:
                msgs.append({"role": role, "content": text})
        while msgs and msgs[0]["role"] != "user":
            msgs.pop(0)
        return msgs

    # ---------- run ----------
    def handle(self, rid: str) -> bool:
        """Run the agent for the guest's latest message. Returns False if the model failed
        before replying (caller falls back to rules)."""
        client = llm._get()
        system = [
            {"type": "text", "text": SYSTEM},
            {"type": "text", "text": "PLAYBOOK (team knowledge):\n" + yaml.safe_dump(self.e.playbook_for_agent(), sort_keys=False),
             "cache_control": {"type": "ephemeral"}},
            {"type": "text", "text": "LIVE CONTEXT:\n" + self._context(rid)},
        ]
        messages = self._transcript(rid)
        self.replied = False
        self.trace: list[dict] = []
        for _ in range(MAX_STEPS):
            try:
                resp = client.messages.create(model=os.environ.get("FIXFLOW_MODEL", "claude-sonnet-5-5"),
                                              max_tokens=1200, system=system, tools=TOOLS, messages=messages)
            except Exception as ex:  # noqa: BLE001
                self.trace.append({"error": str(ex)[:200]})
                return self.replied
            messages.append({"role": "assistant", "content": resp.content})
            calls = [b for b in resp.content if b.type == "tool_use"]
            if not calls:
                break
            results = []
            for call in calls:
                out = self._run_tool(rid, call.name, call.input)
                self.trace.append({"tool": call.name, "input": call.input, "result": out})
                results.append({"type": "tool_result", "tool_use_id": call.id, "content": json.dumps(out, default=str)})
            messages.append({"role": "user", "content": results})
            if resp.stop_reason != "tool_use":
                break
        self.e.agent_traces.setdefault(rid, []).append(self.trace)
        return self.replied

    # ---------- tools (guardrails live here) ----------
    def _run_tool(self, rid: str, name: str, a: dict) -> dict:
        e = self.e
        try:
            if name == "reply_to_guest":
                e._say(rid, "host", a["text"], {"tag": a.get("kind"), "by": "ai"})
                self.replied = True
                return {"ok": True}
            if name == "open_case":
                ctype = a["case_type"] if a["case_type"] in e.playbook["cases"] else "other"
                c = e.new_case(rid, ctype, a["priority"], f"AI opened: {a['summary']}")
                return {"ok": True, "case_id": c.id}
            if name == "create_ticket":
                c = e.cases.get(a["case_id"])
                if not c:
                    return {"error": "unknown case_id; open_case first"}
                tk, linked = e.add_ticket(c, a["team"], a["scope"], a["title"], a["priority"],
                                          a["due_in_hours"], f"AI: {a['reason']}")
                if c.status != "resolved":
                    c.status = "escalated"
                return {"ok": True, "ticket_id": tk.id, "linked_to_existing": linked, "due": _iso(tk.due)}
            if name == "update_ticket":
                tk = e.tickets.get(a["ticket_id"])
                if not tk:
                    return {"error": "unknown ticket_id"}
                changes = []
                if a.get("priority") and a["priority"] != tk.priority:
                    tk.priority = a["priority"]; changes.append(f"priority -> {tk.priority}")
                if a.get("due_in_hours") is not None:
                    tk.due, note = e.due_for(tk.scope, tk.unit_id, a["due_in_hours"]); changes.append(f"due -> {_iso(tk.due)}")
                    if note:
                        changes.append(note)
                if a.get("title"):
                    tk.title = a["title"]; changes.append("title updated")
                if a.get("scope") and a["scope"] != tk.scope:
                    tk.scope = a["scope"]; changes.append(f"scope -> {tk.scope}")
                if a.get("close"):
                    tk.status = "done"; changes.append("closed")
                tk.log(f"AI: {a['note']}" + (f" ({'; '.join(changes)})" if changes else ""))
                return {"ok": True, "changes": changes}
            if name == "resolve_case":
                c = e.cases.get(a["case_id"])
                if not c:
                    return {"error": "unknown case_id"}
                e._resolve(c, a["resolved_by"])
                c.log(f"AI: {a['summary']}")
                return {"ok": True}
            if name == "change_checkout":
                r = e.reservations[rid]
                new_out = r["check_out"] + timedelta(hours=float(a["hours_later"]))
                nxt = data.next_check_in(e.reservations, r["unit_id"], r["check_out"])
                if nxt and nxt["check_in"] - new_out < timedelta(hours=8):
                    return {"ok": False, "refused": f"next guest arrives {_iso(nxt['check_in'])}; turnover needs 8h. Max: "
                            + _iso(nxt["check_in"] - timedelta(hours=8))}
                r["check_out"] = new_out
                for tk in e.tickets.values():
                    if tk.team == "cleaning" and tk.unit_id == r["unit_id"] and tk.status != "done":
                        tk.log(f"Checkout moved to {_iso(new_out)}, start time shifted")
                return {"ok": True, "new_check_out": _iso(new_out)}
            return {"error": f"unknown tool {name}"}
        except Exception as ex:  # noqa: BLE001
            return {"error": str(ex)[:200]}
