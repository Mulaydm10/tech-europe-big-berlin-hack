"""FixFlow engine: guest message -> case -> self-serve fix or tickets -> tickets that keep
themselves up to date -> guest told only what they need."""
from __future__ import annotations

import itertools
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

import yaml

from . import data, llm
from .agent import Agents
from . import decision, loops

PLAYBOOK = yaml.safe_load((Path(__file__).parent / "playbook.yaml").read_text())
SYNTH_TEAMS = PLAYBOOK["teams"]
SEVERITY_RANK = {"low": 0, "normal": 1, "high": 2, "urgent": 3, "emergency": 4}

FIXED = re.compile(r"\b(yes|yep|works|working now|fixed|solved|that did it|it's ok|all good|perfect|great,? thanks)\b", re.I)
NOT_FIXED = re.compile(r"\b(no|nope|still|doesn'?t|does not|didn'?t|not working|same|nothing)\b", re.I)
CHASE = re.compile(r"(still waiting|nobody came|no one came|anyone coming|when will|how long|where is)", re.I)


def now() -> datetime:
    """Simulated Arbio clock (starts at their snapshot) in Arbio mode, wall clock otherwise."""
    from . import world
    if data.arbio_mode() and world.CLOCK:
        return world.CLOCK.now()
    return datetime.now().replace(second=0, microsecond=0)


@dataclass
class Ticket:
    id: str
    case_id: str
    team: str
    scope: str
    title: str
    unit_id: str
    building_id: str
    reservation_id: str | None
    priority: str
    due: datetime
    status: str = "open"  # open | in_progress | done
    assignee: str | None = None
    created: datetime = field(default_factory=now)
    closed: datetime | None = None
    linked_cases: list[str] = field(default_factory=list)
    history: list[dict] = field(default_factory=list)

    def log(self, text: str, kind: str = "auto") -> None:
        self.history.append({"at": now().isoformat(), "kind": kind, "text": text})


@dataclass
class Case:
    id: str
    reservation_id: str
    type: str
    status: str  # self_serve | escalated | resolved
    step: int = 0
    priority: str = "normal"
    opened: datetime = field(default_factory=now)
    tickets: list[str] = field(default_factory=list)
    timeline: list[dict] = field(default_factory=list)
    resolved_by: str | None = None
    diagnosis: dict | None = None
    routing: dict | None = None
    repair: dict | None = None     # the guided repair session: steps, what was tried, who fixes it
    photo_asks: int = 0            # a guest is asked for a better photo once, never twice

    def log(self, text: str) -> None:
        self.timeline.append({"at": now().isoformat(), "text": text})


