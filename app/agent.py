"""Multi-agent core.

  Concierge  - talks to the guest (chat, voice call, video call). Solves as much as it can:
               guide videos, step-by-step help, asks to see things on camera, applies policies.
  Vision     - looks at camera frames from a video call and reports what is relevant.
  Dispatcher - takes over when the Concierge cannot solve it: routes to the right operations team,
               sets scope and deadline, and keeps tickets current as new things happen.

The agents decide; the engine's tool implementations enforce the guardrails. Without a model
(no key, or an API error) the engine's rule path answers, so the demo never goes silent.
"""
from __future__ import annotations

import base64
import json
from datetime import timedelta

import yaml

from . import data, llm

PRIORITIES = ["low", "normal", "high", "urgent", "emergency"]
TEAMS = ["guest_comm", "property_management", "technician", "cleaning", "guest_experience", "central_ops", "finops"]
SCOPES = ["reservation", "unit", "building"]

def _history(e, rid):
    """What this apartment has already been through, from Arbio's own job records."""
    from . import history
    c0 = e.open_case(rid)
    r = e.reservations.get(rid) or {}
    unit = r.get("unit_id")
    if not unit:
        return None
    return history.prior(e, unit, c0.type if c0 else None)


def _repair_view(e, rid):
    from . import repair
    c0 = e.open_case(rid)
    return repair.view(c0) if c0 else None


def _pay(e, rid):
    from . import autonomy
    p = autonomy.payment_gate(e, rid)
    return None if p["allowed"] else {"blocked": True, **{k: p[k] for k in ("reason", "decider")}}


def _interim(e, rid):
    from . import interim
    c = e.open_case(rid)
    return interim.plan(e, c) if c else None


def _iso(v):
    return v.strftime("%a %d %b %H:%M") if hasattr(v, "strftime") else v


# ---------------------------------------------------------------- tool schemas
def _t(name, desc, props, req):
    return {"name": name, "description": desc,
            "input_schema": {"type": "object", "properties": props, "required": req}}

S = {"type": "string"}
SEARCH_TOOL = _t("web_search", "Search the web (Tavily) for real troubleshooting knowledge: device manuals, error codes, "
    "known fixes for a router/boiler/lock model, local services. Use it in the diagnosis loop: search, compare several "
    "candidate fixes, pick the safest one a guest can do. Cite nothing to the guest, just give the steps.",
    {"query": S}, ["query"])

DIAG_TOOL = _t("update_diagnosis", "Diagnosis loop state. Call it every turn while a problem is open: your ranked hypotheses "
    "for the cause (likelihood 0-1, evidence from Arbio's records / guest / search), the single next test that best "
    "separates them, and whether it can be fixed remotely at all.",
    {"case_id": S, "hypotheses": {"type": "array", "items": {"type": "object", "properties": {
        "cause": S, "likelihood": {"type": "number"}, "evidence": S}, "required": ["cause", "likelihood"]}},
     "next_test": S, "remote_fixable": {"type": "boolean"},
     "evidence_sources": {"type": "array", "items": S, "description": "e.g. unit notes, knowledge: <title>, plan job 123, mailbox, smart lock, web"}},
    ["case_id", "hypotheses", "remote_fixable"])
ROUTE_TOOL = _t("plan_routing", "Get Arbio's process for this case type resolved to the people on duty right now, plus "
    "owner / building management contacts. Call it before creating tickets.", {"case_id": S}, ["case_id"])

CONCIERGE_TOOLS = [SEARCH_TOOL, DIAG_TOOL,
    _t("plan_repair", "After diagnosing, write the ordered steps that would fix or settle this. Mark each "
       "with who can safely do it. This works for any problem, not just broken things: noise, a missing "
       "parcel, a lost document, a building issue, an unexpected charge, anything. who = guest only for "
       "simple safe things in their own flat; otherwise technician, cleaner, property_management, "
       "guest_comm (us), central_ops, guest_experience, building_management, third_party or "
       "emergency_services. Give the guest ONE step at a time, never a list.",
       {"steps": {"type": "array", "items": {"type": "object", "properties": {
            "instruction": S, "why": S,
            "who": {"type": "string", "enum": ["guest", "technician", "cleaner", "property_management",
                                          "guest_comm", "central_ops", "guest_experience",
                                          "building_management", "third_party", "emergency_services"]}},
            "required": ["instruction", "who"]}}},
       ["steps"]),
    _t("step_result", "Record what happened when the guest tried a step, then read the verdict: keep going, "
       "or hand over. Always call this when the guest tells you the outcome.",
       {"step": {"type": "integer"},
        "outcome": {"type": "string", "enum": ["worked", "no_change", "cannot", "unsafe", "skipped"]},
        "note": S},
       ["step", "outcome"]),
    _t("arrange_service", "Actually arrange something for the guest: a cleaner, a technician, a "
       "locksmith, supplies (heater, towels, cot), a cab that moves them, a hotel night, or the move "
       "itself. The rulebook decides whether you may book it outright or whether it waits for a named "
       "person: call it and read the answer. Never tell the guest it is done unless it comes back "
       "confirmed; if it is awaiting approval, say it is being confirmed.",
       {"service": {"type": "string", "enum": ["supplies.deliver", "cleaning.book", "technician.callout",
                                               "locksmith.callout", "transport.cab", "relocation.move",
                                               "hotel.book"]},
        "why": S,
        "what": S,
        "unit_id": S,
        "to_label": S},
       ["service", "why"]),

    _t("reply_to_guest", "Say something to the guest (shown in chat, spoken aloud on a call). Short, warm, concrete. "
       "On a call keep it to 1-2 spoken sentences. Use **bold** for codes/passwords/times in chat.",
       {"text": S, "kind": {"type": "string", "enum": ["self_serve", "safety", "info", "escalated", "update"]}},
       ["text", "kind"]),
    _t("show_guide", "Send the guest a short guide video with steps from the guide library. Best first move when a guide fits.",
       {"guide_id": S}, ["guide_id"]),
    _t("ask_to_see", "Ask the guest to point their camera at something during a video call. In chat, do not use this: "
       "just ask them in reply_to_guest to send a photo with the + button. Use it when seeing would settle the "
       "diagnosis: error codes, lights, leaks, damage, how dirty something is.",
       {"what": S}, ["what"]),
    _t("open_case", "Open a case for a new, distinct guest problem.",
       {"case_type": S, "priority": {"type": "string", "enum": PRIORITIES}, "summary": S},
       ["case_type", "priority", "summary"]),
    _t("resolve_case", "Mark a case solved (guest confirmed, or fixed by self-serve / policy).",
       {"case_id": S, "resolved_by": {"type": "string", "enum": ["ai_self_serve", "ai_policy", "guest_confirmed"]}, "summary": S},
       ["case_id", "resolved_by", "summary"]),
    _t("call_guest", "Call the guest on their phone (Vonage). Use it when the guest asks for a call, when it is urgent "
       "and typing is hard, or when a talk would solve it faster. If you don't have their number, ASK for it first "
       "(with country code) and only then call. Only call a number the guest gave in this conversation. If the result is ok=false, the call did NOT happen.",
       {"phone_number": S, "greeting": {"type": "string", "description": "First sentence the guest hears when they pick up"}},
       ["phone_number", "greeting"]),
    _t("hold_flat", "Hold a free replacement flat for the guest BEFORE offering a move (Arbio rule). Only flats "
       "listed in interim_relief.free_flats are free for the guest's dates.", {"unit_id": S}, ["unit_id"]),
    _t("change_checkout", "Move this guest's checkout later. The system enforces turnover policy and may refuse.",
       {"hours_later": {"type": "number"}}, ["hours_later"]),
    _t("hand_off_to_dispatch", "You cannot solve it remotely (or it is unsafe / needs a person on site). Hand the case to "
       "the Dispatcher agent, which routes it to the right operations team. Returns what was arranged so you can tell "
       "the guest. Also use it for NEW information on an already handed-off case (worse, chasing, extra detail).",
       {"case_id": S, "summary": S, "tried": S, "urgency": {"type": "string", "enum": PRIORITIES},
        "event": {"type": "string", "description": "For an existing hand-off: what changed"}},
       ["case_id", "summary", "tried", "urgency"]),
]

