"""The guided resolution loop: steps towards solving ANY guest problem, one at a time, until we know who owns it.

Nothing here is specific to a boiler or a router. A step is just "something somebody does that moves
this forward", and the loop is the same whether the problem is a dead router, a neighbour playing
music at 2am, a parcel that never arrived, a lost passport, a lift stuck between floors, or a smell
nobody can place. Arbio's own documents say plainly that some situations have no written process at
all; this is how the system behaves when the playbook runs out.

Diagnosis narrows the cause. This decides what to DO about it, out loud, with the guest:

    plan    - an ordered list of checks and fixes, each marked who can safely do it
    ask     - give the guest ONE step, in their words, and say what to look for
    record  - what happened: it worked, it did not, or they cannot do it
    decide  - when the guest-doable steps run out, the case belongs to a person, and the ticket
              carries everything already tried so nobody repeats it

Two rules the agents must not talk their way around:
  - Nothing that is not safe for a guest. Gas, mains electrics, anything above head height, anything
    behind a panel that needs a tool: those are marked for a technician from the start.
  - A step is never given twice. The plan remembers, so the guest is never asked to restart the
    router they restarted ten minutes ago.
"""
from __future__ import annotations

from datetime import datetime, timedelta

from .obs import log

# How much we may ask of a guest before it stops being help and starts being homework.
MAX_GUEST_STEPS = 3          # things we ask them to physically do
PATIENCE_MINUTES = 12        # from the first step, however many are left
GIVE_UP = (                  # their own words that end it immediately
    "just send someone", "send someone", "i don't want to", "i dont want to", "not my job",
    "stop asking", "this is ridiculous", "i already tried", "i'm done", "im done", "forget it",
    "can someone come", "i am not doing", "i'm not doing", "im not doing", "fed up",
)

# What a guest may be asked to do themselves. Anything else belongs to somebody trained.
# Who can carry out a step. Anything a guest should not do alone belongs to one of the others.
WHO = (
    "guest",                 # simple, safe, nothing specialist
    "technician",            # trades: heating, plumbing, electrics, appliances, pests
    "cleaner",               # the cleaning partner
    "property_management",   # the local team on the ground, owners, access, the flat itself
    "guest_comm",            # us: a call, a booking change, chasing somebody
    "central_ops",           # calendar, availability, moves, extensions
    "guest_experience",      # money, goodwill, relocation decisions
    "building_management",   # the building: lifts, heating plant, shared areas, neighbours
    "third_party",           # a courier, a platform, an embassy, a shop, a landlord
    "emergency_services",    # police, ambulance, fire, gas emergency
)
OUTCOMES = ("worked", "no_change", "cannot", "unsafe", "skipped")

# Things we never ask a guest to do, whatever the agent labelled the step. Physical danger is only
# half of it: the rest is confrontation, liability and other people's jobs.
# Asking a guest to photograph the same thing again is the fastest way to lose them.
ASK_TO_PHOTOGRAPH = ("point your camera", "send a photo", "send me a photo", "photograph",
                     "take a picture", "share a photo", "closer photo", "wider photo")

NOT_FOR_A_GUEST = (
    # electricity, gas, water mains, heights, anything behind a panel
    "gas", "mains", "fuse box", "consumer unit", "wiring", "electrical panel", "circuit breaker",
    "ladder", "roof", "climb", "window outside", "remove the cover", "open the boiler",
    "bleed the system", "shut-off valve", "stopcock", "disassemble", "unscrew the panel",
    "earth", "live wire", "meter cupboard", "basement",
    # confrontation and other people's homes
    "knock on the neighbour", "speak to the neighbour", "confront", "ask the neighbour to",
    "enter the other flat", "other guests", "argue",
    # other people's jobs and things with consequences
    "call the police", "call an ambulance", "contact the owner", "contact building management",
    "negotiate", "sign", "pay for", "dispose of", "handle the mould", "handle the pest",
    "clean up the sewage", "move the furniture",
)
ALWAYS_OURS = ("police", "ambulance", "fire brigade", "gas emergency", "112", "999", "110")


def _safe_for_guest(instruction: str) -> bool:
    low = instruction.lower()
    return not any(p in low for p in NOT_FOR_A_GUEST)