class Engine:
    playbook = PLAYBOOK
    now = staticmethod(now)

    def __init__(self) -> None:
        self.agent = Agents(self)
        self.reset()

    def playbook_for_agent(self) -> dict:
        return {"teams": {k: v["label"] for k, v in PLAYBOOK["teams"].items()},
                "cases": {k: {kk: vv for kk, vv in v.items() if kk != "keywords"} for k, v in PLAYBOOK["cases"].items()},
                "guides": {k: {"title": g["title"], "for": g["for"], "steps": g["steps"]} for k, g in PLAYBOOK["guides"].items()}}

    # ---------- state ----------
    def reset(self) -> None:
        from . import world
        self.arbio = data.arbio_mode()
        if self.arbio:
            world.CLOCK.reset()
            PLAYBOOK["teams"] = world.teams()
        else:
            PLAYBOOK["teams"] = SYNTH_TEAMS
        # a guest talking to us right now is not demo data: keep their stay and their words,
        # otherwise "Reset demo" drops live visitors mid-sentence and every agent tool then fails
        live = {k: v for k, v in getattr(self, "reservations", {}).items() if k.startswith("rsv-demo-")}
        live_msgs = {k: getattr(self, "messages", {}).get(k, []) for k in live}
        self.buildings, self.units, self.reservations = data.build()
        self.reservations.update(live)
        self.cases: dict[str, Case] = {}
        self.tickets: dict[str, Ticket] = {}
        self.messages: dict[str, list[dict]] = {r: [] for r in self.reservations}
        self.messages.update(live_msgs)
        self.activity: list[dict] = []
        self.live: dict | None = None
        self.verdicts: dict[str, dict] = {}
        self.ops_updates: dict[str, list[str]] = {}
        self.version = 0
        self.channel: dict[str, str] = {}
        self.copilot_cache: dict[str, tuple] = {}
        self._case_ids = itertools.count(1)
        self._ticket_ids = itertools.count(1)
        self.focus = world.interesting_reservations(now()) if self.arbio else list(self.reservations)
        if self.arbio:  # Arbio's real conversation history, up to the snapshot
            for rid in self.focus:
                self.messages[rid] = world.conversation_history(rid)
            # a blank guest for live testing (no history, no situation)
            u = next(iter(self.units))
            self.reservations["rsv-test-guest"] = {"id": "rsv-test-guest", "unit_id": u, "guest_name": "Test Guest",
                "guest_phone": None, "language": "en", "guests": 1, "check_in": now() - timedelta(days=1),
                "check_out": now() + timedelta(days=2), "channel": "direct", "notes": "live test guest",
                "lifecycle": "during_stay", "payment": "paid", "door_code": "2468", "nights": 3}
            self.focus.insert(0, "rsv-test-guest")
            self.messages["rsv-test-guest"] = []
            self._conflicts = set()
            loops.scan_conflicts(self)
            return
        for rid, r in self.reservations.items():
            if r["check_in"] <= now():
                self._say(rid, "host", f"Hi {r['guest_name'].split()[0]}, welcome to "
                          f"{self.units[r['unit_id']]['name']}! Message me here any time if something isn't right.")

    def _ctx(self, rid: str, extra: dict | None = None) -> dict:
        r = self.reservations[rid]
        u = self.units[r["unit_id"]]
        b = self.buildings[u["building_id"]]
        ctx = {**u, "unit_name": u["name"], "building_name": b["name"], "guest_name": r["guest_name"]}
        if r.get("door_code"):
            ctx["door_code"] = r["door_code"]
        ctx.update(extra or {})
        return ctx

    def _say(self, rid: str, who: str, text: str, meta: dict | None = None) -> dict:
        m = {"at": now().isoformat(), "from": who, "text": text, **(meta or {})}
        self.messages[rid].append(m)
        self.version += 1
        return m

    def _host(self, rid: str, draft: str, meta: dict | None = None) -> dict:
        r = self.reservations[rid]
        return self._say(rid, "host", llm.polish(draft, r["guest_name"].split()[0], r["language"]), meta)

    def open_case(self, rid: str) -> Case | None:
        for c in reversed(list(self.cases.values())):  # newest open case is the active one
            if c.reservation_id == rid and c.status != "resolved":
                return c
        return None

    # ---------- understanding ----------
    def classify(self, text: str) -> str | None:
        t = text.lower()
        best, score = None, 0
        for key, spec in PLAYBOOK["cases"].items():
            s = sum(len(k) for k in spec["keywords"] if k in t)
            s *= 1 + SEVERITY_RANK[spec["severity"]] / 10  # leak beats "water" in hot water
            if s > score:
                best, score = key, s
        if best:
            return best
        return llm.classify(text, {k: v["label"] for k, v in PLAYBOOK["cases"].items()})

    def _intent(self, text: str) -> str:
        if FIXED.search(text) and not NOT_FIXED.search(text):
            return "fixed"
        if NOT_FIXED.search(text):
            return "not_fixed"
        return llm.reply_intent(text) or "other"

    # ---------- main entry ----------
    def guest_message(self, rid: str, text: str, image_b64: str | None = None, channel: str | None = None) -> list[dict]:
        """One AI turn per guest at a time (calls, retries and chat can overlap)."""
        import threading
        lock = self.__dict__.setdefault("_locks", {}).setdefault(rid, threading.Lock())
        with lock:
            return self._guest_message(rid, text, image_b64, channel)

    def _guest_message(self, rid: str, text: str, image_b64: str | None = None, channel: str | None = None) -> list[dict]:
        if channel:
            self.channel[rid] = channel
        self._say(rid, "guest", text, {"channel": self.channel.get(rid, "chat"), "image": bool(image_b64)})
        start = len(self.messages[rid])
        self._prefetch_openjev(rid, start)
        # if they have had enough of troubleshooting, stop before the agent asks for anything else
        c_open = self.open_case(rid)
        if c_open is not None:
            from . import repair as _repair
            _repair.guest_has_had_enough(c_open, text)
        self._assess(rid, text)
        if self.agent.enabled():
            if image_b64:
                seen = self.agent.look(rid, image_b64)
                if seen:
                    # keep it beside the message, never inside it: pasting the Vision agent's
                    # analysis into the guest's own words shows them the AI thinking about them
                    self.messages[rid][start - 1]["vision"] = seen
            if self.agent.concierge(rid):
                self._enforce(rid, text)
                return self.messages[rid][start:]
        self._rule_path(rid, text)
        c = self.open_case(rid)
        if c and c.status == "self_serve":
            loops.rule_diagnosis(self, c, text)
        self._enforce(rid, text)
        return self.messages[rid][start:]

    # ---------- situation replay (Arbio's timed events) ----------
    def _prefetch_openjev(self, rid: str, n: int) -> None:
        """OpenJev decides first: start it on the recent conversation, in parallel with the Concierge."""
        from . import decider
        hist = self.messages[rid][-8:]
        u = self.units[self.reservations[rid]["unit_id"]]
        state = (f"Apartment: {u['name']}. Conversation (latest last):\n"
                 + "\n".join(f"{'Guest' if m['from'] == 'guest' else 'Arbio'}: {m['text']}" for m in hist))
        decider.prefetch(rid, n, state)

    def take_over(self, rid: str) -> list[dict]:
        """Pick up a conversation that is already in flight at the snapshot (no new guest message)."""
        start = len(self.messages[rid])
        last_guest = next((m["text"] for m in reversed(self.messages[rid]) if m["from"] == "guest"), "")
        self._prefetch_openjev(rid, start)
        self._assess(rid, last_guest)
        if self.agent.enabled() and self.agent.concierge(rid):
            self._enforce(rid, last_guest)
            return self.messages[rid][start:]
        if last_guest and not self.open_case(rid):
            ctype = self.classify(last_guest)
            if ctype:
                self._start_case(rid, ctype)
        self._enforce(rid, last_guest)
        return self.messages[rid][start:]

    def world_event(self, rid: str, kind: str, by: str, text: str) -> list[dict]:
        """Something happens outside the chat: a technician calls back, an email, an outage, a lock battery."""
        self.activity.append({"at": now().isoformat(), "rid": rid, "agent": "world", "tool": kind,
                              "input": {"by": by, "text": text}, "result": {}})
        self.version += 1
        start = len(self.messages[rid])
        case = self.open_case(rid)
        if case:
            case.log(f"{kind.replace('_', ' ')} from {by}: {text[:160]}")
            for tid in case.tickets:
                self.tickets[tid].log(f"{kind.replace('_', ' ')} ({by}): {text[:200]}", "world")
        self.ops_updates.setdefault(rid, []).append(f"[{now():%H:%M}] {kind} from {by}: {text}")
        if self.agent.enabled():
            if case and case.status == "escalated":
                self.agent.dispatch(rid, case, {"case_id": case.id, "summary": "new information from outside the chat",
                                                "tried": "", "urgency": case.priority, "event": f"{kind} from {by}: {text}"})
            self.agent.concierge(rid, ops_update=f"{kind} from {by}: {text}")
            self._enforce(rid, "")
        return self.messages[rid][start:]

    def _ensure_relief(self, rid: str, c, v) -> None:
        """Serious case with a pending fix and no temporary help offered yet: make the Concierge offer it now."""
        from . import interim
        if c.status != "escalated" or c.__dict__.get("_relief_nudged") or not self.agent.enabled():
            return
        p = interim.plan(self, c)
        serious = v.mode in ("emergency", "escalate") and (p["vulnerable"] or c.priority in ("urgent", "emergency")
                                                           or c.type in ("mould", "pests", "leak", "access"))
        if not serious or not p["options"]:
            return
        c.__dict__["_relief_nudged"] = True
        c.log("Interim relief: prompting the Concierge to offer temporary help")
        import threading
        threading.Thread(target=self.agent.concierge, args=(rid,), daemon=True,
                         kwargs={"ops_update": "INTERIM RELIEF NEEDED NOW: the fix is pending and this case is serious. "
                                               "Offer the best temporary help from interim_relief for this severity "
                                               "(hold_flat first if a free flat is listed; otherwise follow if_no_flat)."}).start()

    def _assess(self, rid: str, text: str) -> None:
        c = self.open_case(rid)
        if c:
            v = decision.assess(self, c, text, now())
            self.verdicts[c.id] = v.as_dict()
            c.log(f"Decision engine: {v.mode.upper()} · score {v.score} · {v.priority}")
            self.version += 1

    def _enforce(self, rid: str, text: str) -> None:
        """Hard guardrail: an emergency verdict must end with a team dispatched, whatever the model did."""
        for c in self.cases.values():
            if c.reservation_id != rid or c.status == "resolved":
                continue
            v = decision.assess(self, c, text, now(), wait=10.0)  # OpenJev's answers are ready by now
            self.verdicts[c.id] = v.as_dict()
            self._ensure_relief(rid, c, v)
            if v.mode == "emergency" and not c.tickets:
                c.log("Decision engine override: emergency without a dispatch -> playbook tickets")
                self._escalate(c)

    def _rule_path(self, rid: str, text: str) -> None:
        """Deterministic fallback: same playbook, no model. Used without an API key or if the model fails."""
        case = self.open_case(rid)
        new_type = self.classify(text)

        if case is None:
            if new_type is None:
                self._host(rid, "Thanks for your message! Could you tell me a bit more about what isn't working?")
            else:
                self._start_case(rid, new_type)
        elif case.status == "self_serve":
            intent = self._intent(text)
            if new_type and new_type != case.type and intent == "other":
                self._start_case(rid, new_type)
            elif intent == "fixed":
                self._resolve(case, "guest (self-serve)")
                self._host(rid, "Great, glad that worked! Enjoy your stay.")
            else:
                self._next_step(case)
        else:  # escalated
            if new_type and new_type != case.type and not CHASE.search(text):
                self._start_case(rid, new_type)  # first case stays escalated with its tickets
            elif CHASE.search(text):
                self._chase(case)
            elif self._intent(text) == "fixed":
                self._guest_confirms_fixed(case)
            else:
                case.log(f"Guest added: {text}")
                for tid in case.tickets:
                    self.tickets[tid].log(f"Guest update: {text}", "guest")
                self._host(rid, "Thanks, I've added that to the ticket so the team has it.")

    # ---------- flows ----------
    def new_case(self, rid: str, ctype: str, priority: str, note: str) -> Case:
        case = Case(id=f"C-{next(self._case_ids):03d}", reservation_id=rid, type=ctype,
                    status="self_serve", priority=priority)
        self.cases[case.id] = case
        case.log(note)
        return case

    def add_ticket(self, case: Case, team: str, scope: str, title: str, priority: str,
                   sla_hours: float, reason: str) -> tuple[Ticket, bool]:
        """Create a ticket, or link to an open one for the same problem and place. Returns (ticket, linked)."""
        if team not in PLAYBOOK["teams"] or scope not in {"reservation", "unit", "building"}:
            raise ValueError("invalid team or scope")
        r = self.reservations[case.reservation_id]
        unit = self.units[r["unit_id"]]
        existing = self._find_duplicate(team, scope, unit, case.type, case)
        if existing:
            if case.id not in existing.linked_cases:
                existing.linked_cases.append(case.id)
            existing.log(f"Same problem reported by {r['guest_name']} ({case.id}): linked instead of duplicated")
            if title and title[:60].lower() not in (existing.title or "").lower():
                existing.log(f"Also asked: {title}")   # keep the new wording on the one ticket
            if SEVERITY_RANK[priority] > SEVERITY_RANK[existing.priority]:
                existing.priority = priority
                existing.log(f"Priority raised to {priority}")
            if existing.id not in case.tickets:
                case.tickets.append(existing.id)
            return existing, True
        floor = self.verdicts.get(case.id, {}).get("priority")
        if floor and SEVERITY_RANK[floor] > SEVERITY_RANK[priority]:
            reason += f" [decision engine raised priority {priority} -> {floor}]"
            priority = floor
        due, note = self._due(scope, unit["id"], sla_hours)
        tk = Ticket(id=f"T-{next(self._ticket_ids):03d}", case_id=case.id, team=team, scope=scope, title=title,
                    unit_id=unit["id"], building_id=unit["building_id"],
                    reservation_id=case.reservation_id if scope == "reservation" else None,
                    priority=priority, due=due, linked_cases=[case.id])
        tk.assignee, why = decision.pick_assignee(self, team, case.type, unit["building_id"])
        tk.log(f"Created from {case.id}, owner: {PLAYBOOK['teams'][team]['label']} -> {tk.assignee} ({why}). {reason}")
        if getattr(case, "repair", None):
            from . import repair as _repair
            tk.log(_repair.handover_note(case), "repair")   # never make the guest repeat themselves
        if note:
            tk.log(note)
        self.tickets[tk.id] = tk
        case.tickets.append(tk.id)
        return tk, False

    def update_ticket(self, tid: str, *, status: str | None = None, priority: str | None = None,
                      assignee: str | None = None, note: str | None = None, by: str = "ops") -> Ticket:
        tk = self.tickets[tid]
        if priority and priority != tk.priority:
            if priority not in SEVERITY_RANK:
                raise ValueError("bad priority")
            tk.log(f"Priority {tk.priority} -> {priority} ({by})", "team")
            tk.priority = priority
        if assignee and assignee != tk.assignee:
            if assignee not in [m["name"] for m in PLAYBOOK["teams"][tk.team]["members"]]:
                raise ValueError("assignee not in team")
            tk.log(f"Reassigned {tk.assignee} -> {assignee} ({by})", "team")
            tk.assignee = assignee
        if note:
            tk.log(f"Note ({by}): {note}", "team")
        if status and status != tk.status:
            self.set_ticket_status(tid, status, by)
        self.version += 1
        return tk

    def _start_case(self, rid: str, ctype: str) -> Case:
        spec = PLAYBOOK["cases"][ctype]
        case = self.new_case(rid, ctype, spec["severity"], f"Opened: {spec['label']}")
        ctx = self._ctx(rid)

        if spec.get("policy") == "late_checkout":
            return self._late_checkout(case)
        if spec.get("guest_safety"):
            self._host(rid, spec["guest_safety"].format(**ctx), {"tag": "safety"})
        if spec["self_serve"]:
            g = spec.get("guide")
            self._host(rid, spec["self_serve"][0].format(**ctx), {"tag": "guide" if g else "self_serve", "guide": g})
            case.log("Self-serve step 1 sent")
        else:
            self._escalate(case)
        return case

    def _next_step(self, case: Case) -> None:
        steps = PLAYBOOK["cases"][case.type]["self_serve"]
        case.step += 1
        if case.step < len(steps):
            self._host(case.reservation_id, steps[case.step].format(**self._ctx(case.reservation_id)),
                       {"tag": "self_serve"})
            case.log(f"Self-serve step {case.step + 1} sent")
        else:
            case.log("Self-serve exhausted, escalating")
            self._escalate(case)

    def due_for(self, scope: str, unit_id: str, sla_hours: float):
        return self._due(scope, unit_id, sla_hours)

    def _due(self, scope: str, unit_id: str, sla_hours: float) -> tuple[datetime, str | None]:
        due = now() + timedelta(hours=sla_hours)
        note = None
        if scope == "unit":
            nxt = data.next_check_in(self.reservations, unit_id, now())
            if nxt and nxt["check_in"] - timedelta(hours=2) < due:
                due = nxt["check_in"] - timedelta(hours=2)
                note = f"Due moved earlier: next guest {nxt['guest_name']} arrives {nxt['check_in']:%a %H:%M}"
        return due, note

    def _escalate(self, case: Case) -> None:
        spec = PLAYBOOK["cases"][case.type]
        rid = case.reservation_id
        ctx = self._ctx(rid)
        case.status = "escalated"
        loops.route_plan(self, case)
        for t in spec["tickets"]:
            self.add_ticket(case, t["team"], t["scope"], t["title"].format(**ctx), case.priority,
                            t["sla_hours"], f"Playbook: {spec['label']}")
        case.log(f"Escalated: {len(case.tickets)} ticket(s)")
        sla = min(t["sla_hours"] for t in spec["tickets"])
        self._host(rid, spec["guest_update"].format(**ctx, sla_hours=sla), {"tag": "escalated"})

    def _find_duplicate(self, team: str, scope: str, unit: dict, ctype: str,
                        case: Case | None = None) -> Ticket | None:
        """An open ticket that is really the same job. Arbio's own rule: a second report widens the
        ticket, it does not multiply it."""
        for tk in self.tickets.values():
            if tk.status == "done" or tk.team != team:
                continue
            # the same team never holds two open tickets for one case: that is a duplicate ask,
            # whatever scope each was filed under
            if case is not None and case.id in ([tk.case_id] + list(tk.linked_cases)):
                return tk
            if tk.scope != scope:
                continue
            same_place = (
                (scope == "building" and tk.building_id == unit["building_id"])
                or (scope == "unit" and tk.unit_id == unit["id"])
                # reservation scope was never matched here, so one guest could collect several
                # tickets with the same team for the same problem
                or (scope == "reservation" and case is not None
                    and tk.reservation_id == case.reservation_id)
            )
            if same_place and self.cases[tk.case_id].type == ctype:
                return tk
        return None

    def _late_checkout(self, case: Case) -> Case:
        rid = case.reservation_id
        r = self.reservations[rid]
        nxt = data.next_check_in(self.reservations, r["unit_id"], r["check_out"])
        gap = (nxt["check_in"] - r["check_out"]) if nxt else timedelta(days=7)
        if gap >= timedelta(hours=8):
            new_out = r["check_out"] + timedelta(hours=2)
            r["check_out"] = new_out
            case.log("Auto-approved: next arrival leaves enough turnover time")
            self._resolve(case, "FixFlow (policy: turnover gap >= 8h)")
            self._host(rid, f"Good news: you can check out at **{new_out:%H:%M}** instead, no extra charge. Enjoy the extra time!")
            for tk in self.tickets.values():  # cleaning shifts with the stay
                if tk.team == "cleaning" and tk.unit_id == r["unit_id"] and tk.status != "done":
                    tk.log(f"Checkout moved to {new_out:%H:%M}, start time shifted")
        else:
            self._escalate(case)
        return case

    def _chase(self, case: Case) -> None:
        rid = case.reservation_id
        open_t = [self.tickets[t] for t in case.tickets if self.tickets[t].status != "done"]
        bumped = SEVERITY_RANK.get(case.priority, 1) < SEVERITY_RANK["urgent"]
        case.priority = "urgent" if bumped else case.priority
        for tk in open_t:
            tk.priority = case.priority
            tk.log("Guest chased: priority raised" if bumped else "Guest chased again", "guest")
        call = Ticket(id=f"T-{next(self._ticket_ids):03d}", case_id=case.id, team="guest_comm",
                      scope="reservation", title=f"Call {self.reservations[rid]['guest_name']}: waiting on {case.id}",
                      unit_id=self.reservations[rid]["unit_id"], building_id=self.units[self.reservations[rid]["unit_id"]]["building_id"],
                      reservation_id=rid, priority="urgent", due=now() + timedelta(minutes=15), linked_cases=[case.id])
        call.log("Auto-created because the guest is waiting")
        self.tickets[call.id] = call
        case.tickets.append(call.id)
        case.log("Guest chased, priority raised, call scheduled")
        status = ", ".join(f"{PLAYBOOK['teams'][t.team]['label']}: {t.status.replace('_', ' ')}" for t in open_t) or "in progress"
        self._host(rid, f"I've raised the priority and a colleague will call you within 15 minutes. Current status: {status}.")

    def _guest_confirms_fixed(self, case: Case) -> None:
        for tid in case.tickets:
            tk = self.tickets[tid]
            if tk.scope == "reservation" and tk.status != "done":
                tk.status = "done"
                tk.log("Closed: guest confirmed fixed")
            elif tk.status != "done":
                tk.log("Guest says fixed; kept open for team verification (unit/building scope)")
        self._resolve(case, "guest confirmed")
        self._host(case.reservation_id, "Thanks for confirming! Let me know if anything else comes up.")

    def _resolve(self, case: Case, by: str) -> None:
        case.status = "resolved"
        case.resolved_by = by
        case.log(f"Resolved by {by}")

    # ---------- ops side ----------
    def set_ticket_status(self, tid: str, status: str, by: str = "team") -> Ticket:
        tk = self.tickets[tid]
        tk.status = status
        tk.closed = now() if status == "done" else None
        tk.log(f"Status -> {status.replace('_', ' ')} ({by})", "team")
        self.version += 1
        team = PLAYBOOK["teams"][tk.team]["label"]
        for cid in tk.linked_cases:
            c = self.cases[cid]
            if c.status == "resolved" or tk.team == "guest_comm":
                continue
            if status == "in_progress":
                self._host(c.reservation_id, f"Update: {team} is on it now.", {"tag": "update"})
            elif status == "done":
                remaining = [t for t in c.tickets if self.tickets[t].status != "done"
                             and self.tickets[t].team != "guest_comm"]
                if remaining:
                    self._host(c.reservation_id, f"Update: {team} has finished their part. Still in progress: "
                               + ", ".join(PLAYBOOK["teams"][self.tickets[t].team]["label"] for t in remaining) + ".",
                               {"tag": "update"})
                else:
                    self._resolve(c, f"{team}")
                    self._host(c.reservation_id, "Everything should be fixed now. Is all OK on your side?", {"tag": "update"})
        return tk

    def copilot(self, case_id: str) -> dict:
        c = self.cases[case_id]
        r = self.reservations[c.reservation_id]
        u = self.units[r["unit_id"]]
        spec = PLAYBOOK["cases"][c.type]
        nxt = data.next_check_in(self.reservations, u["id"], now())
        flags = []
        if nxt and nxt["check_in"] - now() < timedelta(days=3):
            flags.append(f"Next guest {nxt['guest_name']} ({nxt['guests']} ppl{', ' + nxt['notes'] if nxt['notes'] else ''}) "
                         f"arrives {nxt['check_in']:%a %H:%M}: unit tickets must be done before.")
        if r["check_out"] - now() < timedelta(hours=24):
            flags.append(f"Guest checks out {r['check_out']:%a %H:%M}: consider a goodwill gesture, not a long fix.")
        if SEVERITY_RANK[c.priority] >= SEVERITY_RANK["urgent"]:
            flags.append("High priority: call the guest instead of messaging.")
        open_t = [self.tickets[t] for t in c.tickets if self.tickets[t].status != "done"]
        if c.status == "self_serve":
            nxt_step = f"Waiting on guest to try self-serve step {c.step + 1} of {len(spec['self_serve'])}."
            reply = "Did that help? If not, I'll send someone right away."
        elif open_t:
            nxt_step = "Chase " + ", ".join(f"{PLAYBOOK['teams'][t.team]['label']} ({t.id}, due {t.due:%H:%M})" for t in open_t)
            reply = f"Quick update: {PLAYBOOK['teams'][open_t[0].team]['label']} is scheduled before {open_t[0].due:%H:%M}. I'll message you the moment they're on the way."
        else:
            nxt_step = "All tickets done: confirm with the guest and close."
            reply = "Is everything working now?"
        facts = {"Door": f"{u['door']} · {u['door_code']}", "Wi-Fi": f"{u['wifi_ssid']} / {u['wifi_password']}",
                 "Heating": u["heating"], "Boiler": u["boiler"], "Check-out": f"{r['check_out']:%a %d %b %H:%M}",
                 "Channel": r["channel"]}
        if llm.enabled():
            key = (len(self.messages[c.reservation_id]), len(c.timeline),
                   sum(len(self.tickets[t].history) for t in c.tickets))
            hit = self.copilot_cache.get(case_id)
            if hit and hit[0] == key:
                return hit[1]
            ai = llm.copilot(self.agent.context(c.reservation_id) + "\nFOCUS CASE: " + case_id +
                             "\nCONVERSATION:\n" + "\n".join(f"{m['from']}: {m['text']}" for m in self.messages[c.reservation_id][-12:]))
            if ai:
                ai.update(case=case_id, facts=facts, ai=True, flags=flags + [f for f in ai["flags"] if f not in flags])
                self.copilot_cache[case_id] = (key, ai)
                return ai
        return {
            "case": case_id, "ai": False, "summary": f"{r['guest_name']} in {u['name']}: {spec['label']} ({c.status.replace('_', ' ')}).",
            "facts": {"Door": f"{u['door']} · {u['door_code']}", "Wi-Fi": f"{u['wifi_ssid']} / {u['wifi_password']}",
                      "Heating": u["heating"], "Boiler": u["boiler"], "Check-out": f"{r['check_out']:%a %d %b %H:%M}",
                      "Channel": r["channel"]},
            "next_step": nxt_step, "suggested_reply": reply, "flags": flags,
        }

    # ---------- serialisation ----------
    def snapshot(self) -> dict:
        def iso(v):
            return v.isoformat() if isinstance(v, datetime) else v
        return {
            "version": self.version,
            "now": now().isoformat(),
            "llm": llm.enabled(),
            "activity": self.activity[-80:],
            "live": self.live,
            "verdicts": self.verdicts,
            "channel": self.channel,
            "guides": {k: {"title": g["title"], "steps": g["steps"], "video": g.get("video")} for k, g in PLAYBOOK["guides"].items()},
            "teams": PLAYBOOK["teams"],
            "reservations": {k: {kk: iso(vv) for kk, vv in self.reservations[k].items()} | {"unit_name": self.units[self.reservations[k]["unit_id"]]["name"]}
                             for k in self.focus},
            "arbio": self.arbio,
            "messages": {k: v for k, v in self.messages.items() if k in self.focus},
            "cases": {k: {**{kk: iso(vv) for kk, vv in vars(c).items() if not kk.startswith("_")}, "label": PLAYBOOK["cases"][c.type]["label"]}
                      for k, c in self.cases.items()},
            "tickets": {k: {kk: iso(vv) for kk, vv in vars(t).items() if not kk.startswith("_")} for k, t in self.tickets.items()},
            "stats": self.stats(),
        }

    def stats(self) -> dict:
        res = [c for c in self.cases.values() if c.status == "resolved"]
        auto = [c for c in res if c.resolved_by and any(k in c.resolved_by for k in ("self-serve", "FixFlow", "ai_"))]
        open_t = [t for t in self.tickets.values() if t.status != "done"]
        done_t = [t for t in self.tickets.values() if t.status == "done" and t.closed]
        return {
            "cases": len(self.cases), "resolved": len(res), "resolved_without_human": len(auto),
            "auto_rate": round(100 * len(auto) / len(res)) if res else None,
            "open_tickets": len(open_t),
            "overdue": sum(t.due < now() for t in open_t),
            "sla_met": round(100 * sum(t.closed <= t.due for t in done_t) / len(done_t)) if done_t else None,
            "by_team": {k: sum(t.team == k for t in open_t) for k in PLAYBOOK["teams"]},
            "agent_actions": len(self.activity),
        }