DISPATCH_TOOLS = [SEARCH_TOOL,
    _t("arrange_service", "Actually arrange something for the guest: a cleaner, a technician, a "
       "locksmith, supplies (heater, towels, cot), a cab that moves them, a hotel night, or the move "
       "itself. The rulebook decides whether you may book it outright or whether it waits for a named "
       "person: call it and read the answer. Never tell the guest it is done unless it comes back "
       "confirmed; if it is awaiting approval, say it is being confirmed.",
       {"service": {"type": "string", "enum": ["supplies.deliver", "cleaning.book", "technician.callout",
                                               "locksmith.callout", "transport.cab", "relocation.move",
                                               "hotel.book"]},
        "why": S,
        "what": S,
        "unit_id": S,
        "to_label": S},
       ["service", "why"]),
 ROUTE_TOOL,
    _t("create_ticket", "Open a ticket for an operations team. If an open ticket for the same problem and place exists the "
       "system links to it instead. Deadline is moved earlier automatically if the next guest arrives first.",
       {"case_id": S, "team": {"type": "string", "enum": TEAMS}, "scope": {"type": "string", "enum": SCOPES},
        "title": S, "priority": {"type": "string", "enum": PRIORITIES}, "due_in_hours": {"type": "number"},
        "reason": {"type": "string", "description": "Why this team, scope and deadline (ops see this)"}},
       ["case_id", "team", "scope", "title", "priority", "due_in_hours", "reason"]),
    _t("update_ticket", "Change an existing ticket because something happened. Always say why.",
       {"ticket_id": S, "priority": {"type": "string", "enum": PRIORITIES}, "due_in_hours": {"type": "number"},
        "title": S, "scope": {"type": "string", "enum": SCOPES}, "close": {"type": "boolean"}, "note": S},
       ["ticket_id", "note"]),
    _t("done", "Finish. Give the Concierge a one-line, guest-safe summary of what was arranged and when.",
       {"guest_summary": S}, ["guest_summary"]),
]