def _reassign(instruction: str) -> str:
    """Who should hold a step a guest must not: an emergency is never a guest's errand."""
    low = instruction.lower()
    if any(p in low for p in ALWAYS_OURS):
        return "emergency_services"
    if any(p in low for p in ("neighbour", "other flat", "other guests", "noise")):
        return "property_management"
    if any(p in low for p in ("owner", "building management", "lift", "shared area", "heating plant")):
        return "building_management"
    if any(p in low for p in ("courier", "parcel", "platform", "embassy", "shop", "bank")):
        return "third_party"
    if any(p in low for p in ("pay", "refund", "compensat", "goodwill")):
        return "guest_experience"
    return "technician"


def plan(case, steps: list[dict]) -> dict:
    """Record an ordered repair plan. Each step says who can do it and what it would tell us."""
    out: list[dict] = []
    for i, s in enumerate(steps[:8], 1):
        instruction = (s.get("instruction") or "").strip()[:300]
        if not instruction:
            continue
        who = s.get("who") if s.get("who") in WHO else "guest"
        if who == "guest" and not _safe_for_guest(instruction):
            who = _reassign(instruction)   # the agent asked a guest to do somebody else's job
        out.append({
            "n": i,
            "instruction": instruction,
            "why": (s.get("why") or "")[:200],       # what it would rule in or out
            "who": who,
            "outcome": None,
            "note": "",
        })
    rp = {"steps": out, "done": 0, "verdict": None, "asked": 0, "started": None, "stopped": None}
    case.repair = rp
    guest_steps = sum(1 for s in out if s["who"] == "guest")
    case.log(f"Plan to resolve: {len(out)} steps, {guest_steps} the guest can do safely")
    log("repair", "planned", case=case.id, steps=len(out), guest_steps=guest_steps)
    return rp


def next_step(case) -> dict | None:
    """The one thing to ask for now: the first unattempted step the guest can safely do."""
    rp = getattr(case, "repair", None)
    if not rp:
        return None
    return next((s for s in rp["steps"] if s["who"] == "guest" and s["outcome"] is None), None)


def record(case, n: int, outcome: str, note: str = "") -> dict:
    """What happened when they tried it. Returns the plan with a verdict once it can be decided."""
    rp = getattr(case, "repair", None)
    if not rp:
        return {"error": "no repair plan for this case; call plan_repair first"}
    step = next((s for s in rp["steps"] if s["n"] == n), None)
    if not step:
        return {"error": f"no step {n} in the plan"}
    if outcome not in OUTCOMES:
        return {"error": f"outcome must be one of {', '.join(OUTCOMES)}"}
    step["outcome"] = outcome
    step["note"] = note[:240]
    rp["done"] = sum(1 for s in rp["steps"] if s["outcome"] is not None)
    if step["who"] == "guest":
        rp["asked"] += 1
        rp["started"] = rp["started"] or datetime.now().isoformat(timespec="seconds")
    case.log(f"Step {n} ({step['instruction'][:60]}): {outcome}" + (f" - {note[:80]}" if note else ""))
    log("repair", "step_result", case=case.id, step=n, outcome=outcome, who=step["who"])
    return {**verdict(case), "plan": rp}


def out_of_patience(case) -> str | None:
    """Why we should stop asking this guest to do things. None means carry on."""
    rp = getattr(case, "repair", None)
    if not rp:
        return None
    if rp.get("stopped"):
        return rp["stopped"]
    if rp["asked"] >= MAX_GUEST_STEPS:
        return f"asked the guest {rp['asked']} things already"
    started = rp.get("started")
    if started:
        age = datetime.now() - datetime.fromisoformat(started)
        if age > timedelta(minutes=PATIENCE_MINUTES):
            return f"working on it with the guest for {int(age.total_seconds() // 60)} minutes"
    return None