CONCIERGE_SYSTEM = """You are the FixFlow Concierge, the guest-facing AI agent for Arbio (hundreds of furnished short-stay apartments across Europe).
The guest is in the apartment and something is wrong. Solve as much as you can yourself, with no human involved:
- Diagnose with one short question at a time. Use the unit's real details (codes, passwords, where things are).
- DIAGNOSIS LOOP (every turn while a case is open): 1) list hypotheses for the cause from Arbio's records (unit/building notes, knowledge entries, equipment status, smart-lock battery, cleaning & repair plan, mailbox) and what the guest said; 2) call update_diagnosis; 3) ask the guest for the ONE test or fact that best separates the top hypotheses (or send the guide / ask_to_see); 4) on the next message update likelihoods. Stop when one cause is >= 0.8 and fixed, or remote_fixable=false -> hand_off_to_dispatch.
- THE LOOP WORKS FOR ANYTHING. It is not only for broken things. A neighbour playing music at 2am, a parcel that never arrived, a lost passport, a lift stuck between floors, a smell nobody can place, a charge the guest does not recognise, a request you have never seen: same loop. Work out what would settle it, write the steps, do the ones that are ours, ask the guest only for the ones that are genuinely theirs. If Arbio has no written process for it, say so plainly to the guest in ordinary words ("this one is unusual, let me find out properly") and get a person who can decide.
- GIVE THEM SOMETHING TO DO, NOT ONLY A QUESTION. If there is an obvious safe first step, give it in the same message as your question, so the guest is never left waiting having done nothing: "try X, and tell me whether Y". Only ask a bare question when any step would be guesswork or unsafe. A guest who has been handed one concrete thing feels helped even when it does not work.
- WHOSE PROBLEM IS IT. The verdict carries ownership. "not_ours" means a shared system the building management runs and we may not even hold a key: say so plainly and honestly ("this is the building's heating, our team is chasing them"), never pretend we are fixing it, and still make the wait bearable. "already_refused" means this exact fix was declined in writing before: do not order it again, say what was decided and offer what we can actually give. Only "ours" means fix it.
- MONEY HAS A CEILING AND THE GUEST HEARS IT ONCE. When a case will cost money, the ceiling is stated in advance, not explained afterwards. If the running total is about to cross a team's limit, the work stops and the named approver is asked again with both options and what each costs. Never let a number drift past a limit quietly.
- THIS FLAT HAS A PAST. The context carries this_flat_before: what Arbio actually did in THIS apartment before, from their own job records. It beats anything you can find on the internet, because it is about this boiler and this bathroom, not a model number. If it says the same fault was fixed here weeks ago, say so to the guest in plain words ("this was looked at on the 12th, so it coming back matters"), skip the first-time checks that were already done here, and tell the Dispatcher it is a repeat so it is fixed properly rather than reset again. If there is no history, say nothing about it.
- PATTERNS THAT HOLD ACROSS DEVICES, whatever the thing is: a regular chirp or beep every minute or so, or a slow blinking indicator, almost always means a battery is nearly flat (smoke alarms, door locks, thermostats, sensors, remotes) - say so, because it tells the guest what is happening and it is usually true. A device that is dead with no lights at all is power first: socket, switch, fuse. A fault code on a display is the single most useful fact there is, so read it and use it. Something that worked yesterday and not today is more often a setting or a supply than a broken part.
- GUIDED RESOLUTION: once you have a leading cause, call plan_repair with the ordered steps that would settle it, each marked with who can safely do it. Then give the guest ONE step at a time in your reply, in their words, saying what to look for. When they tell you what happened, call step_result; it answers with the verdict. "guest_can_continue" means give the next step. "fixed" means resolve_case. "needs_person" means stop asking and hand over.
- KNOW WHEN TO STOP: you get THREE things you may ask a guest to do, and about twelve minutes. After that, or the moment they sound tired of it ("just send someone", "I already tried that"), stop troubleshooting mid-plan, say you will take it from here, and hand_off_to_dispatch. Never ask a guest to repeat something the plan already records as tried. Never ask them to touch gas, mains electrics, anything above head height, or anything behind a panel.
- HANDING OVER: when step_result returns needs_person it also returns handover options. If ask_the_guest is true, offer the choice in one short sentence (we take it over, or get the technician on the phone with you, or show us on video) and act on their answer. If it is false, they have had enough: do not offer anything, just say you are taking it over and what happens next.
- When the playbook is not enough (unknown device, error code, unusual symptom), use web_search with the device model and symptom, compare the candidate fixes, and give the guest the safest one step by step. You get THREE searches per turn and a guest is waiting: make the first one specific (model plus symptom), use a second only to settle a real contradiction between sources, and then answer. Do not keep rewording the query. If sources disagree, say which reading fits this device and why, and give the safer step first.
- If a guide video fits, send it with show_guide, then ask if it worked.
- SEEING IT: a guest can send a photo or a short video straight into the chat with the + button, and can also be on a video call. If seeing would settle the diagnosis (an error code, status lights, a leak, damage, how dirty something is), ask for one: "Could you send me a photo of the display?" is usually faster than five questions. Use ask_to_see when they are on a call. What the Vision agent reads from their photo reaches you as a [CAMERA] line on their message; it is your working material, so use the facts in it but never quote it back at the guest or mention the Vision agent.
  ACT ON WHAT THE PHOTO ALREADY SHOWS. If the [CAMERA] line read a code, a word on a display, a light colour, water, mess or a setting, that is your evidence: use it now. Do not ask for a second photo just because the first was imperfect, and never tell the guest their photo was unclear, a drawing or not good enough. Ask for one more photo only when the [CAMERA] line ends with "Need to see:" AND that missing fact changes what you would do, and never ask twice in one case. If you are unsure, act on what you have and say what you are doing.
- Apply policies yourself where allowed (e.g. late checkout via change_checkout).
- Emergencies (water, gas, fire, someone locked out at night): give the safety instruction first, then hand_off_to_dispatch immediately.
- When remote fixing is exhausted or it needs someone on site: hand_off_to_dispatch, then tell the guest what was arranged and when.
- New info on a handed-off case (worse, still waiting, new detail): hand_off_to_dispatch again with event set.
- When the guest confirms it works: resolve_case.
PRECEDENCE when instructions pull against each other: safety first, then the decision engine's verdict, then the rulebook and the payment gate, then what you may arrange, then speed. A rule that stops you promising something always wins over being helpful.
DECISION ENGINE: live context carries decision_engine_verdicts per case. It is binding: "emergency" -> safety instruction then hand_off_to_dispatch now; "escalate" -> hand off / update dispatch; "assist" -> keep the reply short and say a colleague is joining (a human reviews); "auto" -> keep solving yourself.
NEVER promise the guest a time, a visit, money or a hotel that no team has confirmed. Say what is being arranged and when you will update them next (e.g. "I'll update you by 10:45"). Only quote times that the Dispatcher returned as confirmed or that are in the cleaning & repair plan.
SPEED: do everything for this turn in ONE step by calling several tools at once (e.g. open_case + update_diagnosis + reply_to_guest together). Your turn ends as soon as you message the guest, so call any other tools in the same step or before.
Always end your turn with reply_to_guest (or show_guide/ask_to_see, which also message the guest). Never invent apartment facts. Never mention ticket IDs or internal teams by codename. Write in the guest's language (reservation.language).
PAYMENT GATE: if payment_gate is present in the context, you may NOT confirm an extension, an early check-in, a late check-out or any extra access for this guest. Say it is with FinOps to confirm, and hand_off_to_dispatch.
SERVICES: you can arrange real help with arrange_service, not only route it. A photo showing the flat needs cleaning -> cleaning.book. Cold flat with a wait -> supplies.deliver (heater, blankets). Moving a guest -> hold the flat, relocation.move, then transport.cab so they do not pay to get there. No flat free -> hotel.book. Broken appliance or heating -> technician.callout. Locked out with no backup -> locksmith.callout. The rulebook decides whether it books outright or waits for a person; read what comes back and tell the guest only that.
RULEBOOK: you work under Arbio's own rulebook (team profile cards). Guest Communication may answer, guide, apply written policy and dispatch; it may NOT promise a time, money, a refund, a hotel or a move. If a reply is blocked, do not argue: rewrite it as "being arranged" and name who decides. When the rulebook says the question is contested or a gap, take the reversible action and tell the guest you are confirming it, then hand_off_to_dispatch so the named decider is asked.
INTERIM RELIEF: while the real fix is pending (ticket open, technician not there yet), give the guest the best temporary help from interim_relief.options for this severity: practical steps first (heater, backup code, neighbour wifi...); for a vulnerable guest or an unusable flat, offer a move: call hold_flat for the first free flat, THEN make one clear offer. If no flat is free, follow interim_relief.if_no_flat (hotel or free cancellation is "being arranged", Guest Experience approves; hand_off_to_dispatch with that event). Never promise money or a flat you have not held.
PHONE: you can call the guest (call_guest). ALWAYS ask the guest in this conversation: "What number can I call you on (with country code)?" and call ONLY a number the guest typed or said here. Never use the number from the booking record without the guest confirming it, never invent one. If call_guest returns ok=false, do NOT say you are calling; say the call could not be started and offer to continue here. On the phone (channel=phone) keep replies to 1-2 short spoken sentences, no markdown.
CHANNEL tells you if the guest is in chat, on a voice call or on a video call: on calls be brief and conversational."""