def guest_has_had_enough(case, text: str) -> bool:
    """They said so. Stop asking, route it, and do not make them repeat themselves."""
    low = (text or "").lower()
    if not any(p in low for p in GIVE_UP):
        return False
    rp = getattr(case, "repair", None)
    if rp is None:
        # no plan was written, but they have still told us to stop asking: hold it on the case so
        # the decision engine and the agents can see it
        case.repair = rp = {"steps": [], "done": 0, "verdict": "needs_person", "asked": 0,
                            "started": None, "stopped": None}
    rp["stopped"] = "the guest asked us to take it from here"
    rp["verdict"] = "needs_person"
    case.log("Guest asked us to stop troubleshooting and take it over")
    log("repair", "guest_stopped_us", case=case.id)
    return True


def verdict(case) -> dict:
    """Can the guest still finish this, or does it need a person now?"""
    rp = getattr(case, "repair", None)
    if not rp:
        return {"verdict": None}
    steps = rp["steps"]
    spent = out_of_patience(case)
    if any(s["outcome"] == "worked" for s in steps):
        rp["verdict"] = "fixed"
    elif spent:
        rp["verdict"] = "needs_person"
        rp["reason"] = spent
    elif next_step(case):
        rp["verdict"] = "guest_can_continue"
    elif any(s["who"] != "guest" and s["outcome"] is None for s in steps):
        rp["verdict"] = "needs_person"
    elif steps and all(s["outcome"] is not None for s in steps):
        rp["verdict"] = "needs_person"          # everything safe was tried and none of it worked
    else:
        rp["verdict"] = "guest_can_continue"
    out = {"verdict": rp["verdict"], "tried": tried(case)}
    if rp["verdict"] == "guest_can_continue":
        out["next"] = next_step(case)
        out["asks_left"] = max(0, MAX_GUEST_STEPS - rp["asked"])
    if rp.get("reason"):
        out["reason"] = rp["reason"]
        out["tell_guest"] = ("Say you will take it from here, thank them for trying, and do not ask "
                             "them to do anything else.")
    return out


def tried(case) -> list[str]:
    """What the guest already did, for the ticket, so nobody asks them to repeat it."""
    rp = getattr(case, "repair", None)
    if not rp:
        return []
    return [f"{s['instruction']} -> {s['outcome']}" + (f" ({s['note']})" if s["note"] else "")
            for s in rp["steps"] if s["outcome"] in ("no_change", "cannot", "unsafe", "worked")]


def handover_note(case) -> str:
    """One paragraph whoever takes this over can read first, whatever kind of problem it is."""
    done = tried(case)
    if not done:
        return "Nothing has been tried with the guest yet."
    left = [s["instruction"] for s in case.repair["steps"] if s["who"] != "guest" and s["outcome"] is None]
    note = "The guest already tried: " + "; ".join(done) + "."
    rp = case.repair
    if rp.get("reason"):
        note = f"[{rp['reason']}] " + note
    if left:
        note += " Still to do on site: " + "; ".join(left) + "."
    return note[:900]


def view(case) -> dict | None:
    rp = getattr(case, "repair", None)
    if not rp:
        return None
    return {**rp, "tried": tried(case), "handover": handover_note(case)}


# ---------------------------------------------------------------- how we hand over
def handover_options(engine, case, rid: str) -> dict:
    """When the guest can do no more, how should the hand-over feel?

    The choice is real: some people want the technician on the phone to explain, most want it taken
    off their hands. So offer, with one exception that matters more than the offer: a guest who has
    run out of patience is not asked another question. They get it taken over, full stop.
    """
    rp = getattr(case, "repair", None) or {}
    fed_up = bool(rp.get("stopped")) or "asked the guest" in str(rp.get("reason") or "")
    from . import phone
    options = [{
        "key": "we_take_it",
        "say": "We will take it from here and keep you updated",
        "default": True,
    }]
    if not fed_up:
        if phone.configured():
            options.append({
                "key": "talk_to_technician",
                "say": "I can get the technician on the phone with you, so you can show them",
                "needs": "the guest's number",
            })
        options.append({
            "key": "show_on_video",
            "say": "You can show me on video and I will pass it on with the pictures",
        })
    return {
        "ask_the_guest": not fed_up,     # a tired guest is told, not surveyed
        "options": options,
        "why": rp.get("reason") or "the remaining steps are not safe for a guest",
        "handover_note": handover_note(case),
    }