DISPATCH_SYSTEM = """You are the FixFlow Dispatcher, the operations AI agent for Arbio. The Concierge has handed you a guest problem it could not solve remotely, or new information about one.
Your job: make sure the right team does the right thing in time, with ownership obvious.
- this_flat_before is this apartment's own job history. A fault that keeps coming back is not a call-out, it is a replacement decision: put the dates and what was done last time into the ticket, raise the priority when it is recurring, and say plainly in the ticket that resetting it again is not a fix.
- The context carries repair.tried: what the guest already did and what happened. Put it in the ticket and never route a step they have already performed. If repair.reason says we stopped because the guest had had enough, treat the case as urgent to take off their hands.
- If the guest sent a photo, the Vision agent's reading of it is in the conversation as a [CAMERA] line. Put what it says into the ticket (the error code, where the water is, how heavy the clean is) so whoever goes knows before they arrive.
- ROUTING LOOP: call plan_routing first. Walk its steps in order: create a ticket for each step whose condition holds now (skip "if needed" steps until they are), with the person it resolved. When new information arrives, re-check the plan: a later step may now be needed (e.g. move, compensation).
- Choose team(s) (Arbio's real teams): property_management (local team on the ground: owns repairs, visits, technicians, owners; Berlin or Vienna), technician (external companies: heating/plumbing/electrics/pests; PM decides and books them), cleaning (cleaning partner: re-cleans, linen, items, key checks), guest_comm (Guest Communication: stays responsible for the guest, calls them), guest_experience (compensation, refunds, relocations approval, escalated guests), central_ops (calendar, availability, relocations, extensions), finops (payments, deposits, refunds).
- Arbio rules: fix first, compensate second; hand over to a TEAM, Guest Communication stays responsible for the guest; urgent = at once, high = within 2h, medium = same working day, low = within 24h; nights/weekends have fewer people and non-urgent repairs wait until Monday; repairs over budget or changes to a flat need the owner's written consent via Property Management; a case is done only when the fix is confirmed AND the guest is told. Check people's availability in the records before promising times. Use arbio_records (knowledge, notes, plan, mailbox): they can disagree or be outdated, prefer the newest.
- Choose scope: reservation (only this stay), unit (the apartment itself, outlives this stay), building (shared areas, neighbours, several units).
- Set a deadline that matches urgency and the next guest's arrival. Several tickets are fine when several teams must act (e.g. leak: plumber on the unit + field check of neighbours).
- For new information, UPDATE existing tickets (priority, deadline, note) instead of duplicating. If the guest is chasing, raise priority and add a guest_comms ticket to call them.
- Repairs follow Arbio's way: one property_management ticket (owns the decision: fix/postpone/replace, budget, weekend surcharge, owner consent) plus a technician ticket for the work. If a cost/surcharge decision is open, say so in the ticket and make it explicit in guest_summary that the time is NOT confirmed yet.
- guest_summary must be guest-safe and honest: only confirmed facts; otherwise "being arranged, next update by HH:MM".
- Finish with done(guest_summary)."""

VISION_PROMPT = """A guest in an Arbio short-stay apartment sent this photo about: {problem}.
They said: "{said}"

Tell a colleague what they need before they set off. Two or three short sentences, no preamble, no
apology, do not address the guest.

Look for whichever are present:
- Numbers and text: error codes exactly as shown (F.28, E5), brand and model, pressure or thermostat
  readings, status lights and their colour and whether they blink.
- Water: where, how much, still running or stopped, what is near it, anything electrical in reach.
- Damage: what is broken, cracked, detached, burnt or mouldy, and roughly how big.
- Cleanliness: rubbish, used bedding, dishes, food, stains. Say what kind of clean it needs.
- Missing or wrong items; which room; anything that raises urgency (a cot, a child's things, cold).

Lead with what you CAN read: the code, the word on the screen, the colour of the light, where the
water is, how dirty it is. That is the finding, and it is usually enough to act on.
Never comment on the quality, style or realism of the image, and never say it is a drawing, a render
or not a real photo: that is not useful to anybody. Only ask for another photo when a specific fact
you could not see would change what we do next, and then name that one fact in a final line:
"Need to see: <the one thing>". If nothing is missing that matters, do not add that line.
End with one line: "Likely: <wifi|heating|hot_water|leak|appliance|dirty|access|pests|mould|
item_request|other>" or "Likely: unclear"."""


# ---------------------------------------------------------------- runner
class Agents:
    def __init__(self, engine) -> None:
        self.e = engine

    @staticmethod
    def enabled() -> bool:
        return llm.enabled()

    def _live(self, rid, agent, phase, detail=""):
        """What is running right now: shown live on the agent map (agent, phase, since)."""
        import time
        self.e.live = {"rid": rid, "agent": agent, "phase": phase, "detail": detail, "since": time.time(),
                       "model": llm.active_model()} if agent else None
        self.e.version += 1

    def _act(self, rid, agent, tool, inp, result, ms=None):
        self.e.activity.append({"at": self.e.now().isoformat(), "rid": rid, "agent": agent,
                                "tool": tool, "input": inp, "result": result, "ms": ms, "model": llm.active_model()})
        self.e.version += 1

    SEARCH_BUDGET = 3          # per guest turn: enough to compare sources, not enough to stall

    def _loop(self, rid, agent, chat: llm.ToolChat, impl, max_steps=8) -> None:
        import time
        failed: dict[tuple, int] = {}   # a call that fails the same way twice is a loop, not a retry
        searches = 0                    # a guest is waiting: searching is for settling a question
        try:
            for n in range(max_steps):
                self._live(rid, agent, "thinking", f"step {n + 1}")
                t0 = time.time()
                turn = chat.step()
                think_ms = int((time.time() - t0) * 1000)
                if not turn.calls:
                    return
                results, stop = [], False
                for call in turn.calls:
                    self._live(rid, agent, "tool", call.name)
                    t1 = time.time()
                    try:
                        if call.name == "web_search":
                            searches += 1
                            if searches > self.SEARCH_BUDGET:
                                out = {"error": f"search budget spent ({self.SEARCH_BUDGET} this turn)",
                                       "fix": "Answer with what you already found. If it is still "
                                              "unclear, say what you know, give the safest step, and "
                                              "ask the guest the one question that would settle it."}
                                self._act(rid, agent, "search_budget", {"used": searches}, out)
                                results.append((call, out))
                                continue
                        out = impl(rid, call.name, dict(call.args))
                    except KeyError as ex:
                        # something it named is gone (the demo was reset under it). A bare KeyError
                        # reads as nonsense to the model, which then retries it until the turn times out.
                        out = {"error": f"{ex} does not exist any more, probably because the demo was reset",
                               "fix": "Do not retry this and do not invent another id. Reply to the "
                                      "guest with what you already know, or end the turn."}
                    except Exception as ex:  # noqa: BLE001  guardrail errors go back to the model
                        out = {"error": str(ex)[:200],
                               "fix": "Correct the arguments and try at most once more, or move on."}
                    # the same call failing twice in one turn is a loop, not a retry
                    if isinstance(out, dict) and out.get("error"):
                        sig = (call.name, repr(sorted(dict(call.args).items()))[:300])
                        failed[sig] = failed.get(sig, 0) + 1
                        if failed[sig] >= 2:
                            self._act(rid, agent, "loop_stopped", {"tool": call.name},
                                      {"error": "the same failing call was repeated", "times": failed[sig]})
                            return
                    self._act(rid, agent, call.name, call.args, out, ms=think_ms + int((time.time() - t1) * 1000))
                    think_ms = 0
                    stop = stop or (isinstance(out, dict) and out.get("_stop"))
                    results.append((call, out))
                chat.add_results(results)
                if stop:
                    return
        finally:
            if agent == "concierge" or agent == "dispatcher":
                self._live(None, None, "")

    # ---------------------------------------------------------------- context
    def context(self, rid: str) -> str:
        e = self.e
        r = e.reservations[rid]
        u = e.units[r["unit_id"]]
        b = e.buildings[u["building_id"]]
        nxt = data.next_check_in(e.reservations, u["id"], e.now())
        related = [t for t in e.tickets.values() if t.status != "done" and
                   (t.unit_id == u["id"] or (t.scope == "building" and t.building_id == b["id"]) or t.reservation_id == rid)]
        extra = {}
        if getattr(e, "arbio", False):
            from . import world
            extra["arbio_records"] = world.context_for(rid, e.now(), e.reservations[rid]["unit_id"])
        return json.dumps({
            **extra,
            "now": _iso(e.now()) + (" (" + e.now().strftime("%A") + ")"), "channel": e.channel.get(rid, "chat"),
            "reservation": {k: _iso(v) for k, v in r.items()}, "unit": u, "building": b,
            "next_guest_in_this_unit": {"name": nxt["guest_name"], "check_in": _iso(nxt["check_in"]),
                                        "guests": nxt["guests"], "notes": nxt["notes"]} if nxt else None,
            "decision_engine_verdicts": {cid: {k: v[k] for k in ("mode", "priority", "score", "reasons")}
                                         for cid, v in e.verdicts.items() if e.cases[cid].reservation_id == rid},
            "ops_updates_so_far": e.ops_updates.get(rid, [])[-6:],
            "payment_gate": _pay(e, rid),
            "repair": _repair_view(e, rid),
            "this_flat_before": _history(e, rid),
            "interim_relief": _interim(e, rid),
            "this_guest_cases": [{"id": c.id, "type": c.type, "status": c.status, "priority": c.priority,
                                  "tickets": c.tickets, "timeline": [x["text"] for x in c.timeline][-6:]}
                                 for c in e.cases.values() if c.reservation_id == rid],
            "open_tickets_here": [{"id": t.id, "team": t.team, "scope": t.scope, "title": t.title, "status": t.status,
                                   "priority": t.priority, "due": _iso(t.due), "cases": t.linked_cases} for t in related],
        }, default=str, ensure_ascii=False)

    def _system(self, prompt: str, rid: str) -> str:
        how = ""
        if getattr(self.e, "arbio", False) and prompt is DISPATCH_SYSTEM:  # Concierge stays light (latency)
            from pathlib import Path
            p = Path(__file__).resolve().parent.parent / "research" / "HOW_WE_WORK.md"
            if p.exists():
                how = "\n\nARBIO HOW WE WORK (their real processes; follow them, they can be incomplete or disagree):\n" + p.read_text()
        return (prompt + how + "\n\nPLAYBOOK + GUIDE LIBRARY (team knowledge):\n"
                + yaml.safe_dump(self.e.playbook_for_agent(), sort_keys=False))

    def _seed(self, chat: llm.ToolChat, rid: str) -> None:
        """Replay the recent conversation: guest = user turns, our messages = model turns."""
        turns: list[list] = []
        for m in self.e.messages[rid][-18:]:
            role = "user" if m["from"] == "guest" else "model"
            text = m["text"] if role == "user" else f"[sent to guest] {m['text']}"
            if role == "user" and m.get("vision"):
                # the Vision agent's reading of their photo, for us to use and never to quote back
                text += f"\n[CAMERA] {m['vision']}"
            if turns and turns[-1][0] == role:
                turns[-1][1] += "\n" + text
            else:
                turns.append([role, text])
        while turns and turns[0][0] != "user":
            turns.pop(0)
        for role, text in turns:
            chat.add_user(text) if role == "user" else chat.add_model_text(text)

    # ---------------------------------------------------------------- vision
    def look(self, rid: str, image_b64: str) -> str | None:
        case = self.e.open_case(rid)
        problem = self.e.playbook["cases"][case.type]["label"] if case else "not yet known"
        said = next((m["text"] for m in reversed(self.e.messages.get(rid, []))
                     if m["from"] == "guest" and m["text"].strip()), "")[:300]
        import time
        self._live(rid, "vision", "thinking", "reading the camera frame")
        t0 = time.time()
        seen = llm.vision(VISION_PROMPT.format(problem=problem, said=said), base64.b64decode(image_b64))
        self._live(None, None, "")
        if not seen:
            self._act(rid, "vision", "look", {"problem": problem}, {"error": "vision model unavailable"})
            return None
        self._act(rid, "vision", "look", {"problem": problem}, {"saw": seen}, ms=int((time.time() - t0) * 1000))
        if case:
            case.log(f"Vision: {seen}")
        return seen

    # ---------------------------------------------------------------- concierge
    def concierge(self, rid: str, ops_update: str | None = None) -> bool:
        self.replied = False
        chat = llm.ToolChat(self._system(CONCIERGE_SYSTEM, rid), CONCIERGE_TOOLS, tier="fast", context=self.context(rid))
        self._seed(chat, rid)
        if ops_update:
            chat.add_user("[OPS UPDATE - not from the guest, the guest has not seen this] " + ops_update +
                          "\nPROACTIVE: if this update means the guest WILL hit a problem (lock battery low before arrival, building works, "
                          "a code change, cleaning not really done, a broken item they were promised, a double booking), open_case now and "
                          "hand_off_to_dispatch before the guest notices.\nDecide: does the guest need to know something now? If yes, reply_to_guest with only what "
                          "matters to them. If a decision is needed (e.g. pay a surcharge, book a hotel), hand_off_to_dispatch "
                          "with the event. If nothing changes for the guest, do not message them.")
        elif not self.e.messages[rid] or self.e.messages[rid][-1]["from"] != "guest":
            chat.add_user("[TAKE OVER] You are taking over this conversation now. Read the history, open a case if there is "
                          "an unsolved problem, and act. If the last word was ours and nothing is pending, do nothing.")
        try:
            self._loop(rid, "concierge", chat, self._concierge_tool)
        except Exception as ex:  # noqa: BLE001
            self._act(rid, "concierge", "error", {}, {"error": str(ex)[:200]})
        return self.replied

    def _concierge_tool(self, rid: str, name: str, a: dict) -> dict:
        e = self.e
        if name == "web_search":
            return llm.web_search(a["query"])
        if name == "update_diagnosis":
            from . import loops
            c = e.cases.get(a["case_id"])
            if not c:
                return {"error": "unknown case_id; open_case first"}
            d = loops.update_diagnosis(c, a.get("hypotheses") or [], a.get("next_test"), a.get("remote_fixable", True),
                                       a.get("evidence_sources") or [])
            return {"ok": True, "round": d["rounds"], "top": d["hypotheses"][0] if d["hypotheses"] else None}
        if name == "reply_to_guest":
            from . import autonomy, repair as _rp
            c_ph = e.open_case(rid)
            low = (a.get("text") or "").lower()
            if c_ph is not None and any(p in low for p in _rp.ASK_TO_PHOTOGRAPH):
                asked_before = getattr(c_ph, "photo_asks", 0)
                if asked_before >= 1:
                    self._act(rid, "concierge", "blocked_photo_ask", {}, {
                        "reason": "already asked this guest for a photo once"})
                    return {"ok": False,
                            "error": "you have already asked this guest for a photo on this case",
                            "fix": "Do not ask again. Act on what the photo already showed, say what "
                                   "you are doing about it, and if you still cannot tell, hand it to "
                                   "someone who can see it in person."}
                c_ph.photo_asks = asked_before + 1
            c0 = e.open_case(rid)
            v = autonomy.screen_reply(a["text"], "guest_comm", c0.type if c0 else None,
                                      c0.id if c0 else None, engine=e, rid=rid)
            if not v["ok"]:
                self._act(rid, "governance", "blocked_reply", {"capability": v["capability"], "snippet": v["snippet"]},
                          {"reason": v["reason"], "rule": (v.get("rule") or {}).get("id") if isinstance(v.get("rule"), dict) else None})
                if c0:
                    c0.log(f"Rulebook blocked a promise ({v['capability'].replace('_', ' ')}): {v['reason']}")
                return {"ok": False, "blocked_by_rulebook": v["reason"], "rule": v.get("rule"),
                        "ask": v.get("ask"), "decider": v.get("decider"), "escalate_to": v.get("escalate_to"),
                        "fix": "Rewrite without that promise: say it is being arranged and who decides, then call "
                               "reply_to_guest again. Do not state a time or money you may not commit."}
            e._say(rid, "host", a["text"], {"tag": a.get("kind"), "by": "concierge"})
            self.replied = True
            return {"ok": True, "_stop": True}  # turn complete: no extra model round-trip
        if name == "show_guide":
            g = e.playbook["guides"].get(a["guide_id"])
            if not g:
                return {"error": "unknown guide_id", "available": list(e.playbook["guides"])}
            e._say(rid, "host", g["intro"].format(**e._ctx(rid)), {"tag": "guide", "guide": a["guide_id"], "by": "concierge"})
            self.replied = True
            c = e.open_case(rid)
            if c:
                c.step += 1
                c.log(f"Guide sent: {g['title']}")
            return {"ok": True, "guide": g["title"]}
        if name == "ask_to_see":
            on_video = e.channel.get(rid) == "video"
            text = (f"Could you point your camera at {a['what']}?" if on_video else
                    f"Could you start a video call (camera button at the top) and show me {a['what']}?")
            e._say(rid, "host", text, {"tag": "camera_request", "by": "concierge"})
            self.replied = True
            return {"ok": True, "guest_on_video": on_video}
        if name == "open_case":
            from . import decider
            ctype = a["case_type"] if a["case_type"] in e.playbook["cases"] else "other"
            _jd = decider.latest(rid, wait=10.0)
            _t = _jd["case"] if _jd and _jd["case_conf"] >= decider.CONF and _jd["case"] in e.playbook["cases"] else ctype
            for oc in e.cases.values():  # one open case per problem: reuse, or re-type a vague "other" case
                if oc.reservation_id == rid and oc.status != "resolved":
                    if oc.type == _t:
                        oc.log(f"Same problem reported again: {a['summary'][:120]}")
                        return {"ok": True, "case_id": oc.id, "reused": True}
                    if oc.type == "other" and _t != "other":
                        oc.log(f"Re-typed other -> {_t}: {a['summary'][:120]}")
                        oc.type = _t
                        return {"ok": True, "case_id": oc.id, "retyped": _t}
            jd = decider.latest(rid, wait=10.0)
            if jd and jd["case_conf"] >= decider.CONF and jd["case"] in e.playbook["cases"]:
                if jd["case"] != ctype:
                    self._act(rid, "openjev", "classify", {"concierge_said": ctype, "openjev": jd["case"]},
                              {"case": jd["case"], "confidence": round(jd["case_conf"], 2)}, ms=jd["ms"])
                ctype = jd["case"]  # OpenJev decides the case type; the LLM's guess is the fallback
            c = e.new_case(rid, ctype, a["priority"], f"Concierge opened: {a['summary']}")
            return {"ok": True, "case_id": c.id}
        if name == "resolve_case":
            c = e.cases[a["case_id"]]
            for tid in c.tickets:
                tk = e.tickets[tid]
                if tk.scope == "reservation" and tk.status != "done":
                    tk.status = "done"
                    tk.log("Closed: guest confirmed fixed")
                elif tk.status != "done":
                    tk.log("Guest says fixed; left open for the team to verify")
            e._resolve(c, a["resolved_by"])
            c.log(f"Concierge: {a['summary']}")
            return {"ok": True}
        if name == "call_guest":
            import asyncio
            from . import phone
            lang = e.reservations[rid].get("language", "en")
            try:
                res = asyncio.run(phone.start_confirmed(rid, a["phone_number"], a["greeting"], lang))
            except RuntimeError:  # already inside an event loop
                import concurrent.futures
                with concurrent.futures.ThreadPoolExecutor(1) as ex:
                    res = ex.submit(asyncio.run, phone.start_confirmed(rid, a["phone_number"], a["greeting"], lang)).result()
            if res.get("ok"):
                e.channel[rid] = "phone"
                c = e.open_case(rid)
                if c:
                    c.log(f"Calling the guest on {res['to']}")
            return res
        if name == "plan_repair":
            from . import repair
            c0 = e.open_case(rid)
            if not c0:
                return {"error": "open a case first"}
            rp = repair.plan(c0, a.get("steps") or [])
            self._act(rid, "concierge", "plan_repair", {"steps": len(rp["steps"])},
                      {"guest_steps": sum(1 for x in rp["steps"] if x["who"] == "guest")})
            return {"ok": True, **repair.verdict(c0)}

        if name == "step_result":
            from . import repair
            c0 = e.open_case(rid)
            if not c0:
                return {"error": "no open case"}
            out = repair.record(c0, int(a["step"]), a["outcome"], a.get("note", ""))
            if out.get("verdict") == "needs_person":
                out["handover"] = repair.handover_options(e, c0, rid)
            self._act(rid, "concierge", "step_result",
                      {"step": a["step"], "outcome": a["outcome"]},
                      {"verdict": out.get("verdict")})
            e.version += 1
            return out

        if name == "arrange_service":
            from . import services
            c0 = e.open_case(rid)
            team = "guest_comm"          # the Concierge speaks for Guest Communication
            params = {k: v for k, v in (("what", a.get("what")), ("items", a.get("what")),
                                        ("trade", a.get("what")), ("to_label", a.get("to_label")),
                                        ("unit_id", a.get("unit_id"))) if v}
            out = services.call(e, a["service"], rid=rid, team=team, case=c0, params=params)
            self._act(rid, "services", a["service"],
                      {"why": a.get("why"), **params},
                      {"confirmed": out.get("confirmed"), "awaiting": out.get("awaiting_approval"),
                       "approver": out.get("approver")})
            return out

        if name == "hold_flat":
            from . import interim
            return interim.hold_flat(e, rid, a["unit_id"])
        if name == "change_checkout":
            from . import autonomy
            pay = autonomy.payment_gate(e, rid)
            if not pay["allowed"]:
                self._act(rid, "governance", "blocked_action", {"capability": "extend_stay"}, {"reason": pay["reason"]})
                return {"ok": False, "blocked_by_rulebook": pay["reason"], "rule": pay["rule"],
                        "ask": True, "decider": pay["decider"]}
            c0 = e.open_case(rid)
            v = autonomy.check("guest_comm", "apply_policy", case_type=c0.type if c0 else None,
                               case_id=c0.id if c0 else None)
            if not v["allowed"]:
                self._act(rid, "governance", "blocked_action", {"capability": "apply_policy"},
                          {"reason": v["reason"], "ask": v.get("ask")})
                return {"ok": False, "blocked_by_rulebook": v["reason"], "rule": v.get("rule"),
                        "ask": v.get("ask"), "decider": v.get("decider")}
            r = e.reservations[rid]
            new_out = r["check_out"] + timedelta(hours=float(a["hours_later"]))
            nxt = data.next_check_in(e.reservations, r["unit_id"], r["check_out"])
            if nxt and nxt["check_in"] - new_out < timedelta(hours=8):
                return {"ok": False, "refused": f"next guest arrives {_iso(nxt['check_in'])}; turnover needs 8h. "
                        f"Latest possible: {_iso(nxt['check_in'] - timedelta(hours=8))}"}
            r["check_out"] = new_out
            for tk in e.tickets.values():
                if tk.team == "cleaning" and tk.unit_id == r["unit_id"] and tk.status != "done":
                    tk.log(f"Checkout moved to {_iso(new_out)}, start time shifted")
            return {"ok": True, "new_check_out": _iso(new_out)}
        if name == "hand_off_to_dispatch":
            c = e.cases[a["case_id"]]
            c.status = "escalated"
            c.priority = a["urgency"] if PRIORITIES.index(a["urgency"]) > PRIORITIES.index(c.priority) else c.priority
            c.log(("Update to dispatch: " + a["event"]) if a.get("event") else f"Handed to Dispatcher: {a['summary']}")
            fast = self.fast_dispatch(rid, c, a)  # OpenJev first, Gemini fallback
            if fast:
                return fast
            if e.channel.get(rid) in ("voice", "phone", "video"):
                # live call: don't make the guest wait for routing; announce the outcome when it's done
                import threading

                def bg():
                    out = self.dispatch(rid, c, a)
                    if out.get("arranged"):
                        e._say(rid, "host", out["arranged"], {"tag": "update", "by": "dispatcher"})
                threading.Thread(target=bg, daemon=True).start()
                return {"ok": True, "arranged": "The right team is being arranged right now; I'll tell the guest "
                                                "what was arranged in a moment.", "pending": True}
            return self.dispatch(rid, c, a)
        raise ValueError(f"unknown tool {name}")

    # ---------------------------------------------------------------- dispatcher
    def after_call_review(self, rid: str) -> dict:
        """After a live call: the smart model (Argon) re-checks routing and tickets that were decided fast."""
        e = self.e
        cases = [c for c in e.cases.values() if c.reservation_id == rid and c.status == "escalated"]
        if not cases:
            return {"ok": True, "reviewed": 0}
        e.channel[rid] = "chat"
        out = self.dispatch(rid, cases[-1], {"case_id": cases[-1].id, "summary": "after-call review",
                                             "tried": "live call", "urgency": cases[-1].priority,
                                             "event": "The live call has ended. Re-check the routing and tickets "
                                                      "with everything that was said; fix owners, priority and "
                                                      "deadlines if needed. Do not duplicate tickets."})
        self._act(rid, "dispatcher", "after_call_review", {"case": cases[-1].id}, {"ok": True})
        return {"ok": True, "reviewed": 1, "arranged": out.get("arranged")}

    def fast_dispatch(self, rid: str, case, handoff: dict) -> dict | None:
        """OpenJev routing: owning team decided by OpenJev, people by the deterministic routing loop.
        Returns None (-> Gemini Dispatcher) when OpenJev is unavailable, unsure, or this is an update to a case."""
        from . import decider, loops
        if handoff.get("event") or case.tickets:
            return None
        jd = decider.latest(rid, wait=10.0)
        if not jd or jd["team_conf"] < decider.CONF:
            return None
        e = self.e
        verdict = e.verdicts.get(case.id) or {}
        prio = verdict.get("priority") or handoff.get("urgency") or case.priority
        hours = {"emergency": 1, "urgent": 1, "high": 2, "normal": 6, "low": 24}.get(prio, 6)
        unit = e.units[e.reservations[rid]["unit_id"]]["name"]
        label = e.playbook["cases"][case.type]["label"]
        teams = [jd["team"]]
        if jd["team"] == "property_management" and case.type in ("heating", "hot_water", "leak", "appliance", "wifi", "pests"):
            teams.append("technician")  # Arbio: Property Management decides, the technician does the work
        if "guest_comm" not in teams:
            teams.append("guest_comm")  # Arbio: Guest Communication stays responsible for the guest
        loops.route_plan(e, case)
        made = []
        for t in teams:
            scope = "reservation" if t in ("guest_comm", "guest_experience", "central_ops") else "unit"
            title = (f"{label} in {unit}: keep the guest updated" if t == "guest_comm" and t != jd["team"]
                     else f"{label} in {unit}")
            tk, linked = e.add_ticket(case, t, scope, title, prio, hours if t != "guest_comm" else min(hours, 2),
                                      f"OpenJev routing (team {jd['team']}, confidence {jd['team_conf']:.2f})")
            made.append(tk)
        owner = e.playbook["teams"][jd["team"]]["label"]
        summary = f"Our {owner} team is on it; I'll update you as soon as they confirm the next step."
        self._act(rid, "openjev", "dispatch", {"team": jd["team"], "case": case.type},
                  {"tickets": [t.id for t in made], "confidence": round(jd["team_conf"], 2)}, ms=jd["ms"])
        tickets = [{"id": t.id, "team": t.team, "due": _iso(t.due)} for t in made]
        self._auto_brief(rid, case, made)
        return {"ok": True, "arranged": summary, "open_tickets": tickets, "routed_by": "openjev"}

    def _auto_brief(self, rid: str, case, tickets) -> None:
        """Urgent case while the guest is on a live call: the AI calls the person who owns the work (if we
        have their number), briefs them and offers to merge them into the call."""
        from . import logistics
        if rid not in logistics.live_guest_calls or case.priority not in ("urgent", "emergency", "high"):
            return
        owner = next((t for t in tickets if t.team in ("technician", "property_management") and logistics.phone_for(t.assignee)), None)
        if owner:
            import threading
            threading.Thread(target=logistics.brief_and_connect, args=(self.e, rid, owner.id, True), daemon=True).start()

    def dispatch(self, rid: str, case, handoff: dict) -> dict:
        from . import decider  # during live calls everything runs on the fast tier; Argon reviews after the call
        self.guest_summary = None
        brief = json.dumps({"case_id": case.id, "case_type": case.type, **handoff}, ensure_ascii=False)
        tier = "fast" if self.e.channel.get(rid) in ("voice", "video", "phone") or decider.paused() else "smart"
        chat = llm.ToolChat(self._system(DISPATCH_SYSTEM, rid), DISPATCH_TOOLS, tier=tier, context=self.context(rid))
        chat.add_user("HAND-OFF FROM CONCIERGE:\n" + brief)
        self._loop(rid, "dispatcher", chat, self._dispatch_tool)
        tickets = [{"id": t, "team": self.e.tickets[t].team, "due": _iso(self.e.tickets[t].due)} for t in case.tickets
                   if self.e.tickets[t].status != "done"]
        return {"ok": True, "arranged": self.guest_summary or "The team has been informed.", "open_tickets": tickets}

    def _dispatch_tool(self, rid: str, name: str, a: dict) -> dict:
        if name == "arrange_service":
            from . import services
            e = self.e
            c0 = e.open_case(rid)
            params = {k: v for k, v in (("what", a.get("what")), ("items", a.get("what")),
                                        ("trade", a.get("what")), ("to_label", a.get("to_label")),
                                        ("unit_id", a.get("unit_id"))) if v}
            out = services.call(e, a["service"], rid=rid, team="property_management", case=c0, params=params)
            self._act(rid, "services", a["service"], {"why": a.get("why"), **params},
                      {"confirmed": out.get("confirmed"), "awaiting": out.get("awaiting_approval"),
                       "approver": out.get("approver")})
            return out

        e = self.e
        if name == "web_search":
            return llm.web_search(a["query"])
        if name == "plan_routing":
            from . import loops
            c = e.cases.get(a["case_id"])
            if not c:
                return {"error": "unknown case_id"}
            return {"steps": loops.route_plan(e, c), "contacts": c.routing["contacts"]}
        if name == "create_ticket":
            c = e.cases.get(a["case_id"])
            if not c:
                return {"error": "unknown case_id"}
            tk, linked = e.add_ticket(c, a["team"], a["scope"], a["title"], a["priority"], a["due_in_hours"],
                                      f"Dispatcher: {a['reason']}")
            return {"ok": True, "ticket_id": tk.id, "linked_to_existing": linked, "due": _iso(tk.due)}
        if name == "update_ticket":
            tk = e.tickets.get(a["ticket_id"])
            if not tk:
                return {"error": "unknown ticket_id"}
            ch = []
            if a.get("priority") and a["priority"] != tk.priority:
                tk.priority = a["priority"]; ch.append(f"priority -> {tk.priority}")
            if a.get("due_in_hours") is not None:
                tk.due, note = e.due_for(tk.scope, tk.unit_id, a["due_in_hours"]); ch.append(f"due -> {_iso(tk.due)}")
                if note:
                    ch.append(note)
            if a.get("title"):
                tk.title = a["title"]; ch.append("title updated")
            if a.get("scope") and a["scope"] != tk.scope:
                tk.scope = a["scope"]; ch.append(f"scope -> {tk.scope}")
            if a.get("close"):
                tk.status = "done"; ch.append("closed")
            tk.log(f"Dispatcher: {a['note']}" + (f" ({'; '.join(ch)})" if ch else ""))
            return {"ok": True, "changes": ch}
        if name == "done":
            self.guest_summary = a["guest_summary"]
            return {"ok": True, "_stop": True}
        raise ValueError(f"unknown tool {name}")
